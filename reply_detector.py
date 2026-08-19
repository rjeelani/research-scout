import re
import json
import logging
import requests
from datetime import datetime
from database import get_connection, log_email_event, update_pipeline_status
from decision_log import log_reply_classified
from config import OLLAMA_MODEL, OLLAMA_BASE_URL

logger = logging.getLogger(__name__)

POSITIVE_KEYWORDS = [
    "happy to", "glad to", "would be great", "sounds good", "interested",
    "let's meet", "let me know", "happy to meet", "looking forward",
    "can schedule", "available to meet", "send me", "please send",
    "thank you for", "great to hear", "wonderful", "excellent",
]

NEGATIVE_KEYWORDS = [
    "not accepting", "no openings", "full", "unable to", "cannot take",
    "regret", "unfortunately", "not taking", "no positions",
    "contact someone else", "try another", "not a good fit",
    "not interested", "not looking", "no vacancies", "unable to supervise",
]

NEGATION_PREFIXES = [
    "not ", "no ", "unable to ", "cannot ", "can't ", "won't ",
    "don't ", "doesn't ", "isn't ", "aren't ",
]

AUTO_REPLY_KEYWORDS = [
    "out of office", "auto-reply", "automatic reply", "on vacation",
    "away from", "will respond soon", "automatic response",
]


def classify_reply(email_body):
    if not email_body:
        return "neutral"

    body_lower = email_body.lower()

    for keyword in AUTO_REPLY_KEYWORDS:
        if keyword in body_lower:
            return "auto_reply"

    positive_count = 0
    negative_count = 0

    for kw in POSITIVE_KEYWORDS:
        if kw in body_lower:
            has_negation = False
            for neg in NEGATION_PREFIXES:
                idx = body_lower.find(kw)
                if idx > 0:
                    before = body_lower[max(0, idx - 20):idx]
                    if any(n in before for n in NEGATION_PREFIXES):
                        has_negation = True
                        break
            if has_negation:
                negative_count += 1
            else:
                positive_count += 1

    for kw in NEGATIVE_KEYWORDS:
        if kw in body_lower:
            negative_count += 1

    if positive_count > negative_count and positive_count >= 2:
        return "positive"
    elif negative_count > positive_count and negative_count >= 2:
        return "negative"
    elif positive_count > 0:
        return "likely_positive"
    elif negative_count > 0:
        return "likely_negative"
    else:
        return "neutral"


def classify_reply_ollama(email_body, pi_name="", original_subject=""):
    if not email_body:
        return {"classification": "neutral", "confidence": 0.5, "action": "No action needed"}

    prompt = f"""Classify this reply from a research PI to an undergraduate student who asked about joining their lab.

Reply: "{email_body[:500]}"

Return ONLY valid JSON:
{{
  "classification": "positive" | "negative" | "neutral" | "auto_reply" | "referral" | "conditional",
  "confidence": float,
  "action": "string — exactly what the student should do next",
  "key_phrase": "string — the specific phrase that drove your classification",
  "urgency": "high" | "medium" | "low",
  "referral_contact": "string or null — name/email if PI referred to someone else"
}}

Definitions:
- positive: PI expresses interest, asks for CV/transcript, proposes meeting
- negative: Not accepting students, lab is full, no funding, "not the right fit"
- neutral: Vague acknowledgment, no commitment either way
- auto_reply: Out of office or automated bounce
- referral: PI redirects to another person (extract their name/email if mentioned)
- conditional: PI is open but conditional ("email me in September", "apply through the grad portal", "check back next term")"""

    try:
        resp = requests.post(
            f"{OLLAMA_BASE_URL}/api/generate",
            json={
                "model": OLLAMA_MODEL,
                "prompt": prompt,
                "stream": False,
                "options": {
                    "temperature": 0.3,
                    "num_predict": 300,
                },
            },
            timeout=30,
        )
        if resp.status_code == 200:
            raw = resp.json().get("response", "").strip()
            raw = re.sub(r'^```(?:json)?\s*', '', raw)
            raw = re.sub(r'\s*```$', '', raw)
            parsed = json.loads(raw)

            valid_classifications = ["positive", "negative", "neutral", "auto_reply", "referral", "conditional"]
            classification = parsed.get("classification", "neutral")
            if classification not in valid_classifications:
                classification = "neutral"

            return {
                "classification": classification,
                "confidence": float(parsed.get("confidence", 0.7)),
                "action": parsed.get("action", ""),
                "key_phrase": parsed.get("key_phrase", ""),
                "urgency": parsed.get("urgency", "low"),
                "referral_contact": parsed.get("referral_contact"),
            }
    except Exception as e:
        logger.debug(f"Ollama reply classification failed: {e}")

    return None


