"""The only way an email reaches a professor.

Every button, command and background job calls send_draft(). It checks the
safety rules, claims the draft so it cannot be sent twice, delivers it, and
records the result in one transaction.
"""
import json
import logging
import os
from dataclasses import dataclass
from datetime import date, datetime, timedelta

import config
from database import claim_draft_for_sending, get_connection, get_email_draft, get_investigator, release_draft

logger = logging.getLogger(__name__)

UNVERIFIED_SOURCES = ("institutional_pattern", "personal_or_non_academic", "unmatched")


@dataclass
class SendResult:
    status: str  # sent, test, blocked, failed or needs_review
    message: str

    @property
    def ok(self):
        return self.status in ("sent", "test")


def in_send_window(now=None):
    if not config.SEND_WINDOW_ENABLED:
        return True
    now = now or datetime.now()
    return now.weekday() in config.SEND_WINDOW_DAYS and now.hour in config.SEND_WINDOW_HOURS


def global_block(automated=False):
    """Why nothing may be sent right now, or ''."""
    if os.path.isfile(config.KILL_SWITCH_PATH):
        return "Kill switch is on. Delete data/kill_switch to resume."
    if config.CONFIG_ERROR:
        return config.CONFIG_ERROR
    if config.DRY_RUN:
        return "Practice mode is on, so nothing is sent. Change it on the Settings page when you are ready."
    if config.identity_problem():
        return config.identity_problem()
    if config.TEST_MODE and not config.TEST_EMAIL:
        return "Test mode is on but no test_email is set."
    if automated:
        if config.TEST_MODE:
            return "Test mode is on, so automatic sending is off."
        if not in_send_window():
            return "Outside the send window."
        if config.SAFE_MODE:
            sent = _count_sent_initial()
            if sent < config.HUMAN_APPROVAL_REQUIRED_FIRST_N:
                return (f"Safe mode: you approve the first {config.HUMAN_APPROVAL_REQUIRED_FIRST_N} "
                        f"emails yourself ({sent} sent so far).")
    import email_sender
    if email_sender.sign_in_expired():
        return email_sender.SIGN_IN_AGAIN
    from rate_limiter import check_rate_limit
    allowed, message = check_rate_limit()
    return "" if allowed else message


def _count_sent_initial():
    conn = get_connection()
    try:
        return conn.execute("SELECT COUNT(*) FROM email_drafts WHERE status = 'sent' "
                            "AND COALESCE(followup_number, 0) = 0").fetchone()[0]
    finally:
        conn.close()


def recipient_block(draft, automated=False, force=False):
    """Why this particular draft may not be sent, or ''. force only skips the address checks."""
    from email_discovery import _is_institutional_email
    from followup_config import get_followup_config

    address = (draft["recipient_email"] or "").strip()
    if "@" not in address or any(c in address for c in "\r\n,; "):
        return "No valid email address."
    if not (draft["draft_text"] or "").strip() or not (draft["subject"] or "").strip():
        return "The draft has no subject or no text."

    number = draft["followup_number"] or 0
    conn = get_connection()
    try:
        bounced = conn.execute("SELECT 1 FROM email_drafts WHERE LOWER(recipient_email) = LOWER(?) AND status = 'bounced'",
                               (address,)).fetchone()
        row = conn.execute("SELECT * FROM pipeline_status WHERE investigator_id = ?",
                           (draft["recipient_id"],)).fetchone()
        already = conn.execute("""
            SELECT 1 FROM email_drafts WHERE recipient_id = ? AND id != ? AND COALESCE(followup_number, 0) = ?
            AND status IN ('sent', 'sending', 'needs_review')
        """, (draft["recipient_id"], draft["id"], number)).fetchone()
        same_address = conn.execute("""
            SELECT 1 FROM email_drafts WHERE LOWER(recipient_email) = LOWER(?) AND id != ?
            AND COALESCE(followup_number, 0) = 0 AND status IN ('sent', 'sending', 'needs_review')
        """, (address, draft["id"])).fetchone()
    finally:
        conn.close()

    status = (row["status"] if row else None) or "pending"
    if row and row["replied"] or status == "replied":
        return "They already replied."
    if status == "rejected":
        return "This PI is marked as rejected."
    if already:
        return "This email was already sent, or may have been."
    if bounced:
        return "An email to this address bounced. Open it under Bounced in the Outbox to enter another address."
    if number:
        if status != "contacted":
            return "No first email is on record, so there is nothing to follow up on."
        if number > get_followup_config()["max_followups"]:
            return "Maximum follow-ups reached."
        if number != (row["followup_count"] or 0) + 1:
            return "This follow-up is out of order."
    else:
        if status == "contacted":
            return "This PI was already contacted."
        if same_address:
            return "This address was already emailed under another name."

    if not force:
        if not _is_institutional_email(address):
            return "Not a known university or hospital address."
        if automated and is_unverified(draft["recipient_id"], draft["email_source"]):
            return "The address is a guess, so a person has to send this one."
        if automated and not number and (draft["confidence_score"] or 0) < config.MIN_EMAIL_CONFIDENCE_SCORE:
            return "Not specific enough to send automatically."
        if automated and needs_individual_review(draft):
            return needs_individual_review(draft)
    return ""


