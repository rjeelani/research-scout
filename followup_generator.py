"""Write follow-up emails."""
import logging
from datetime import date, datetime

import config
import ollama_client

logger = logging.getLogger(__name__)

_BANNED = ("just following up", "checking in", "circling back", "hope you're well", "hope this email finds you")


def _get_last_name(full_name):
    from email_generator import _get_last_name as last_name
    return last_name(full_name)


def _days_ago_text(date_contacted):
    try:
        contacted = datetime.fromisoformat(str(date_contacted)).date()
    except ValueError:
        return "recently"
    days = (date.today() - contacted).days
    if days <= 1:
        return "recently"
    if days <= 6:
        return "a few days ago"
    if days <= 10:
        return "about a week ago"
    if days <= 17:
        return "about two weeks ago"
    if days <= 24:
        return "about three weeks ago"
    if days <= 45:
        return "about a month ago"
    return "a while ago"


def _signature():
    return "\n".join(x for x in ("Best,", config.CONTACT_NAME, config.SENDER_EMAIL) if x)


def generate_followup(pi_name, followup_number, original_email=None, date_contacted=None, department=None,
                      student_profile=None, latest_paper=None, original_subject=None):
    """Return (subject, body)."""
    last_name = _get_last_name(pi_name)
    subject = original_subject or "Undergraduate research in your lab"
    if not subject.lower().startswith("re:"):
        subject = f"Re: {subject}"
    text = _ollama_text(followup_number, original_email, date_contacted) or _template_text(followup_number, date_contacted)
    return subject, f"Dear Dr. {last_name},\n\n{text}\n\n{_signature()}"


def _template_text(number, date_contacted):
    when = _days_ago_text(date_contacted)
    if number == 1:
        return (f"I emailed you {when} about undergraduate research in your lab, and I'm still very interested. "
                "If you have a moment, could you let me know whether you expect to have any openings?")
    return ("I know you're busy, so I'll keep this short. If there's no space in your lab right now, I completely "
            "understand. If someone else would be better to ask, I'd be grateful for a pointer. Thank you for your time.")


def _ollama_text(number, original_email, date_contacted):
    if not original_email or not ollama_client.is_available():
        return None
    result = ollama_client.generate_json(f"""Write follow-up #{number} to the email below, which got no reply.
It was sent {_days_ago_text(date_contacted)}.

ORIGINAL EMAIL:
{original_email[:1500]}

Rules: 30 to 70 words. Plain and polite, from an undergraduate student. Mention the earlier email once.
Add no new facts about the student, the professor or any paper. No greeting and no sign-off.
Return only JSON: {{"body": "..."}}""", max_tokens=250, timeout=60)
    text = str((result or {}).get("body", "")).strip()
    if not 20 <= len(text.split()) <= 90 or any(p in text.lower() for p in _BANNED) or "[" in text:
        return None
    if text.lower().startswith(("dear", "hi ", "hello")) or config.CONTACT_NAME.lower() in text.lower():
        return None
    return text
