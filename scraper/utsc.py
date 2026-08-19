from bs4 import BeautifulSoup
from scraper.base import safe_request, clean_text, make_absolute, is_research_stream

CMS_BASE = "https://www.utsc.utoronto.ca"

UTSC_TARGETS = [
    (f"{CMS_BASE}/cms/computer-science", "Computer Science (CMS)"),
    (f"{CMS_BASE}/cms/mathematics", "Mathematics (CMS)"),
    (f"{CMS_BASE}/cms/statistics", "Statistics (CMS)"),
]

def scrape_utsc():
    results = []

    for url, department in UTSC_TARGETS:
        html = safe_request(url)
        if not html:
            continue

        soup = BeautifulSoup(html, "lxml")

        for person_div in soup.select(".person"):
            name_el = person_div.select_one("h2 a")
            if not name_el:
                continue
            name = clean_text(name_el.get_text())
            if not name or len(name.split()) < 2:
                continue

            title_el = person_div.select_one(".admin-title div")
            title = clean_text(title_el.get_text()) if title_el else ""

            if not is_research_stream(title):
                continue

            email_el = person_div.select_one('a[href^="mailto:"]')
            email = ""
            if email_el:
                email = email_el["href"].replace("mailto:", "").split("?")[0].strip().lower()

            profile_path = name_el.get("href", "")
            profile_url = make_absolute(CMS_BASE, profile_path)

            results.append({
                "name": name,
                "title": title,
                "email": email,
                "department": department,
                "lab_url": "",
                "lab_status": "unknown",
                "source": "department",
                "keywords": "",
                "research_summary": "",
                "profile_url": profile_url,
                "publications": [],
            })

    return results
