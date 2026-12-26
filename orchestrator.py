"""The pipeline: match, draft, and (when every safety rule allows it) send."""
import logging
import os
from typing import Dict, Optional

import config
from database import get_connection, get_investigator, get_latest_student_profile, get_student_profile, has_existing_draft
from decision_log import log_draft, log_followup, log_sent, log_skipped
from email_discovery import _is_institutional_email
from email_generator import draft_for_investigator
from matching import match_student_to_professors
from sending import global_block, send_draft

logger = logging.getLogger(__name__)


def _is_kill_switch_active() -> bool:
    return os.path.isfile(config.KILL_SWITCH_PATH)


def get_or_create_student_profile_id() -> Optional[int]:
    """The saved profile, or one built from the user's PDFs and .env."""
    existing = get_latest_student_profile()
    if existing:
        return existing["id"]
    from student_analyzer import build_profile, save_profile
    profile, warnings = build_profile()
    for warning in warnings:
        logger.warning(warning)
    if profile["skills"] == "[]" and profile["research_interests"] == "[]":
        return None
    return save_profile(profile)


def _people_already_handled():
    """Names with a live draft or past contact on any of their records, so nobody is drafted twice."""
    from scraper.base import name_parts
    conn = get_connection()
    try:
        rows = conn.execute("""
            SELECT recipient_name AS name FROM email_drafts WHERE status != 'discarded'
            UNION SELECT i.name FROM investigators i JOIN pipeline_status p ON p.investigator_id = i.id
            WHERE p.status IN ('contacted', 'replied', 'rejected') OR p.date_contacted IS NOT NULL
        """).fetchall()
    finally:
        conn.close()
    return {name_parts(r["name"] or "") for r in rows} - {("", "")}


def auto_generate_and_send(
    student_profile_id: Optional[int] = None,
    max_emails: int = 20,
    auto_approve_threshold: Optional[int] = None,
    use_ollama: Optional[bool] = None,
    dry_run: bool = False,
) -> Dict:
    """Draft emails to the best new matches, and send the strong ones if allowed.

    Drafting always works. Sending is decided per email by sending.send_draft(),
    so dry-run, safe mode, the kill switch and rate limits cannot be skipped.
    """
    threshold = config.AUTO_APPROVE_THRESHOLD if auto_approve_threshold is None else auto_approve_threshold
    use_ollama = config.USE_OLLAMA if use_ollama is None else use_ollama

    if _is_kill_switch_active():
        return {"error": "Kill switch is on. Delete data/kill_switch to resume."}
    if config.identity_problem():
        return {"error": config.identity_problem()}
    student_profile_id = student_profile_id or get_or_create_student_profile_id()
    student = get_student_profile(student_profile_id) if student_profile_id else None
    if not student:
        return {"error": "No student profile yet. Run: python run.py --setup-profile (or use the Profile page)."}

    from outlook_import import apply_already_emailed
    apply_already_emailed()  # people found since the list was pasted
    matches = match_student_to_professors(student_profile_id, top_n=100_000)
    if not matches:
        return {"error": "No PIs to match. Run: python run.py --discover"}

    matches = [m for m in matches if m.matched_keywords]
    if not matches:
        return {"error": "Nobody here matches your interests yet. Add interests on the Profile page, "
                         "then run a search on the Discover page."}

    blocked = "Drafting only" if dry_run else global_block(automated=True)
    results: Dict = {"generated": 0, "sent": 0, "skipped": 0, "failed": 0, "drafts": 0, "emails": [],
                     "sending_blocked": blocked}

    from scraper.base import name_parts
    handled = _people_already_handled()
    for match in matches:
        if results["generated"] >= max_emails:
            break
        if not match.email or name_parts(match.name) in handled \
                or has_existing_draft(match.investigator_id):
            results["skipped"] += 1
            continue
        if not _is_institutional_email(match.email):
            log_skipped(match.investigator_id, "Not a known university or hospital address", match.score)
            results["skipped"] += 1
            continue
        try:
            draft_id = draft_for_investigator(get_investigator(match.investigator_id), student, use_ollama,
                                              ", ".join(match.matched_keywords[:3]))
        except Exception as e:
            logger.exception("Could not draft an email for %s", match.name)
            log_skipped(match.investigator_id, f"Drafting failed: {e}", match.score)
            results["failed"] += 1
            continue
        if not draft_id:
            results["skipped"] += 1
            continue

        handled.add(name_parts(match.name))
        results["generated"] += 1
        results["emails"].append({"draft_id": draft_id, "name": match.name, "email": match.email,
                                  "score": match.score, "explanation": match.explanation})
        reason = blocked or ("" if match.score >= threshold else f"Score {match.score} is below {threshold}")
        if not reason:
            config.refresh()  # sending may have been switched off since this run started
            outcome = send_draft(draft_id, sent_by="pipeline", automated=True)
            if outcome.ok:
                log_sent(match.investigator_id, f"Score {match.score}, sent automatically", match.score,
                         {"draft_id": draft_id})
                results["sent"] += 1
                continue
            reason = outcome.message
            if outcome.status != "blocked":
                results["failed"] += 1
                log_skipped(match.investigator_id, f"Send problem: {reason}", match.score)
                continue
        log_draft(match.investigator_id, f"Waiting for you: {reason}", match.score, {"draft_id": draft_id})
        results["drafts"] += 1

    return results


