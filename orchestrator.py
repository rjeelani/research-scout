import json
import os
import logging
from datetime import datetime
from database import (
    get_connection, get_investigators, get_student_profile,
    get_publications, update_pipeline_status, insert_email_draft,
    log_email_event, claim_draft_for_sending, mark_draft_sent,
    mark_draft_failed, has_idempotency_key, set_pipeline_sending,
    count_email_drafts,
)
from matching import match_student_to_professors
from email_generator import generate_email
from rate_limiter import check_rate_limit, check_followup_limit
from decision_log import log_skipped, log_sent, log_draft, log_followup

logger = logging.getLogger(__name__)


def _is_kill_switch_active():
    from config import KILL_SWITCH_PATH
    return os.path.isfile(KILL_SWITCH_PATH)


def _is_in_human_approval_queue():
    from config import SAFE_MODE, HUMAN_APPROVAL_REQUIRED_FIRST_N, TEST_MODE
    if TEST_MODE:
        return False
    if not SAFE_MODE:
        return False
    sent_count = count_email_drafts(status="sent")
    return sent_count < HUMAN_APPROVAL_REQUIRED_FIRST_N


def _check_session_before_send():
    try:
        from auth_manager import AuthManager
        auth = AuthManager()
        if auth.is_reauth_pending():
            from config import SAFE_MODE
            if SAFE_MODE:
                logger.info("Reauth pending but safe_mode ON — attempting send via browser")
                return True
            logger.warning("Reauth pending — skipping send")
            return False
        return True
    except Exception as e:
        logger.debug(f"Session check failed: {e}")
        return True


def auto_generate_and_send(student_profile_id=None, max_emails=20, auto_approve_threshold=None,
                           use_ollama=True, dry_run=False):
    if auto_approve_threshold is None:
        from config import AUTO_APPROVE_THRESHOLD
        auto_approve_threshold = AUTO_APPROVE_THRESHOLD

    if _is_kill_switch_active():
        logger.warning("Kill-switch active — aborting send cycle")
        return {"error": "Kill-switch is active. Remove data/kill_switch to resume."}

    if _is_in_human_approval_queue():
        logger.info("In human-approval queue — emails will be drafted but not auto-sent")
        dry_run = True

    from config import SAFE_MODE
    session_ok = _check_session_before_send()
    if not session_ok:
        if SAFE_MODE:
            logger.info("Session invalid but safe_mode ON — generating drafts only")
            dry_run = True
        else:
            return {"error": "Session invalid — reauth needed. Check data/flags/reauth_needed.txt"}

    if not student_profile_id:
        student_profile_id = _get_default_student_profile_id()
        if not student_profile_id:
            return {"error": "No student profile found. Create one in the Streamlit UI first."}

    student = get_student_profile(student_profile_id)
    if not student:
        return {"error": f"Student profile {student_profile_id} not found"}

    matches = match_student_to_professors(student_profile_id, top_n=max_emails * 2)

    if not matches:
        return {"error": "No matches found"}

    results = {
        "generated": 0,
        "sent": 0,
        "skipped": 0,
        "failed": 0,
        "drafts": 0,
        "emails": [],
    }

    for match in matches[:max_emails]:
        if not match.email:
            log_skipped(match.investigator_id, "No email address found", match.score)
            results["skipped"] += 1
            continue

        from email_discovery import _is_institutional_email
        if not _is_institutional_email(match.email):
            log_skipped(match.investigator_id, f"Non-institutional email: {match.email}", match.score)
            results["skipped"] += 1
            continue

        rate_ok, rate_msg = check_rate_limit()
        if not rate_ok:
            logger.warning(f"Rate limit reached: {rate_msg}")
            break

        followup_ok, followup_msg = check_followup_limit(match.investigator_id)
        if not followup_ok:
            log_skipped(match.investigator_id, f"Max follow-ups reached: {followup_msg}", match.score)
            results["skipped"] += 1
            continue

        publications = get_publications(match.investigator_id)

        from database import get_investigator as _get_inv
        inv_record_for_ctx = _get_inv(match.investigator_id)
        inv_keywords = (inv_record_for_ctx or {}).get("keywords", "") or ""
        inv_research_summary = (inv_record_for_ctx or {}).get("research_summary", "") or ""

        field_type = _classify_field(match.department, match.matched_keywords)

        try:
            subject, body, confidence = generate_email(
                pi_name=match.name,
                pi_title=match.title,
                keywords=inv_keywords,
                research_summary=inv_research_summary,
                publications=publications,
                department=match.department,
                student_profile=student,
                use_ollama=use_ollama,
                has_attachments=True,
                field_type=field_type,
                match_score=match.score,
                strongest_overlap=", ".join(match.matched_keywords[:3]),
                lab_members=getattr(match, 'lab_members', ''),
                lab_projects=getattr(match, 'lab_projects', ''),
                grant_funding=getattr(match, 'grant_funding', ''),
                accepting_students=getattr(match, 'lab_status', ''),
            )

            from config import TEST_MODE, TEST_EMAIL, DRY_RUN
            recipient_email = TEST_EMAIL if TEST_MODE else match.email

            from database import get_investigator, has_existing_draft
            inv_record = get_investigator(match.investigator_id)
            email_source = (inv_record or {}).get("email_source", "") or ""
            is_unverified_email = email_source in ("institutional_pattern",)

            if has_existing_draft(match.investigator_id):
                log_skipped(match.investigator_id, "Draft already exists for this PI", match.score)
                results["skipped"] += 1
                continue

            draft_id = insert_email_draft({
                "recipient_type": "investigator",
                "recipient_id": match.investigator_id,
                "recipient_name": match.name,
                "recipient_email": recipient_email,
                "draft_text": body,
                "subject": subject,
                "status": "draft",
                "confidence_score": confidence,
                "idempotency_key": f"inv_{match.investigator_id}",
                "sent_by": "pipeline",
                "email_source": email_source,
            })

            results["generated"] += 1
            results["emails"].append({
                "draft_id": draft_id,
                "name": match.name,
                "email": recipient_email,
                "subject": subject,
                "score": match.score,
                "confidence": confidence,
                "explanation": match.explanation,
            })

            should_send = (match.score >= auto_approve_threshold
                          and confidence >= 0.50
                          and not dry_run and not DRY_RUN
                          and not is_unverified_email)
            if should_send:
                ok = _auto_send_draft(draft_id, match, recipient_email, subject, body)
                if ok:
                    log_sent(match.investigator_id,
                             f"Score {match.score} above threshold {auto_approve_threshold}, email generated",
                             match.score, {"draft_id": draft_id, "subject": subject})
                    results["sent"] += 1
                else:
                    log_skipped(match.investigator_id, f"Auto-send failed for score {match.score}", match.score)
                    results["failed"] += 1
            else:
                log_draft(match.investigator_id,
                          f"Score {match.score} below threshold {auto_approve_threshold}",
                          match.score, {"draft_id": draft_id})
                results["drafts"] += 1

        except Exception as e:
            logger.error(f"Failed to generate email for {match.name}: {e}")
            results["failed"] += 1

    return results


