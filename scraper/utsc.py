import logging
from typing import List, Dict
from bs4 import BeautifulSoup
from scraper.base import safe_request, clean_text, make_absolute, is_research_stream

logger = logging.getLogger(__name__)

CMS_BASE = "https://www.utsc.utoronto.ca"

UTSC_TARGETS = [
    (f"{CMS_BASE}/cms/computer-science", "Computer Science (CMS)"),
    (f"{CMS_BASE}/cms/mathematics", "Mathematics (CMS)"),
    (F"{CMS_BASE}/cms/statistics", "Statistics (CMS)"),
]


def scrape_utsc() -> List[Dict]:
    """Scrape UTSC Computer Science, Mathematics, and Statistics faculty.

    Returns:
        List of investigator dicts ready for database insertion.
    """
    results = []

    for url, department in UTSC_TARGETS:
        try:
            html = safe_request(url)
            if not html:
                logger.warning(f"Failed to fetch UTSC page: {url}")
                continue

            soup = BeautifulSoup(html, "lxml")
            dept_count = 0

            for person_div in soup.select(".person"):
                try:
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
                    dept_count += 1
                except Exception as e:
                    logger.debug(f"Error parsing UTSC person entry: {e}")
                    continue

            logger.info(f"UTSC {department}: {dept_count} PIs found")
        except Exception as e:
            logger.error(f"Failed to scrape UTSC department {department}: {e}")
            continue

    return results
