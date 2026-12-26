import logging
import re
from datetime import date

from bs4 import BeautifulSoup

from scraper.base import safe_request
from database import get_connection, update_investigator

logger = logging.getLogger(__name__)

_FULL = re.compile(
    r"(?:\bnot|n['\u2019]t|\bno longer)\s+(?:\w+\s+){0,3}(?:accepting|taking|recruiting|hiring|looking for)\b"
    r"|\bno\s+(?:\w+\s+){0,3}(?:openings?|positions?|vacanc(?:y|ies)|spots?|space)\b"
    r"|\blab\s+is\s+(?:currently\s+)?full\b"
    r"|\bpositions?\s+(?:are|is|have been)\s+(?:all\s+)?(?:closed|filled)\b", re.I)

_ACCEPTING = re.compile(
    r"\b(?:accepting|recruiting|hiring|seeking|looking for|welcomes?|taking)\s+(?:\w+[\s,]+){0,5}"
    r"(?:undergraduates?|students?|volunteers?|trainees?|research assistants?)\b"
    r"|\b(?:open|available)\s+positions?\b|\bpositions?\s+(?:are\s+)?available\b"
    r"|\binterested\s+(?:undergraduate\s+)?students?\s+(?:should|can|are|may)\b"
    r"|\bprospective\s+(?:undergraduate\s+)?students?\s+(?:should|can|are|may)\b", re.I)


def classify_availability(text):
    """Read what a lab page says about openings: 'full', 'accepting' or 'unknown'."""
    if _FULL.search(text or ""):
        return "full"  # checked first: "not accepting students" contains "accepting students"
    return "accepting" if _ACCEPTING.search(text or "") else "unknown"


def detect_all_availability(batch_size=200):
    """Check lab sites that have not been read in the last 30 days. Returns how many gave an answer."""
    conn = get_connection()
    labs = conn.execute("""
        SELECT id, lab_url FROM investigators
        WHERE lab_url LIKE 'http%' AND lab_status = 'unknown'
          AND (last_checked IS NULL OR last_checked < date('now', '-30 days'))
        ORDER BY score DESC LIMIT ?
    """, (batch_size,)).fetchall()
    conn.close()

    answered = 0
    for lab in labs:
        html = safe_request(lab["lab_url"], retries=0)
        status = "unknown"
        if html:
            status = classify_availability(" ".join(BeautifulSoup(html, "lxml").get_text(" ").split()))
        update_investigator(lab["id"], lab_status=status, last_checked=date.today().isoformat())
        answered += status != "unknown"
    return answered