def process_followups(replies_checked: bool = False) -> Dict:
    """Write drafts for due follow-ups.

    They are sent only if the user turned on auto-send AND the inbox was just
    checked: otherwise someone who already answered could be chased.
    """
    from followup_config import get_followup_config
    from followup_scheduler import get_due_followups
    from followup_sender import prepare_followup

    due = get_due_followups()
    results: Dict = {"sent": 0, "drafts": 0, "skipped": 0, "failed": 0, "total_due": len(due)}
    if _is_kill_switch_active():
        return results
    auto_send = get_followup_config()["auto_send"] and replies_checked

    for inv in due:
        try:
            draft_id, message = prepare_followup(inv["id"])
        except Exception as e:
            logger.exception("Could not prepare a follow-up for %s", inv["name"])
            log_skipped(inv["id"], f"Follow-up failed: {e}")
            results["failed"] += 1
            continue
        if not draft_id:
            results["skipped"] += 1
            continue
        if not auto_send:
            results["drafts"] += 1
            continue
        config.refresh()
        outcome = send_draft(draft_id, sent_by="followup", automated=True)
        if outcome.ok:
            log_followup(inv["id"], outcome.message)
            results["sent"] += 1
        elif outcome.status == "blocked":
            results["drafts"] += 1
        else:
            log_skipped(inv["id"], f"Follow-up problem: {outcome.message}")
            results["failed"] += 1
    return results


def check_replies():
    """Returns (new replies, whether the whole inbox check worked)."""
    try:
        from reply_detector import check_inbox
        return check_inbox()
    except Exception:
        logger.exception("Reply check failed")
        return [], False


def enrich_pis(batch_size: Optional[int] = None, progress=None) -> Dict[str, int]:
    """Fill in papers, profile details, availability and missing addresses."""
    batch_size = batch_size or config.ENRICHMENT_BATCH_SIZE

    def profiles():
        from scraper.profiles import enrich_profiles
        return enrich_profiles(batch_size=batch_size)

    def emails():
        from email_discovery import EmailDiscovery
        return EmailDiscovery().run_batch(limit=min(50, batch_size)).get("found", 0)

    def pubmed():
        from scraper.pubmed import enrich_with_pubmed
        return enrich_with_pubmed(batch_size=batch_size)

    def availability():
        from scraper.availability import detect_all_availability
        return detect_all_availability(batch_size=batch_size)

    def interests():
        from matching import study_interests
        return study_interests()

    def ranking():
        from matching import rescore_investigators
        return rescore_investigators()

    steps = (("interests", "Finding who publishes on your interests", interests),
             ("profiles", "Reading profile pages, best matches first", profiles),
             ("email_discovery", "Looking for missing email addresses", emails),
             ("pubmed", "Reading recent papers", pubmed),
             ("availability", "Checking lab websites for openings", availability),
             ("ranking", "Ranking everyone by fit", ranking))
    results = {}
    for i, (name, label, step) in enumerate(steps):
        if progress:
            progress(label, i / len(steps))
        try:
            results[name] = step()
        except Exception as e:
            logger.warning("Enrichment step '%s' failed: %s", name, e)
            results[name] = 0
            if progress:
                progress(f"{label} failed: {e}", (i + 1) / len(steps))
    if progress:
        progress("Finished", 1.0)
    return results


def get_orchestrator_status() -> Dict:
    conn = get_connection()
    try:
        def count(sql):
            return conn.execute(sql).fetchone()[0]

        drafts = {r[0]: r[1] for r in conn.execute("SELECT status, COUNT(*) FROM email_drafts GROUP BY status")}
        contacted = count("SELECT COUNT(*) FROM pipeline_status WHERE date_contacted IS NOT NULL")
        replied = count("SELECT COUNT(*) FROM pipeline_status WHERE replied = 1 AND date_contacted IS NOT NULL")
        return {
            "total_investigators": count("SELECT COUNT(*) FROM investigators"),
            "total_emails": count("SELECT COUNT(*) FROM investigators WHERE email IS NOT NULL AND email != ''"),
            "total_publications": count("SELECT COUNT(*) FROM publications"),
            "contacted": contacted,
            "replied": replied,
            "pending_drafts": drafts.get("draft", 0),
            "sending": drafts.get("sending", 0),
            "sent_emails": drafts.get("sent", 0),
            "failed_emails": drafts.get("failed", 0),
            "needs_review": drafts.get("needs_review", 0), "bounced": drafts.get("bounced", 0),
            "conversion_rate": round(replied / contacted * 100, 1) if contacted else 0,
            "safe_mode": config.SAFE_MODE,
            "kill_switch_active": _is_kill_switch_active(),
        }
    finally:
        conn.close()
