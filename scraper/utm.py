from bs4 import BeautifulSoup
from scraper.base import safe_request, clean_text, make_absolute, is_research_stream

UTM_BASE = "https://www.utm.utoronto.ca"

UTM_TARGETS = [
    (f"{UTM_BASE}/biology/people/category/biology-faculty", "Biology"),
]

def scrape_utm():
    results = []

    for url, department in UTM_TARGETS:
        html = safe_request(url)
        if not html:
            continue

        soup = BeautifulSoup(html, "lxml")

        for card in soup.select("li.people-card"):
            name_el = card.select_one(".people-name a span.field--name-title, .people-name a")
            if not name_el:
                continue
            name = clean_text(name_el.get_text())
            if not name or len(name.split()) < 2:
                continue

            title_el = card.select_one(".people-position .field-items")
            title = clean_text(title_el.get_text()) if title_el else ""

            if not is_research_stream(title):
                continue

            email_el = card.select_one('.people-email a[href^="mailto:"]')
            email = ""
            if email_el:
                email = email_el["href"].replace("mailto:", "").split("?")[0].strip().lower()

            profile_path = name_el.get("href", "")
            profile_url = make_absolute(UTM_BASE, profile_path)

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