def is_unverified(investigator_id, email_source=None):
    inv = get_investigator(investigator_id) if investigator_id else None
    source = (inv or {}).get("email_source") or email_source
    return source in UNVERIFIED_SOURCES or (inv or {}).get("email_verified") == "unverified"


def same_person_contacted(draft):
    """The other address this person was emailed at, if any. Many PIs are listed at two campuses or a hospital."""
    from scraper.base import name_parts
    person = name_parts(draft["recipient_name"] or "")
    conn = get_connection()
    try:
        rows = conn.execute("""
            SELECT i.id, i.name, i.email FROM investigators i JOIN pipeline_status p ON p.investigator_id = i.id
            WHERE i.id != ? AND (p.status IN ('contacted', 'replied') OR p.date_contacted IS NOT NULL)
            UNION SELECT recipient_id, recipient_name, recipient_email FROM email_drafts
            WHERE recipient_id != ? AND status IN ('sent', 'sending', 'needs_review')
        """, (draft["recipient_id"], draft["recipient_id"])).fetchall()
    finally:
        conn.close()
    return next((r["email"] or "another listing" for r in rows if person[0] and name_parts(r["name"] or "") == person), "")


def _paper_doubt(draft):
    from database import get_publications
    from email_generator import authorship_doubt, paper_named_in
    inv = get_investigator(draft["recipient_id"]) if draft["recipient_id"] else None
    paper = paper_named_in(draft["draft_text"] or "", get_publications(draft["recipient_id"])) if inv else None
    return authorship_doubt(paper, inv) if paper else ""


def needs_individual_review(draft):
    """Why a first email may only be sent one at a time, by a person looking at it, or ''."""
    if draft["followup_number"]:
        return ""
    if is_unverified(draft["recipient_id"], draft["email_source"]):
        return "The address is a guess or does not match the name. Check it, then send this one by itself."
    doubt = _paper_doubt(draft)
    if doubt:
        return doubt
    other = same_person_contacted(draft)
    if other:
        return f"Someone with this name was already contacted ({other}). Send this only if it is a different person."
    return ""


def send_draft(draft_id, sent_by="manual", automated=False, force=False, attachments=None):
    """Send one saved draft, or explain why not."""
    draft = get_email_draft(draft_id)
    if not draft:
        return SendResult("blocked", "Draft not found.")
    if draft["status"] != "draft":
        return SendResult("blocked", f"Draft is '{draft['status']}', not waiting to be sent.")
    reason = global_block(automated) or recipient_block(draft, automated, force)
    if reason:
        return SendResult("blocked", reason)

    if not claim_draft_for_sending(draft_id, sent_by):
        return SendResult("blocked", "Another process is already sending this.")

    if attachments is None:
        attachments = [] if draft["followup_number"] else config.get_attachments()
    recipient, subject = draft["recipient_email"].strip(), draft["subject"]
    if config.TEST_MODE:
        recipient, subject = config.TEST_EMAIL, f"[TEST for {draft['recipient_name']}] {subject}"

    from email_sender import deliver
    thread_id = None if config.TEST_MODE else _original_thread(draft)
    result = deliver(recipient, subject, draft["draft_text"], attachments, thread_id)

    if result.status == "uncertain":
        release_draft(draft_id, "needs_review", result.message)
        return SendResult("needs_review", f"Unclear whether this was sent. Check your Sent folder. ({result.message})")
    if not result.ok:
        release_draft(draft_id, "failed", result.message)
        _log_event(draft["recipient_id"], "send_failed", {"draft_id": draft_id, "error": result.message})
        return SendResult("failed", result.message)
    if config.TEST_MODE:
        release_draft(draft_id, "draft")
        _log_event(draft["recipient_id"], "test_sent", {"draft_id": draft_id})
        return SendResult("test", f"Test copy sent to {recipient}. The draft is still waiting.")

    try:
        _record_sent(draft, sent_by, result.message_id, result.thread_id)
    except Exception:
        # It went out. Leave it claimed so init_db() turns it into needs_review, never a resend.
        logger.exception("Draft %s was sent but could not be recorded", draft_id)
        return SendResult("needs_review", "Sent, but saving the record failed. Do not send it again.")
    return SendResult("sent", f"Sent to {recipient}")


