import re
from bs4 import BeautifulSoup
from scraper.base import safe_request, extract_emails, normalize_name
from database import insert_hospital_program

HOSPITAL_PROGRAM_PAGES = [
    {
        "url": "https://research.sunnybrook.ca/careers-and-students/summer-students/summer-student-research-program/",
        "hospital": "Sunnybrook",
        "program": "SRI Summer Student Research Program",
    },
    {
        "url": "https://uhntrainees.ca/summer-student-program/",
        "hospital": "UHN",
        "program": "STAR Summer Training and Research Program",
    },
    {
        "url": "https://www.sickkids.ca/en/research/research-training-centre/summer-research-program/",
        "hospital": "SickKids",
        "program": "SSuRe Summer Research Program",
    },
    {
        "url": "https://research.sunnybrook.ca/careers-and-students/summer-students/hurvitz-brain-sciences-summer-student-research-program/",
        "hospital": "Sunnybrook",
        "program": "Hurvitz Brain Sciences Summer Student Research Program",
    },
]

def scrape_hospital_programs():
    found = 0
    for target in HOSPITAL_PROGRAM_PAGES:
        html = safe_request(target["url"])
        if not html:
            continue

        soup = BeautifulSoup(html, "lxml")
        text = soup.get_text()

        emails = extract_emails(text)
        coordinator_email = ""
        for e in emails:
            e_lower = e.lower()
            if any(w in e_lower for w in ["summer.student", "ortadmin", "student", "program", "coordinator"]):
                if "utoronto" in e_lower or "sri" in e_lower or "sickkids" in e_lower:
                    coordinator_email = e
                    break
        if not coordinator_email and emails:
            coordinator_email = emails[0]

        # Only "Coordinator: Jane Smith" counts. No name is better than "Contact Us".
        named = re.search(r"\b(?:Coordinator|Director)\s*[:,\u2013-]\s*((?:Dr\. )?[A-Z][a-z]+ [A-Z][A-Za-z'-]+)", text)
        coordinator_name = normalize_name(named[1]) if named else ""

        notes = text[:500]

        insert_hospital_program({
            "hospital_name": target["hospital"],
            "program_name": target["program"],
            "coordinator_name": coordinator_name,
            "coordinator_email": coordinator_email,
            "program_url": target["url"],
            "notes": notes,
        })
        found += 1

    return found