def _find_investigator_by_email(sender_email):
    if not sender_email:
        return None

    conn = get_connection()
    cursor = conn.cursor()
    sender_lower = sender_email.lower().strip()

    cursor.execute("""
        SELECT id, name, email FROM investigators
        WHERE LOWER(email) = ?
    """, (sender_lower,))
    row = cursor.fetchone()
    if row:
        conn.close()
        return dict(row)

    sender_domain = sender_lower.split("@")[-1] if "@" in sender_lower else ""
    if sender_domain:
        cursor.execute("""
            SELECT id, name, email FROM investigators
            WHERE LOWER(email) LIKE ?
            AND email IS NOT NULL AND email != ''
        """, (f"%@{sender_domain}%",))
        rows = cursor.fetchall()
        if rows:
            sender_prefix = sender_lower.split("@")[0] if "@" in sender_lower else ""
            for row in rows:
                inv_email = (row["email"] or "").lower()
                inv_prefix = inv_email.split("@")[0] if "@" in inv_email else ""
                if sender_prefix and inv_prefix and (sender_prefix in inv_prefix or inv_prefix in sender_prefix):
                    conn.close()
                    return dict(row)
            conn.close()
            return dict(rows[0])

    conn.close()
    return None


def _mark_message_read(message_id):
    try:
        import gmail_sender
        if gmail_sender.is_available():
            gmail_sender.mark_as_read(message_id)
    except Exception as e:
        logger.debug(f"Failed to mark message as read: {e}")


def check_and_process_replies():
    """Check for replies via Gmail API."""
    replies = _check_replies_gmail()

    processed = []
    for reply in replies:
        sender = reply.get("sender_email", "")
        subject = reply.get("subject", "")
        body = reply.get("body", "")
        message_id = reply.get("message_id")

        ollama_result = classify_reply_ollama(body, original_subject=subject)
        if ollama_result:
            classification = ollama_result["classification"]
            if classification == "auto_reply":
                if message_id:
                    _mark_message_read(message_id)
                continue
            extra_data = {
                "confidence": ollama_result.get("confidence"),
                "action": ollama_result.get("action"),
                "key_phrase": ollama_result.get("key_phrase"),
                "urgency": ollama_result.get("urgency"),
                "referral_contact": ollama_result.get("referral_contact"),
            }
        else:
            classification = classify_reply(body)
            if classification == "auto_reply":
                if message_id:
                    _mark_message_read(message_id)
                continue
            extra_data = {}

        inv = _find_investigator_by_email(sender)
        if not inv:
            logger.info(f"Reply from unknown sender: {sender} ({subject})")
            if message_id:
                _mark_message_read(message_id)
            continue

        process_reply(inv["id"], subject, body, classification)
        if message_id:
            _mark_message_read(message_id)
        processed.append({
            "investigator_id": inv["id"],
            "investigator_name": inv["name"],
            "sender": sender,
            "subject": subject,
            "classification": classification,
            **extra_data,
        })

    return processed


def _check_replies_gmail():
    try:
        import gmail_sender
        if not gmail_sender.is_available():
            return []

        unread = gmail_sender.get_unread_messages(max_results=20)
        replies = []
        for msg in unread:
            subject = msg.get("subject", "")
            body = msg.get("body", "")
            sender_email = msg.get("sender_email", "")
            message_id = msg.get("message_id", "")

            is_reply = any(kw in subject.lower() for kw in ["re:", "reply", "response"])
            is_reply = is_reply or any(kw in body.lower() for kw in ["re:", "reply"])

            if is_reply:
                replies.append({
                    "subject": subject,
                    "body": body,
                    "sender_email": sender_email,
                    "sender_name": msg.get("sender_name", ""),
                    "message_id": message_id,
                })

        return replies
    except Exception as e:
        logger.debug(f"Gmail reply check failed: {e}")
        return []


def check_for_replies():
    return _check_replies_gmail()


def process_reply(investigator_id, reply_subject, reply_body, classification=None):
    if not classification:
        classification = classify_reply(reply_body)

    log_email_event(investigator_id, "replied", metadata={
        "subject": reply_subject,
        "body_preview": reply_body[:500] if reply_body else "",
        "classification": classification,
    })

    log_reply_classified(investigator_id,
                         f"Reply classified as {classification}: {(reply_body or '')[:100]}",
                         metadata={"subject": reply_subject, "classification": classification})

    if classification in ("positive", "likely_positive"):
        update_pipeline_status(investigator_id, "replied",
                               notes=f"Positive reply received: {reply_body[:200] if reply_body else ''}")
        try:
            from followup_scheduler import mark_replied
            mark_replied(investigator_id)
        except Exception:
            pass
    elif classification in ("negative", "likely_negative"):
        update_pipeline_status(investigator_id, "rejected",
                               notes=f"Negative reply: {reply_body[:200] if reply_body else ''}")
        try:
            from followup_scheduler import cancel_followups
            cancel_followups(investigator_id)
        except Exception:
            pass
    elif classification == "referral":
        update_pipeline_status(investigator_id, "replied",
                               notes=f"Referral received: {reply_body[:200] if reply_body else ''}")
        try:
            from followup_scheduler import mark_replied
            mark_replied(investigator_id)
        except Exception:
            pass
    elif classification == "conditional":
        update_pipeline_status(investigator_id, "replied",
                               notes=f"Conditional reply: {reply_body[:200] if reply_body else ''}")
        try:
            from followup_scheduler import mark_replied
            mark_replied(investigator_id)
        except Exception:
            pass
    elif classification == "auto_reply":
        logger.info(f"Auto-reply from investigator {investigator_id}, not updating status")
    else:
        update_pipeline_status(investigator_id, "replied",
                               notes=f"Reply received: {reply_body[:200] if reply_body else ''}")
        try:
            from followup_scheduler import mark_replied
            mark_replied(investigator_id)
        except Exception:
            pass

    return classification