def process_followups():
    from followup_scheduler import get_due_followups
    from followup_sender import send_single_followup
    from rate_limiter import check_rate_limit

    if _is_kill_switch_active():
        logger.warning("Kill-switch active — skipping follow-ups")
        return {"sent": 0, "skipped": 0, "failed": 0, "total_due": 0}

    due = get_due_followups(claim=True)
    results = {"sent": 0, "skipped": 0, "failed": 0, "total_due": len(due)}

    for inv in due:
        rate_ok, rate_msg = check_rate_limit()
        if not rate_ok:
            logger.warning(f"Rate limit reached during follow-ups: {rate_msg}")
            break

        inv_id = inv["investigator_id"] if "investigator_id" in inv.keys() else inv["id"]

        try:
            ok, msg = send_single_followup(inv_id)
            if ok:
                log_followup(inv_id, f"Follow-up sent successfully")
                results["sent"] += 1
            else:
                log_skipped(inv_id, f"Follow-up failed: {msg}")
                results["skipped"] += 1
        except Exception as e:
            logger.error(f"Follow-up failed for investigator {inv_id}: {e}")
            log_skipped(inv_id, f"Follow-up exception: {e}")
            results["failed"] += 1

    return results


def check_replies():
    try:
        from reply_detector import check_and_process_replies
        return check_and_process_replies()
    except Exception as e:
        logger.error(f"Reply check failed: {e}")
        return []


def enrich_pis(batch_size=None):
    if batch_size is None:
        from config import ENRICHMENT_BATCH_SIZE
        batch_size = ENRICHMENT_BATCH_SIZE

    results = {"pubmed": 0, "profiles": 0, "availability": 0, "email_discovery": 0}

    try:
        from scraper.pubmed import enrich_with_pubmed
        results["pubmed"] = enrich_with_pubmed(batch_size=batch_size)
    except Exception as e:
        logger.warning(f"PubMed enrichment failed: {e}")

    try:
        from scraper.profiles import enrich_profiles
        results["profiles"] = enrich_profiles(batch_size=batch_size)
    except Exception as e:
        logger.warning(f"Profile enrichment failed: {e}")

    try:
        from scraper.availability import detect_all_availability
        results["availability"] = detect_all_availability(batch_size=batch_size)
    except Exception as e:
        logger.warning(f"Availability detection failed: {e}")

    try:
        from email_discovery import EmailDiscovery
        discovery = EmailDiscovery()
        disc_result = discovery.run_batch(limit=min(50, batch_size))
        results["email_discovery"] = disc_result.get("found", 0)
    except Exception as e:
        logger.warning(f"Email discovery failed: {e}")

    return results


