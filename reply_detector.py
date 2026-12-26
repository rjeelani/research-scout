"""Find replies and bounces in Gmail and stop follow-ups to people who answered.

A message counts only if it is in a thread this app started, or comes from the
exact address of a PI who was contacted. Everything else in the inbox is left
alone: it is not read, classified or sent to the LLM.
"""
import logging
import re
from datetime import date, datetime

import config
import ollama_client
from database import get_connection, log_email_event, update_pipeline_status
from decision_log import log_reply_classified

logger = logging.getLogger(__name__)

_NEGATIVE = [re.compile(p, re.I) for p in (
    r"(?:\bnot|n['\u2019]t|\bno longer) (?:\w+ ){0,3}(?:accepting|taking|looking|hiring|recruiting|interested|available)\b",
    r"\b(?:cannot|can't|can not|unable to|not able to|won't be able to) (?:\w+ ){0,2}(?:take|accept|supervise|host|offer|accommodate)\b",
    r"\bno (?:\w+ ){0,3}(?:openings?|positions?|vacanc(?:y|ies)|space|room|capacity|funding)\b",
    r"\b(?:lab|group|team|we) (?:is|are|am)(?: \w+)? full\b",
    r"\bunfortunately\b", r"\bregret\b", r"\bnot (?:a )?(?:good|right) fit\b",
    r"\b(?:do not|don't) have (?:\w+ ){0,3}(?:openings?|positions?|space|room|capacity|funding)\b",
)]
_POSITIVE = [re.compile(p, re.I) for p in (
    r"\b(?:happy|glad|love|like|pleased) to (?:\w+ ){0,2}(?:meet|chat|talk|discuss|speak|hear)\b",
    r"\b(?:let's|let us|can we|could we|shall we) (?:\w+ ){0,2}(?:meet|chat|talk|schedule|set up)\b",
    r"\b(?:please|could you|can you) (?:\w+ ){0,2}send\b", r"\bsounds (?:good|great)\b",
    r"\bi(?:'m| am) interested\b", r"\bavailable to meet\b", r"\blooking forward to\b",
    r"\b(?:we|i) (?:do )?have (?:an? )?(?:opening|position|project|spot)\b",
    r"\bwhen are you (?:free|available)\b",
)]
_AUTO_REPLY = [re.compile(p, re.I) for p in (
    r"\bout of (?:the )?office\b", r"\bauto(?:matic)?[- ]?(?:reply|response)\b", r"\bon (?:vacation|annual leave|sabbatical)\b",
    r"\blimited access to (?:my )?e-?mail\b",
)]
_BOUNCE_SENDERS = ("mailer-daemon@", "postmaster@")


def strip_quoted_text(body):
    """Keep only what they wrote, so our own quoted email is never classified."""
    lines = []
    for line in (body or "").splitlines():
        stripped = line.strip()
        if re.match(r"^(On .+wrote:|-{2,} ?Original Message ?-{2,}|_{10,}|From: .+)$", stripped, re.I):
            break
        if re.match(r"^On .+(?:\d{4}|[AP]M)", stripped) and "," in stripped and len(stripped) > 25:
            break
        if not stripped.startswith(">"):
            lines.append(line)
    return "\n".join(lines).strip()


def classify_reply(email_body):
    if not email_body:
        return "neutral"
    if any(p.search(email_body) for p in _AUTO_REPLY):
        return "auto_reply"
    negative = sum(1 for p in _NEGATIVE if p.search(email_body))
    remaining = email_body
    for p in _NEGATIVE:
        remaining = p.sub(" ", remaining)
    positive = sum(1 for p in _POSITIVE if p.search(remaining))
    if positive and negative:
        return "neutral"  # mixed signals: a person should read it
    if positive:
        return "positive" if positive >= 2 else "likely_positive"
    if negative:
        return "negative" if negative >= 2 else "likely_negative"
    return "neutral"


def _classify_with_llm(body):
    allowed = ("positive", "negative", "neutral", "auto_reply", "referral", "conditional")
    result = ollama_client.generate_json(f"""A professor replied to an undergraduate asking to join their lab.
REPLY:
{body[:1500]}

Return only JSON: {{"classification": one of {', '.join(allowed)}}}
positive = wants to talk or asks for documents; negative = no space or not interested; referral = names someone else
to contact; conditional = maybe later or apply elsewhere; auto_reply = automatic message; neutral = anything else.""",
                                         temperature=0, max_tokens=60, timeout=30)
    label = (result or {}).get("classification")
    return label if label in allowed else None


def _find_investigator(message):
    """Match by thread first, then by the exact address of someone we contacted. Never by domain."""
    conn = get_connection()
    try:
        if message.get("thread_id"):
            row = conn.execute("""
                SELECT i.id, i.name, i.email FROM email_drafts d JOIN investigators i ON i.id = d.recipient_id
                WHERE d.thread_id = ? AND d.status IN ('sent', 'bounced') LIMIT 1
            """, (message["thread_id"],)).fetchone()
            if row:
                return dict(row)
        rows = conn.execute("""
            SELECT i.id, i.name, i.email FROM investigators i JOIN pipeline_status p ON p.investigator_id = i.id
            WHERE LOWER(i.email) = LOWER(?) AND p.date_contacted IS NOT NULL
        """, ((message.get("sender_email") or "").strip(),)).fetchall()
        return dict(rows[0]) if len(rows) == 1 else None
    finally:
        conn.close()


