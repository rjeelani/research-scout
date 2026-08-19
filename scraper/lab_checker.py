from datetime import date
from bs4 import BeautifulSoup
from scraper.base import safe_request, clean_text
from database import get_connection, update_investigator

ACCEPTING_KEYWORDS = [
    "join our team", "join the lab", "join us", "open position", "positions available",
    "position available", "now hiring", "hiring", "openings", "apply",
    "volunteer", "undergraduate research", "summer student", "summer research",
    "prospective student", "prospective students", "we are looking for",
    "opportunities", "become a member", "current openings", "research positions",
    "undergraduate", "graduate student", "join my lab",
]

FULL_KEYWORDS = [
    "not accepting", "no positions", "currently full", "no openings",
    "closed", "not currently accepting", "no room", "we are not accepting",
    "no position available", "no vacancy",
]

ACCEPTING_OVERLAP_PENALTY = {"undergraduate", "student"}

def check_lab_sites():
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT id, name, lab_url
        FROM investigators
        WHERE lab_url IS NOT NULL AND lab_url != ''
          AND (last_checked IS NULL OR last_checked < date('now', '-30 days'))
    """)
    investigators = cursor.fetchall()
    conn.close()

    updated = 0
    for inv in investigators:
        html = safe_request(inv["lab_url"])
        if not html:
            continue

        text = clean_text(BeautifulSoup(html, "lxml").get_text()).lower()

        found_accepting = False
        found_full = False

        for kw in ACCEPTING_KEYWORDS:
            if kw in text:
                found_accepting = True
                break

        for kw in FULL_KEYWORDS:
            if kw in text:
                found_full = True
                break

        if found_full and not found_accepting:
            status = "full"
        elif found_accepting and not found_full:
            status = "accepting"
        elif found_accepting and found_full:
            status = "unknown"
        else:
            status = "unknown"

        update_investigator(inv["id"], lab_status=status, last_checked=date.today().isoformat())
        updated += 1

    return updated
