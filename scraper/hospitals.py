from scraper.playwright_base import PlaywrightScraper


HOSPITAL_TARGETS = [
    {
        "name": "Sunnybrook Research",
        "listing_url": "https://research.sunnybrook.ca/researchers/",
        "type": "cards",
        "card_selector": ".ajax-library__results--sb_researcher__card",
        "name_selector": "h3, h4, .title",
        "profile_link_selector": 'a[href*="/researchers/"]',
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
        "card_selector": ".card",
        "name_selector": ".card-title, h3",
        "profile_link_selector": 'a.card-link, a[href*="/research/"]',
    },
]


def _scrape_hospital_cards(pw, dept):
    """Generic card-based hospital researcher listing."""
    data = pw.evaluate(dept["listing_url"], f"""
        () => {{
            const cards = document.querySelectorAll('{dept["card_selector"]}');
            const results = [];
            const seen = new Set();
            cards.forEach(card => {{
                const nameEl = card.querySelector('{dept["name_selector"]}');
                if (!nameEl) return;
                const name = nameEl.textContent.trim();
                if (!name || name.length < 3 || seen.has(name)) return;
                seen.add(name);

                const link = card.querySelector('{dept["profile_link_selector"]}');
                const url = link ? link.href : '';

                results.push({{ name, url }});
            }});
            return results;
        }}
    """)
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
                print(f"  Hospital {dept['name']}: {len(results)} PIs")
            except Exception as e:
                print(f"  Hospital {dept['name']}: ERROR - {e}")
                results = []
            all_results.extend(results)

    return all_results