def _find_failed_recipient(notice):
    """The one person we emailed whose address a delivery notice names."""
    from scraper.base import EMAIL_RE
    addresses = {a.lower().strip(".") for a in EMAIL_RE.findall(notice)}
    addresses -= {config.SENDER_EMAIL.strip().lower(), config.CONTACT_EMAIL.strip().lower()}  # notices often quote you
    conn = get_connection()
    try:
        rows = conn.execute("""
            SELECT DISTINCT i.id, i.name, i.email, LOWER(TRIM(d.recipient_email)) AS sent_to
            FROM email_drafts d JOIN investigators i ON i.id = d.recipient_id WHERE d.status = 'sent'
        """).fetchall()
    finally:
        conn.close()
    named = [dict(r) for r in rows if r["sent_to"] in addresses]
    return named[0] if len(named) == 1 else None


def _already_processed(message_ids):
    conn = get_connection()
    try:
        return {r["message_id"] for r in conn.execute("SELECT message_id FROM processed_messages")} & set(message_ids)
    finally:
        conn.close()


def _mark_processed(message_id):
    conn = get_connection()
    try:
        conn.execute("INSERT OR IGNORE INTO processed_messages VALUES (?, ?)", (message_id, datetime.now().isoformat()))
        conn.commit()
    finally:
        conn.close()


def check_and_process_replies():
    """Process new Gmail replies and bounces. Returns a list describing each one."""
    return check_inbox()[0]


def check_inbox():
    """Like check_and_process_replies(), but returns (replies, complete).

    complete is False when the inbox could not be read, or only partly.
    """
    import config
    if config.EMAIL_TRANSPORT != "gmail":
        return [], False  # Outlook replies are marked by hand on the Follow-Ups page
    import gmail_sender
    if not gmail_sender.is_available():
        return [], False
    conn = get_connection()
    first = conn.execute("""
        SELECT MIN(day) FROM (SELECT MIN(date_contacted) AS day FROM pipeline_status
                              UNION SELECT MIN(sent_date) FROM email_drafts WHERE status IN ('sent', 'bounced'))
    """).fetchone()[0]
    conn.close()
    if not first:
        return [], True

    # Nothing before the first email can be a reply. After three months an answer is unlikely.
    days = min(90, (date.today() - date.fromisoformat(first[:10])).days + 2)
    refs = gmail_sender.list_recent_message_ids(days=days)
    done = _already_processed([m for m, _ in refs])
    processed = []
    complete = len(refs) < gmail_sender.MAX_LISTED
    for message_id, _ in reversed(refs):  # oldest first
        if message_id in done:
            continue
        try:
            result = _process_message(gmail_sender, message_id, config)
        except Exception as e:
            logger.warning("Could not process message %s, will retry: %s", message_id, e)
            complete = False
            continue
        _mark_processed(message_id)
        if result:
            processed.append(result)
    return processed, complete


def _process_message(gmail, message_id, config):
    message = gmail.get_message_headers(message_id)
    sender = message["sender_email"]
    if not sender or sender in {config.SENDER_EMAIL.lower(), config.CONTACT_EMAIL.lower()}:
        return None
    if sender.startswith(_BOUNCE_SENDERS):
        notice = gmail.get_message_text(message_id)
        inv, thread_id = _find_investigator(message), message.get("thread_id")
        if not inv:  # many notices arrive as a conversation of their own, but they name the address that failed
            inv, thread_id = _find_failed_recipient(message.get("failed_recipients") or notice or ""), ""
        if not inv or _only_delayed(message["subject"], notice):
            return None  # not ours, or still being delivered: writing again now could reach them twice
        process_bounce(inv["id"], message["subject"], thread_id)
        classification = "bounced"
    else:
        inv = _find_investigator(message)
        if not inv:
            return None
        body = strip_quoted_text(gmail.get_message_text(message_id))
        rule_based = classify_reply(body)
        if message["auto_submitted"] or rule_based == "auto_reply":
            classification = "auto_reply"
        else:
            classification = _classify_with_llm(body) or rule_based
        process_reply(inv["id"], message["subject"], body, classification)
    return {"investigator_id": inv["id"], "investigator_name": inv["name"], "sender": sender,
            "subject": message["subject"], "classification": classification}


def _only_delayed(subject, text):
    return bool(re.search(r"\(delay\)|\bdelayed\b|temporary (?:problem|failure|error)|will (?:continue to |keep )?(?:retry|try(?:ing)? again)",
                          f"{subject} {(text or '')[:3000]}", re.I))


def process_bounce(investigator_id, subject="", thread_id="", draft_id=None):
    from database import mark_bounced
    log_email_event(investigator_id, "bounced", metadata={"subject": subject})
    return mark_bounced(investigator_id, thread_id, draft_id)


def process_reply(investigator_id, reply_subject, reply_body, classification=None):
    """Record a reply. Any real reply stops follow-ups; an auto-reply does not."""
    from followup_scheduler import mark_replied
    classification = classification or classify_reply(reply_body)
    preview = (reply_body or "")[:500]
    if classification == "auto_reply":
        log_email_event(investigator_id, "auto_reply", metadata={"subject": reply_subject})
        return classification

    log_email_event(investigator_id, "replied",
                    metadata={"subject": reply_subject, "body_preview": preview, "classification": classification})
    log_reply_classified(investigator_id, f"Reply classified as {classification}",
                         metadata={"subject": reply_subject, "classification": classification})
    # Only a clear "no" closes a PI. A hunch from one keyword is left for a person to read.
    status = "rejected" if classification == "negative" else "replied"
    update_pipeline_status(investigator_id, status, notes=f"Reply ({classification}): {preview[:200]}")
    mark_replied(investigator_id)
    return classification
