import re
from bs4 import BeautifulSoup
from urllib.parse import urljoin
from scraper.base import safe_request, clean_text
from database import (
    get_connection, get_or_create_institution, insert_investigator,
    init_pipeline_status
)

SUPERVISOR_SOURCES = [
    "https://www.utsc.utoronto.ca/physsci/research-supervisors",
]

def _extract_name_email_pairs(url):
    html = safe_request(url)
    if not html:
        return []
    soup = BeautifulSoup(html, "lxml")
    pairs = []
    seen_emails = set()
    for span in soup.select("span.supervisor-name"):
        name = clean_text(span.get_text())
        if not name or " " not in name:
            continue
        parent = span.parent
        email_a = parent.select_one("a[href^='mailto:']")
        if not email_a:
            email_a = soup.select_one(f"a[href^='mailto:'][href*='{name.split()[0].lower()}']")
        email = ""
        if email_a:
            email = email_a["href"].replace("mailto:", "").split("?")[0].strip().lower()
        if not email or email in seen_emails:
            continue
        seen_emails.add(email)
        pairs.append((name, email))
    return pairs

def import_usra_supervisors():
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT id, name, email FROM investigators")
    existing = {r["email"]: r["id"] for r in cursor.fetchall() if r["email"]}
    existing_names = {}
    cursor.execute("SELECT id, name FROM investigators")
    for r in cursor.fetchall():
        existing_names[r["name"].lower().strip()] = r["id"]
    conn.close()

    found = 0
    for url in SUPERVISOR_SOURCES:
        pairs = _extract_name_email_pairs(url)
        for name, email in pairs:
            name_lower = name.lower().strip()
            if name_lower in existing_names or email in existing:
                continue

            inst_id = get_or_create_institution("UTSC", "uoft_utsc")
            inv_id = insert_investigator({
                "name": name,
                "title": "Professor",
                "email": email,
                "department": "Physical & Environmental Sciences",
                "institution_id": inst_id,
                "lab_url": "",
                "lab_status": "accepting",
                "source": "usra",
                "keywords": "Confirmed research supervisor (takes undergraduate researchers)",
                "research_summary": "Listed as a research supervisor at UTSC Department of Physical & Environmental Sciences.",
                "score": 80,
                "profile_url": "",
            })
            init_pipeline_status(inv_id)
            existing_names[name_lower] = inv_id
            existing[email] = inv_id
            found += 1

    return found
