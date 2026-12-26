import logging
from typing import List, Dict
from scraper.playwright_base import PlaywrightScraper, is_research_stream

logger = logging.getLogger(__name__)

STG_DEPARTMENTS = [
    {
        "name": "Computer Science",
        "listing_url": "https://web.cs.toronto.edu/people/faculty-directory",
        "type": "table",
        "research_sections": ["Research Stream Faculty"],
        "exclude_sections": ["Teaching Stream Faculty", "Professors Emeriti",
                             "Cross-Appointed Faculty", "Status-Only Faculty", "Adjunct Faculty"],
    },
    {
        "name": "Cell & Systems Biology",
        "listing_url": "https://csb.utoronto.ca/people/faculty/?_campus=st-george&_appointment=full",
        "type": "cards",
        "card_selector": ".item",
        "name_selector": ".info h4",
        "title_selector": ".position",
        "profile_link_selector": 'a[href*="/faculty/"]',
    },
    {
        "name": "Ecology & Evolutionary Biology",
        "listing_url": "https://eeb.utoronto.ca/people/faculty/?location=st-george",
        "type": "eeb_table",
    },
    {
        "name": "Molecular Genetics",
        "listing_url": "https://www.moleculargenetics.utoronto.ca/faculty-directory",
        "type": "mailto_list",
    },
    {
        "name": "Biochemistry",
        "listing_url": "https://biochemistry.utoronto.ca/faculty-directory",
        "type": "mailto_list",
    },
    {
        "name": "Dalla Lana School of Public Health",
        "listing_url": "https://www.dlsph.utoronto.ca/faculty/database/",
        "type": "table",
    },
]


def _scrape_cs_table(pw, dept):
    """Scrape Computer Science faculty table."""
    results = []
    data = pw.evaluate(dept["listing_url"], """
        () => {
            const tables = document.querySelectorAll('table.blueTable');
            const all_rows = [];

            tables.forEach(table => {
                // Determine section from preceding h2
                let section = '';
                let prev = table.previousElementSibling;
                while (prev) {
                    if (prev.tagName === 'H2') {
                        section = prev.textContent.trim();
                        break;
                    }
                    prev = prev.previousElementSibling;
                }

                const rows = table.querySelectorAll('tbody tr');
                rows.forEach(row => {
                    const cells = row.querySelectorAll('td');
                    if (cells.length < 2) return;

                    const nameTd = cells[0];
                    const nameEl = nameTd.querySelector('a');
                    const name = nameEl ? nameEl.textContent.trim() : (nameTd.innerText || '').trim().split('\\n')[0].trim();
                    const html = nameTd.innerHTML;
                    const titleMatch = html.match(/<br>\\s*([^<]+)/);
                    const title = titleMatch ? titleMatch[1].trim() : '';

                    const contactTd = cells[1];
                    const emailEl = contactTd.querySelector('a[href*="mailto"]');
                    const email = emailEl ? emailEl.href.replace('mailto:', '').split('?')[0].trim().toLowerCase() : '';

                    all_rows.push({ name, title, email, section });
                });
            });
            return all_rows;
        }
    """)
    if not data:
        return []

    exclude_sections = dept.get("exclude_sections", [])
    for row in data:
        section = row.get("section", "")
        if any(excl in section for excl in exclude_sections):
            continue
        if not row["email"]:
            continue
        results.append({
            "name": row["name"],
            "title": row["title"],
            "email": row["email"],
            "department": dept["name"],
            "lab_url": "",
            "lab_status": "unknown",
            "source": "department",
            "keywords": "",
            "research_summary": "",
            "profile_url": "",
        })
    return results


