"""Prepare follow-up drafts. Sending them goes through sending.send_draft()."""
import logging

from database import get_connection, get_investigator, get_publications, save_draft
from followup_config import get_followup_config
from followup_generator import generate_followup
from sending import SendResult, send_draft

logger = logging.getLogger(__name__)


def _history(investigator_id):
    conn = get_connection()
    try:
        status = conn.execute("SELECT * FROM pipeline_status WHERE investigator_id = ?", (investigator_id,)).fetchone()
        original = conn.execute("""
            SELECT subject, draft_text FROM email_drafts
            WHERE recipient_id = ? AND COALESCE(followup_number, 0) = 0 AND status = 'sent' ORDER BY id LIMIT 1
        """, (investigator_id,)).fetchone()
        return (dict(status) if status else {}), (dict(original) if original else {})
    finally:
        conn.close()


def _existing(investigator_id, number):
    conn = get_connection()
    try:
        row = conn.execute("SELECT id, status FROM email_drafts WHERE recipient_id = ? AND followup_number = ? "
                           "AND status != 'discarded' ORDER BY id DESC LIMIT 1", (investigator_id, number)).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def prepare_followup(investigator_id):
    """Get the draft for the next follow-up, writing it if needed. Returns (draft_id or None, message)."""
    inv = get_investigator(investigator_id)
    if not inv:
        return None, "PI not found"
    status, original = _history(investigator_id)
    if status.get("status") != "contacted" or status.get("replied"):
        return None, "No follow-up needed"
    number = (status.get("followup_count") or 0) + 1
    if number > get_followup_config()["max_followups"]:
        return None, "Maximum follow-ups reached"

    existing = _existing(investigator_id, number)
    if existing:
        if existing["status"] == "draft":
            return existing["id"], "Draft ready"
        return None, f"Follow-up #{number} is '{existing['status']}'. Check it in the outbox."

    subject, body = generate_followup(
        inv["name"], number, original.get("draft_text"), status.get("date_contacted"), inv.get("department"),
        latest_paper=(get_publications(investigator_id) or [None])[0], original_subject=original.get("subject"),
    )
    draft_id = save_draft(inv, subject, body, sent_by="followup", followup_number=number)
    return (draft_id, "Draft ready") if draft_id else (None, "Already handled")


def send_single_followup(investigator_id, automated=False):
    draft_id, message = prepare_followup(investigator_id)
    if not draft_id:
        return SendResult("blocked", message)
    return send_draft(draft_id, sent_by="followup", automated=automated)
