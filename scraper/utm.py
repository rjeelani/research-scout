import logging
from typing import List, Dict
from bs4 import BeautifulSoup
from scraper.base import safe_request, clean_text, make_absolute, is_research_stream

logger = logging.getLogger(__name__)

UTM_BASE = "https://www.utm.utoronto.ca"

UTM_TARGETS = [
    (f"{UTM_BASE}/biology/people/category/biology-faculty", "Biology"),
]


def scrape_utm() -> List[Dict]:
    """Scrape UTM Biology faculty.

    Returns:
        List of investigator dicts ready for database insertion.
    """
    results = []

    for url, department in UTM_TARGETS:
        try:
            html = safe_request(url)
            if not html:
                logger.warning(f"Failed to fetch UTM page: {url}")
                continue

            soup = BeautifulSoup(html, "lxml")
            dept_count = 0

            for card in soup.select("li.people-card"):
                try:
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

                    link = card.select_one(".people-name a[href]")
                    profile_url = make_absolute(UTM_BASE, link["href"]) if link else ""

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
                    dept_count += 1
                except Exception as e:
                    logger.debug(f"Error parsing UTM person entry: {e}")
                    continue

            logger.info(f"UTM {department}: {dept_count} PIs found")
        except Exception as e:
            logger.error(f"Failed to scrape UTM department {department}: {e}")
            continue

    return results