def record_manual_send(draft_id):
    """Record a draft the user sent themself, for example from Outlook."""
    draft = get_email_draft(draft_id)
    if not draft or draft["status"] not in ("draft", "failed", "needs_review"):
        return False
    _record_sent(draft, "manual_outside_app")
    return True


def redraft_to_new_address(draft_id, address):
    """After a bounce, copy the email into a new draft for another address. Returns (draft id or None, message)."""
    from database import save_draft, update_investigator
    from scraper.base import EMAIL_RE, match_email_to_name
    draft, address = get_email_draft(draft_id), (address or "").strip().lower()
    if not draft or draft["status"] != "bounced":
        return None, "That email did not bounce."
    if not EMAIL_RE.fullmatch(address):
        return None, "That doesn't look like an email address."
    if address == (draft["recipient_email"] or "").strip().lower():
        return None, "That's the address that bounced. Enter a different one."
    update_investigator(draft["recipient_id"], email=address, email_source="manual",
                        email_verified=match_email_to_name(draft["recipient_name"] or "", address))
    new_id = save_draft(get_investigator(draft["recipient_id"]), draft["subject"], draft["draft_text"], draft["confidence_score"])
    return (new_id, "Draft ready under Waiting for you.") if new_id else (None, "They were already emailed at another address.")


def _original_thread(draft):
    if not draft["followup_number"]:
        return None
    conn = get_connection()
    try:
        row = conn.execute("SELECT thread_id FROM email_drafts WHERE recipient_id = ? AND status = 'sent' "
                           "AND thread_id IS NOT NULL AND thread_id != '' ORDER BY id LIMIT 1",
                           (draft["recipient_id"],)).fetchone()
        return row["thread_id"] if row else None
    finally:
        conn.close()


def _log_event(investigator_id, event_type, metadata):
    from database import log_email_event
    log_email_event(investigator_id, event_type, metadata=metadata)


def _record_sent(draft, sent_by, message_id="", thread_id=""):
    """Draft, event, pipeline status and follow-up schedule change together or not at all."""
    from followup_config import get_followup_config
    cfg = get_followup_config()
    today, now = date.today(), datetime.now().isoformat()
    number, inv_id = draft["followup_number"] or 0, draft["recipient_id"]
    more_to_come = number < cfg["max_followups"]
    next_date = (today + timedelta(days=cfg["interval_days"])).isoformat() if more_to_come else None

    conn = get_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("""
            UPDATE email_drafts SET status = 'sent', sent_date = ?, sent_by = ?, message_id = ?, thread_id = ?,
                   last_error = NULL WHERE id = ?
        """, (today.isoformat(), sent_by, message_id or None, thread_id or None, draft["id"]))
        conn.execute("INSERT INTO email_events (investigator_id, event_type, event_date, metadata) VALUES (?, 'sent', ?, ?)",
                     (inv_id, now, json.dumps({"draft_id": draft["id"], "subject": draft["subject"],
                                               "sent_by": sent_by, "followup_number": number})))
        conn.execute("INSERT OR IGNORE INTO pipeline_status (investigator_id, status) VALUES (?, 'pending')", (inv_id,))
        if number:
            conn.execute("UPDATE pipeline_status SET followup_count = ?, next_followup_date = ? WHERE investigator_id = ?",
                         (number, next_date, inv_id))
        else:
            conn.execute("""
                UPDATE pipeline_status SET status = 'contacted', date_contacted = ?, followup_count = 0,
                       next_followup_date = ?, replied = 0 WHERE investigator_id = ?
            """, (today.isoformat(), next_date, inv_id))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def send_many(draft_ids, sent_by="manual", automated=False, force=False, progress=None):
    """Send several drafts, skipping any that need a closer look. Stops as soon as a global rule (like the hourly limit) applies."""
    results = {}
    for i, draft_id in enumerate(draft_ids, 1):
        reason = global_block(automated)
        if reason:
            for rest in draft_ids[i - 1:]:
                results[rest] = SendResult("blocked", reason)
            break
        draft = get_email_draft(draft_id)
        problem = needs_individual_review(draft) if draft else ""
        results[draft_id] = SendResult("blocked", problem) if problem else send_draft(draft_id, sent_by, automated, force)
        if progress:
            progress(i, len(draft_ids), results[draft_id])
    return results
