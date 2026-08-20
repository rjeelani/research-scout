import logging
import os
from datetime import date, datetime
from database import (
    get_connection, insert_email_draft,
    claim_draft_for_sending, mark_draft_sent, mark_draft_failed,
    increment_followup_count, has_idempotency_key,
)
from followup_scheduler import get_due_followups, schedule_next_followup, clear_followup_sending
from followup_generator import generate_followup
from followup_config import get_followup_config
from email_sender import send_email, send_scheduled

logger = logging.getLogger(__name__)


def _pre_send_gate():
    """Central safety gate for follow-up sends: kill switch, dry-run, rate limits."""
    from config import DRY_RUN, KILL_SWITCH_PATH
    if os.path.isfile(KILL_SWITCH_PATH):
        return False, "Kill-switch active"
    if DRY_RUN:
        return False, "Dry-run mode (simulation only)"
    from rate_limiter import check_rate_limit
    ok, msg = check_rate_limit()
    if not ok:
        return False, msg
    return True, "OK"


def _get_original_email(investigator_id):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT draft_text FROM email_drafts
        WHERE recipient_id = ? AND followup_number = 0
        ORDER BY id ASC LIMIT 1
    """, (investigator_id,))
    row = cursor.fetchone()
    conn.close()
    return row["draft_text"] if row else None


def _get_date_contacted(investigator_id):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT date_contacted FROM pipeline_status WHERE investigator_id = ?", (investigator_id,))
    row = cursor.fetchone()
    conn.close()
    return row["date_contacted"] if row else None


def _get_followup_count(investigator_id):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT followup_count FROM pipeline_status WHERE investigator_id = ?", (investigator_id,))
    row = cursor.fetchone()
    conn.close()
    return (row["followup_count"] or 0) if row else 0


def _prepare_followup(investigator_id, cfg):
    """Load PI + original email + generate the follow-up draft. Returns (subject, body, followup_num) or (None, None, 0)."""
    inv = _get_investigator_info(investigator_id)
    if not inv:
        return None, None, 0, "Investigator not found"

    original_email = _get_original_email(investigator_id)
    date_contacted = _get_date_contacted(investigator_id)
    followup_count = _get_followup_count(investigator_id)

    followup_num = followup_count + 1
    if followup_num > cfg["max_followups"]:
        return None, None, 0, "Max follow-ups reached"

    subject, body = generate_followup(
        inv["name"], followup_num, original_email, date_contacted, inv.get("department")
    )
    return subject, body, followup_num, inv


def send_single_followup(investigator_id, attachments=None, progress_callback=None):
    cfgs = get_followup_config()
    gate_ok, gate_msg = _pre_send_gate()
    if not gate_ok:
        return False, gate_msg

    subject, body, followup_num, inv = _prepare_followup(investigator_id, cfgs)
    if not subject:
        return False, inv

    idempotency_key = f"fu_{investigator_id}_{followup_num}_{date.today().isoformat()}"
    if has_idempotency_key(idempotency_key):
        return False, "Follow-up already sent today"

    draft_id = insert_email_draft({
        "recipient_type": "investigator",
        "recipient_id": investigator_id,
        "recipient_name": inv["name"],
        "recipient_email": inv["email"],
        "draft_text": body,
        "subject": subject,
        "followup_number": followup_num,
        "status": "draft",
        "idempotency_key": idempotency_key,
        "sent_by": "followup",
    })

    claimed = claim_draft_for_sending(draft_id, sent_by="followup")
    if not claimed:
        return False, "Draft already claimed"

    ok, msg = send_email(inv["name"], inv["email"], subject, body, attachments)

    if ok:
        increment_followup_count(investigator_id)
        mark_draft_sent(draft_id)
        schedule_next_followup(investigator_id, cfgs["interval_days"], cfgs["max_followups"])
        clear_followup_sending(investigator_id)
        return True, f"Follow-up #{followup_num} sent"
    else:
        mark_draft_failed(draft_id)
        clear_followup_sending(investigator_id)
        logger.warning("Follow-up %s failed for PI %s: %s", followup_num, investigator_id, msg)
        return False, f"Send failed: {msg}"


def send_due_followups(attachments=None, progress_callback=None):
    due = get_due_followups(claim=True)
    sent = 0
    failed = 0
    skipped = 0
    for i, inv in enumerate(due):
        if progress_callback:
            progress_callback(i + 1, len(due), inv["name"])
        inv_id = inv["investigator_id"] if "investigator_id" in inv.keys() else inv["id"]
        ok, msg = send_single_followup(inv_id, attachments)
        clear_followup_sending(inv_id)
        if ok:
            sent += 1
        elif "Max follow-ups" in msg or "already" in msg:
            skipped += 1
        else:
            failed += 1
    return sent, failed, skipped


def _get_investigator_info(investigator_id):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT i.name, i.email, i.department, i.title, i.keywords, i.research_summary
        FROM investigators i WHERE i.id = ?
    """, (investigator_id,))
    row = cursor.fetchone()
    conn.close()
    return dict(row) if row else None


def send_single_followup_scheduled(investigator_id, send_at, attachments=None):
    cfg = get_followup_config()
    gate_ok, gate_msg = _pre_send_gate()
    if not gate_ok:
        return False, gate_msg

    subject, body, followup_num, inv = _prepare_followup(investigator_id, cfg)
    if not subject:
        return False, inv

    idempotency_key = f"fu_{investigator_id}_{followup_num}_{date.today().isoformat()}"
    if has_idempotency_key(idempotency_key):
        return False, "Follow-up already scheduled"

    draft_id = insert_email_draft({
        "recipient_type": "investigator",
        "recipient_id": investigator_id,
        "recipient_name": inv["name"],
        "recipient_email": inv["email"],
        "draft_text": body,
        "subject": subject,
        "followup_number": followup_num,
        "status": "draft",
        "idempotency_key": idempotency_key,
        "sent_by": "followup_scheduled",
    })

    if isinstance(send_at, str):
        send_at = datetime.fromisoformat(send_at)

    ok, msg = send_scheduled(inv["name"], inv["email"], subject, body, send_at, attachments)

    if ok:
        increment_followup_count(investigator_id)
        mark_draft_sent(draft_id)
        schedule_next_followup(investigator_id, cfg["interval_days"], cfg["max_followups"])
        clear_followup_sending(investigator_id)
        return True, f"Follow-up #{followup_num} scheduled for {send_at.strftime('%Y-%m-%d %H:%M')}"
    else:
        mark_draft_failed(draft_id)
        clear_followup_sending(investigator_id)
        logger.warning("Scheduled follow-up %s failed for PI %s: %s", followup_num, investigator_id, msg)
        return False, f"Scheduled send failed: {msg}"


def send_due_followups_scheduled(send_at, attachments=None, progress_callback=None):
    due = get_due_followups(claim=True)
    sent = 0
    failed = 0
    skipped = 0
    for i, inv in enumerate(due):
        if progress_callback:
            progress_callback(i + 1, len(due), inv["name"])
        inv_id = inv["investigator_id"] if "investigator_id" in inv.keys() else inv["id"]
        ok, msg = send_single_followup_scheduled(inv_id, send_at, attachments)
        clear_followup_sending(inv_id)
        if ok:
            sent += 1
        elif "Max follow-ups" in msg or "already" in msg:
            skipped += 1
        else:
            failed += 1
    return sent, failed, skipped