def _scrape_cards(pw, dept):
    """Scrape faculty from card-based listing pages (e.g. CSB)."""
    data = pw.evaluate(dept["listing_url"], f"""
        () => {{
            const items = document.querySelectorAll('{dept["card_selector"]}');
            const results = [];
            const seen = new Set();

            items.forEach(item => {{
                const nameEl = item.querySelector('{dept["name_selector"]}');
                if (!nameEl) return;
                const name = nameEl.textContent.trim();
                if (!name || name.length < 3 || seen.has(name)) return;
                seen.add(name);

                const titleEl = item.querySelector('{dept["title_selector"]}');
                const title = titleEl ? titleEl.textContent.trim() : '';

                const link = item.querySelector('{dept["profile_link_selector"]}');
                const url = link ? link.href : '';

                results.push({{ name, title, url }});
            }});
            return results;
        }}
    """)
    if not data:
        return []

    results = []
    for entry in data:
        if not is_research_stream(entry["title"]):
            continue
        results.append({
            "name": entry["name"],
            "title": entry["title"],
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


def _scrape_mailto_list(pw, dept):
    """Scrape pages where emails are in mailto links with nearby names."""
    data = pw.evaluate_all(dept["listing_url"], """
        () => {
            const results = [];
            const seen = new Set();
            document.querySelectorAll('a[href*="mailto"]').forEach(a => {
                const email = a.href.replace('mailto:', '').split('?')[0].trim().toLowerCase();
                if (seen.has(email)) return;
                seen.add(email);

                const parent = a.closest('div, td, li');
                const text = parent ? parent.textContent : '';
                const lines = text.split('\\n').map(l => l.trim()).filter(l => l);

                // Find first capitalized word pair as name
                let name = '';
                for (const line of lines) {
                    const label = line.replace(/^(Email\\s*)+/i, '').trim();
                    if (/^\\p{Lu}\\S*(\\s+\\S+)+$/u.test(label) && label.length < 60) { name = label; break; }
                }

                results.push({ name, email });
            });
            return results;
        }
    """, key="email")
    if not data:
        return []

    results = []
    for entry in data:
        if not entry["name"] or not entry["email"]:
            continue
        results.append({
            "name": entry["name"],
            "title": "",
            "email": entry["email"],
            "department": dept["name"],
            "lab_url": "",
            "lab_status": "unknown",
            "source": "department",
            "keywords": "",
            "research_summary": "",
            "profile_url": "",
        })
    return results


def _scrape_table_generic(pw, dept):
    """Scrape from a generic table where name is first column."""
    data = pw.evaluate(dept["listing_url"], """
        () => {
            const results = [];
            const seen = new Set();
            const rows = document.querySelectorAll('table tbody tr, table tr');
            rows.forEach(row => {
                const cells = row.querySelectorAll('td');
                if (cells.length < 2) return;

                const name = cells[0].textContent.trim();
                if (!name || name.length < 3 || seen.has(name)) return;
                seen.add(name);

                const position = cells.length > 1 ? cells[1].textContent.trim() : '';

                // Look for email in any cell
                let email = '';
                for (let i = 0; i < cells.length; i++) {
                    const el = cells[i].querySelector('a[href*="mailto"]');
                    if (el) {
                        email = el.href.replace('mailto:', '').split('?')[0].trim().toLowerCase();
                        break;
                    }
                }

                results.push({ name, title: position, email });
            });
            return results;
        }
    """)
    if not data:
        return []

    results = []
    for entry in data:
        if not is_research_stream(entry["title"]):
            continue
        results.append({
            "name": entry["name"],
            "title": entry["title"],
            "email": entry["email"],
            "department": dept["name"],
            "lab_url": "",
            "lab_status": "unknown",
            "source": "department",
            "keywords": "",
            "research_summary": "",
            "profile_url": "",
        })
    return results


def _scrape_eeb_table(pw, dept):
    """Scrape EEB's faculty table (uses <th> for names, has Accepting Applicants badges)."""
    data = pw.evaluate(dept["listing_url"], """
        () => {
            const results = [];
            const seen = new Set();
            const rows = document.querySelectorAll('table tbody tr');
            rows.forEach(row => {
                const nameTh = row.querySelector('th');
                if (!nameTh) return;
                const link = nameTh.querySelector('a.eeb-directory-item__title');
                if (!link) return;
                const name = link.textContent.trim();
                if (!name || name.length < 3 || seen.has(name)) return;
                seen.add(name);

                const positionTd = row.querySelector('td[data-column="designation"]');
                const title = positionTd ? positionTd.textContent.trim() : '';

                const url = link.href;

                const acceptingBadge = nameTh.querySelector('.flag--success');
                const accepting = !!acceptingBadge;

                results.push({ name, title, url, accepting });
            });
            return results;
        }
    """)
    if not data:
        return []

    results = []
    for entry in data:
        if not is_research_stream(entry["title"]):
            continue
        results.append({
            "name": entry["name"],
            "title": entry["title"],
            "email": "",
            "department": dept["name"],
            "lab_url": "",
            "lab_status": "accepting" if entry.get("accepting") else "unknown",
            "source": "department",
            "keywords": "",
            "research_summary": "",
            "profile_url": entry.get("url", ""),
        })
    return results


def _scrape_dls_table(pw, dept):
    """Scrape DLS faculty database table."""
    data = pw.evaluate(dept["listing_url"], """
        () => {
            const results = [];
            const seen = new Set();
            const rows = document.querySelectorAll('table tbody tr');
            rows.forEach(row => {
                const nameTd = row.querySelector('td.db-entry-name');
                if (!nameTd) return;
                const link = nameTd.querySelector('a');
                if (!link) return;
                const name = link.textContent.trim();
                if (!name || name.length < 2 || seen.has(name)) return;
                seen.add(name);

                const deptTd = row.querySelector('td.db-entry-department');
                const deptText = deptTd ? deptTd.textContent.trim() : '';

                const positionTd = row.querySelector('td.db-entry-position');
                const title = positionTd ? positionTd.textContent.trim() : '';

                const url = link.href;

                const accepting = row.cells.length > 4 ? row.cells[4].textContent.trim() : '';

                results.push({ name, title, dept: deptText, url, accepting });
            });
            return results;
        }
    """)
    if not data:
        return []

    results = []
    for entry in data:
        results.append({
            "name": entry["name"],
            "title": entry["title"],
            "email": "",
            "department": dept["name"],
            "lab_url": "",
            "lab_status": {"yes": "accepting", "no": "full"}.get(entry.get("accepting", "").lower(), "unknown"),
            "source": "department",
            "keywords": "",
            "research_summary": "",
            "profile_url": entry.get("url", ""),
        })
    return results


def scrape_stgeorge() -> List[Dict]:
    """Scrape UofT St. George faculty across multiple departments.

    Returns:
        Combined list of investigator dicts from all departments.
    """
    all_results = []

    with PlaywrightScraper(delay=0.2) as pw:
        for dept in STG_DEPARTMENTS:
            try:
                if dept["type"] == "table" and dept["name"] == "Computer Science":
                    results = _scrape_cs_table(pw, dept)
                elif dept["type"] == "cards":
                    results = _scrape_cards(pw, dept)
                elif dept["type"] == "mailto_list":
                    results = _scrape_mailto_list(pw, dept)
                elif dept["type"] == "eeb_table":
                    results = _scrape_eeb_table(pw, dept)
                elif dept["type"] == "table" and dept["name"] == "Dalla Lana School of Public Health":
                    results = _scrape_dls_table(pw, dept)
                elif dept["type"] == "table":
                    results = _scrape_table_generic(pw, dept)
                else:
                    results = []
                logger.info(f"St. George {dept['name']}: {len(results)} PIs")
            except Exception as e:
                logger.error(f"St. George {dept['name']}: ERROR - {e}")
                results = []
            all_results.extend(results)

    return all_results
