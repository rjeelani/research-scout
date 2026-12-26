import json
import logging

from scraper.playwright_base import PlaywrightScraper

logger = logging.getLogger(__name__)


HOSPITAL_TARGETS = [
    {
        "name": "Sunnybrook Research",
        "listing_url": "https://research.sunnybrook.ca/researchers/",
        "type": "cards",
        "card_selector": ".ajax-library__results--sb_researcher__card",
        "name_selector": '[class*="name-title"] a',
        "profile_link_selector": 'a[href*="/researchers/"]',
        "next_js": """() => {
            const next = document.querySelector('button.ajax-library__paginate--next');
            if (!next || next.disabled) return false;
            next.click();
            return true;
        }""",
    },
    {
        "name": "UHN",
        "listing_url": "https://www.uhnresearch.ca/researchers",
        "type": "uhn_list",
    },
    {
        "name": "SickKids",
        "listing_url": "https://www.sickkids.ca/en/research/researchers/",
        "type": "cards",
        "card_selector": 'a[href*="/en/staff/"]',  # each researcher is a plain link; cards here are news
        "name_selector": "",
        "profile_link_selector": "",
        "next_js": """() => {
            const pages = [...document.querySelectorAll('button.page')].filter(b => /^\\d+$/.test(b.textContent.trim()));
            const current = pages.find(b => b.classList.contains('active'));
            const next = current && pages.find(b => +b.textContent === +current.textContent + 1);
            if (!next) return false;
            next.click();
            return true;
        }""",
    },
]


def _scrape_hospital_cards(pw, dept):
    """Generic card-based hospital researcher listing."""
    selectors = json.dumps([dept["card_selector"], dept["name_selector"], dept["profile_link_selector"]])
    data = pw.evaluate_all(dept["listing_url"], f"""
        () => {{
            const [cardSel, nameSel, linkSel] = {selectors};
            const cards = document.querySelectorAll(cardSel);
            const results = [];
            const seen = new Set();
            cards.forEach(card => {{
                const nameEl = nameSel ? card.querySelector(nameSel) : card;
                if (!nameEl) return;
                const name = nameEl.textContent.trim();
                if (!name || name.length < 3 || seen.has(name)) return;
                seen.add(name);

                const link = linkSel ? card.querySelector(linkSel) : card;
                const url = link ? link.href : '';

                results.push({{ name, url }});
            }});
            return results;
        }}
    """, key="name", next_js=dept["next_js"])
    if not data:
        return []

    results = []
    for entry in data:
        results.append({
            "name": entry["name"],
            "title": "",
            "email": "",
            "department": dept["name"],
            "lab_url": "",
            "lab_status": "unknown",
            "source": "department",
            "keywords": "",
            "research_summary": "",
            "profile_url": entry.get("url", ""),
        })
    return results


def _scrape_uhn(pw, dept):
    """UHN researcher list — extract name from page title of each profile."""
    # First get all researcher links from listing
    links = pw.evaluate(dept["listing_url"], """
        () => {
            const links = document.querySelectorAll('a[href*="/researcher/"]');
            const seen = new Set();
            return Array.from(links)
                .filter(a => {
                    const h = a.href;
                    return h.includes('/researcher/') && !h.includes('/researchers-keywords') && !seen.has(h);
                })
                .map(a => {
                    seen.add(a.href);
                    return { text: a.textContent.trim(), href: a.href };
                });
        }
    """)
    if not links:
        return []

    # For each researcher, visit profile to get name from page title
    results = []
    for link in links:
        name = link["text"].strip()
        if not name or len(name) < 3:
            # Try extracting from URL as fallback
            url_path = link["href"].rstrip("/").split("/")[-1]
            name = url_path.replace("-", " ").title()
        results.append({
            "name": name,
            "title": "",
            "email": "",
            "department": dept["name"],
            "lab_url": "",
            "lab_status": "unknown",
            "source": "department",
            "keywords": "",
            "research_summary": "",
            "profile_url": link["href"],
        })
    return results


def scrape_hospitals():
    all_results = []

    with PlaywrightScraper(delay=0.2) as pw:
        for dept in HOSPITAL_TARGETS:
            try:
                if dept["type"] == "uhn_list":
                    results = _scrape_uhn(pw, dept)
                elif dept["type"] == "cards":
                    results = _scrape_hospital_cards(pw, dept)
                else:
                    results = []
                logger.info("Hospital %s: %s PIs", dept["name"], len(results))
            except Exception as e:
                logger.error("Hospital %s failed: %s", dept["name"], e)
                results = []
            all_results.extend(results)

    return all_results
