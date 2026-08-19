import re
import json
import logging
import requests
from datetime import date, timedelta
from config import CONTACT_NAME, CONTACT_STUDENT_NUMBER, CONTACT_PHONE, SENDER_EMAIL, OLLAMA_MODEL, OLLAMA_BASE_URL

logger = logging.getLogger(__name__)


def _get_last_name(full_name):
    if not full_name:
        return ""
    name = full_name.strip()
    if "," in name:
        return name.split(",", 1)[0].strip()
    parts = name.split()
    return parts[-1] if parts else name


def _days_ago_text(date_contacted):
    if not date_contacted:
        return "recently"
    try:
        if isinstance(date_contacted, str):
            contacted = date.fromisoformat(date_contacted)
        else:
            contacted = date_contacted
        days = (date.today() - contacted).days
    except Exception:
        return "recently"

    if days <= 1:
        return "yesterday"
    elif days <= 7:
        return "last week"
    elif days <= 14:
        return "about two weeks ago"
    elif days <= 21:
        return "about three weeks ago"
    elif days <= 30:
        return "about a month ago"
    else:
        return f"{days} days ago"


def generate_followup(pi_name, followup_number, original_email=None,
                      date_contacted=None, department=None,
                      student_profile=None, latest_paper=None):
    """Generate a follow-up email. Returns (subject, body)."""
    last_name = _get_last_name(pi_name)

    if followup_number == 1:
        result = _generate_followup_ollama(
            pi_name, followup_number, original_email, date_contacted,
            department, student_profile, latest_paper
        )
        if result:
            return result
        return _generate_followup_1_template(last_name, original_email, date_contacted,
                                              student_profile, latest_paper)
    else:
        result = _generate_followup_ollama(
            pi_name, followup_number, original_email, date_contacted,
            department, student_profile, latest_paper
        )
        if result:
            return result
        return _generate_followup_2_template(last_name, original_email, date_contacted)


def _generate_followup_ollama(pi_name, followup_number, original_email,
                               date_contacted, department, student_profile, latest_paper):
    """Generate follow-up using Ollama. Returns (subject, body) or None."""
    last_name = _get_last_name(pi_name)
    days_text = _days_ago_text(date_contacted)

    hook = ""
    if latest_paper:
        paper_title = latest_paper.get("title", "")
        journal = latest_paper.get("journal", "")
        year = latest_paper.get("year", "")
        if paper_title:
            hook = f"Recent paper: \"{paper_title}\" in {journal} ({year})"

    if student_profile:
        try:
            top_courses = json.loads(student_profile.get("top_courses", "[]") or "[]")
            if top_courses:
                recent_course = top_courses[0].get("course", "")
                if recent_course and not hook:
                    hook = f"Completed course: {recent_course}"
        except Exception:
            pass

    if not hook:
        hook = "New development in the field or a relevant conference/workshop"

    original_question = ""
    if original_email:
        sentences = re.split(r'[.!?]+', original_email)
        for s in sentences:
            s = s.strip()
            if s.endswith("?") and len(s) > 20:
                original_question = s
                break

    prompt = f"""Write follow-up #{followup_number} to a cold research email that received no reply.

Original email sent: {days_text}
PI Name: Professor {last_name}
Department: {department or 'Unknown'}
Original research question: {original_question or 'Not available'}

New hook to open with:
{hook}

RULES:
- Under 100 words total
- Do NOT say: "I wanted to follow up", "checking in", "circling back", "just following up", "I hope you're well"
- Open sentence references the NEW hook only — not the original email
- One sentence naturally acknowledges the prior message
- End with the same research question from the original, slightly reworded
- Tone: peer curiosity, not supplication
- Sign off as {CONTACT_NAME}

Return ONLY valid JSON:
{{"subject": "Re: {{original_subject}}", "body": "string", "word_count": integer}}"""

    try:
        resp = requests.post(
            f"{OLLAMA_BASE_URL}/api/generate",
            json={
                "model": OLLAMA_MODEL,
                "prompt": prompt,
                "stream": False,
                "options": {
                    "temperature": 0.7,
                    "top_p": 0.9,
                    "num_predict": 300,
                },
            },
            timeout=60,
        )
        if resp.status_code == 200:
            raw = resp.json().get("response", "").strip()
            raw = re.sub(r'^```(?:json)?\s*', '', raw)
            raw = re.sub(r'\s*```$', '', raw)

            parsed = json.loads(raw)
            subject = parsed.get("subject", f"Re: research inquiry")
            body = parsed.get("body", "")
            word_count = len(body.split())

            if word_count <= 120 and body.strip().endswith("?"):
                return subject, body

    except Exception as e:
        logger.debug(f"Ollama follow-up generation failed: {e}")

    return None


def _generate_followup_1_template(last_name, original_email, date_contacted,
                                   student_profile, latest_paper):
    """Template-based follow-up #1."""
    days_text = _days_ago_text(date_contacted)

    subject = f"Following up — research inquiry"
    body = f"""Dear Dr. {last_name},

I reached out {days_text} about potential undergraduate research opportunities in your lab. I'm still very interested and would love to hear if there are any openings.

Best,
{CONTACT_NAME}
{SENDER_EMAIL}"""

    return subject, body


def _generate_followup_2_template(last_name, original_email, date_contacted):
    """Template-based follow-up #2 — final follow-up."""
    subject = f"Re: research inquiry"
    body = f"""Dear Dr. {last_name},

I know you're busy, so I'll keep this short. If there are no current openings, I completely understand. Either way, thank you for your time.

Best,
{CONTACT_NAME}
{SENDER_EMAIL}"""

    return subject, body