def get_orchestrator_status():
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("SELECT COUNT(*) as total FROM investigators")
    total = cursor.fetchone()["total"]

    cursor.execute("SELECT COUNT(*) as contacted FROM pipeline_status WHERE status = 'contacted'")
    contacted = cursor.fetchone()["contacted"]

    cursor.execute("SELECT COUNT(*) as replied FROM pipeline_status WHERE status = 'replied'")
    replied = cursor.fetchone()["replied"]

    cursor.execute("SELECT COUNT(*) as drafts FROM email_drafts WHERE status = 'draft'")
    drafts = cursor.fetchone()["drafts"]

    cursor.execute("SELECT COUNT(*) as sending FROM email_drafts WHERE status = 'sending'")
    sending = cursor.fetchone()["sending"]

    cursor.execute("SELECT COUNT(*) as sent FROM email_drafts WHERE status = 'sent'")
    sent = cursor.fetchone()["sent"]

    cursor.execute("SELECT COUNT(*) as failed FROM email_drafts WHERE status = 'failed'")
    failed = cursor.fetchone()["failed"]

    cursor.execute("SELECT COUNT(*) as total_pubs FROM publications")
    total_pubs = cursor.fetchone()["total_pubs"]

    cursor.execute("SELECT COUNT(*) as total_emails FROM investigators WHERE email IS NOT NULL AND email != ''")
    total_emails = cursor.fetchone()["total_emails"]

    conn.close()

    from config import SAFE_MODE
    kill_active = _is_kill_switch_active()

    return {
        "total_investigators": total,
        "total_emails": total_emails,
        "total_publications": total_pubs,
        "contacted": contacted,
        "replied": replied,
        "pending_drafts": drafts,
        "sending": sending,
        "sent_emails": sent,
        "failed_emails": failed,
        "conversion_rate": round(replied / contacted * 100, 1) if contacted > 0 else 0,
        "safe_mode": SAFE_MODE,
        "kill_switch_active": kill_active,
    }


def _auto_send_draft(draft_id, match, recipient_email, subject, body):
    claimed = claim_draft_for_sending(draft_id, sent_by="pipeline")
    if not claimed:
        logger.warning(f"Draft {draft_id} already claimed — skipping")
        return False

    set_pipeline_sending(match.investigator_id)

    try:
        from browser_email import send_email
        from config import RESUME_PATH, TRANSCRIPT_PATH
        attachments = [p for p in [RESUME_PATH, TRANSCRIPT_PATH] if __import__("os").path.isfile(p)]

        ok, msg = send_email(recipient_email, subject, body, attachments=attachments)

        if ok:
            mark_draft_sent(draft_id)
            update_pipeline_status(match.investigator_id, "contacted",
                                   date_contacted=datetime.now().isoformat())
            log_email_event(match.investigator_id, "sent", metadata={
                "subject": subject,
                "recipient": recipient_email,
            })

            try:
                from followup_scheduler import schedule_initial_followup
                from config import FOLLOWUP_INTERVAL_DAYS
                schedule_initial_followup(
                    match.investigator_id,
                    datetime.now().date().isoformat(),
                    interval_days=FOLLOWUP_INTERVAL_DAYS,
                )
            except Exception as e:
                logger.warning(f"Could not schedule initial follow-up for {match.name}: {e}")

            return True
        else:
            mark_draft_failed(draft_id)
            log_email_event(match.investigator_id, "send_failed", metadata={
                "subject": subject,
                "recipient": recipient_email,
                "error": msg,
            })
            logger.warning(f"Send failed for {match.name}: {msg}")
            return False
    except Exception as e:
        mark_draft_failed(draft_id)
        logger.error(f"Auto-send failed for {match.name}: {e}")
        return False


def _classify_field(department, matched_keywords):
    dept_lower = (department or "").lower()
    keywords_lower = " ".join(matched_keywords).lower()

    if any(kw in dept_lower for kw in ["computer", "computational", "bioinformatics", "data science"]):
        return "computational"
    if any(kw in keywords_lower for kw in ["python", "machine learning", "deep learning", "bioinformatics"]):
        return "computational"
    if any(kw in dept_lower for kw in ["biology", "molecular", "cell", "biochemistry"]):
        if any(kw in keywords_lower for kw in ["pcr", "cell culture", "western blot", "microscopy"]):
            return "wet_lab"
    if any(kw in dept_lower for kw in ["public health", "epidemiology", "medicine", "clinical"]):
        return "clinical"
    if any(kw in dept_lower for kw in ["math", "statistic", "biostatistic"]):
        return "statistics"
    return "general"


def _get_default_student_profile_id():
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT id FROM student_profiles ORDER BY id DESC LIMIT 1")
    row = cursor.fetchone()
    conn.close()
    return row["id"] if row else None
