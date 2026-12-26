import re
import json
from urllib.parse import urlparse
import logging
from datetime import date
from bs4 import BeautifulSoup
from scraper.base import clean_text, emails_in_page, has_term, make_absolute, name_parts, pick_email
from scraper.playwright_base import PlaywrightScraper
from database import get_connection, update_investigator

logger = logging.getLogger(__name__)

RESEARCH_KEYWORDS = [
    "genomics", "transcriptomics", "proteomics", "metabolomics", "epigenetics",
    "bioinformatics", "computational biology", "machine learning", "deep learning",
    "statistical genetics", "population genetics", "single-cell", "spatial",
    "CRISPR", "gene therapy", "immunology", "cancer", "neuroscience",
    "systems biology", "network biology", "multi-omics", "data science",
    "R", "Python", "MATLAB", "Julia", "SQL", "Linux", "Git",
    "RNA-seq", "ChIP-seq", "ATAC-seq", "scRNA-seq", "spatial transcriptomics",
    "GWAS", "eQTL", "Mendelian randomization", "causal inference",
    "Bayesian", "regression", "classification", "clustering", "dimensionality reduction",
    "PCR", "qPCR", "Western blot", "flow cytometry", "microscopy",
    "cell culture", "animal models", "clinical trials", "epidemiology",
    "biostatistics", "survival analysis", "longitudinal analysis",
]

POSITION_KEYWORDS = [
    "accepting", "looking for", "hiring", "seeking", "openings", "positions available",
    "undergraduate", "research assistant", "volunteer", "summer student",
    "we are a", "our lab studies", "our research focuses",
]

MEMBER_PATTERNS = [
    re.compile(r'(?:lab members|team|people|group members|students)', re.I),
]


def enrich_profiles(batch_size: int = 200) -> int:
    """Enrich investigator profiles with research keywords, lab info, and emails.

    Fetches each investigator's profile page, extracts research content,
    keywords, lab members, projects, and email addresses.

    Args:
        batch_size: Maximum number of profiles to process.

    Returns:
        Number of profiles successfully enriched.
    """
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT id, name, title, profile_url, department, email, keywords, lab_url, research_summary
        FROM investigators
        WHERE profile_url IS NOT NULL AND profile_url != ''
        AND (profile_checked IS NULL OR profile_checked < date('now', '-30 days'))
        ORDER BY score DESC
        LIMIT ?
    """, (batch_size,))
    need_enrichment = [dict(r) for r in cursor.fetchall()]
    conn.close()

    enriched = 0
    if not need_enrichment:
        return 0

    trouble = {}  # website -> page loads that failed in a row
    with PlaywrightScraper(delay=0.1) as pw:
        for inv in need_enrichment:
            host = urlparse(inv["profile_url"]).netloc
            if trouble.get(host, 0) >= 3:
                continue  # the site is struggling: leave its people for the next run
            try:
                page = pw._browser.new_page()
                page.route("**/*", lambda route: route.abort() if route.request.resource_type in (
                    "image", "font", "media") else route.continue_())
                page.goto(inv["profile_url"], wait_until="domcontentloaded", timeout=15000)
                html = page.content()
                text = page.inner_text("body")
                soup = BeautifulSoup(html, "html.parser")
                email, email_quality = pick_email(inv["name"], emails_in_page(soup, text))
                page.close()
                trouble[host] = 0
            except Exception as e:
                logger.warning("Failed to load profile for %s: %s", inv["name"], str(e).splitlines()[0])
                trouble[host] = trouble.get(host, 0) + 1
                if trouble[host] == 3:
                    logger.warning("%s is not responding; skipping it until the next run", host)
                if "Timeout" not in str(e):
                    update_investigator(inv["id"], profile_checked=date.today().isoformat())
                try:
                    page.close()
                except Exception:
                    pass
                pw._rate_limit()
                continue

            own_lab = _extract_lab_url(soup, inv["profile_url"], name_parts(inv["name"])[1])
            # Menus and footers list every topic the site covers, not this person's.
            for tag in soup.select("nav, header, footer, aside, script, style, noscript, form, [role=navigation], "
                                   "[class*=menu], [class*=breadcrumb]"):
                if not tag.decomposed and tag.name not in ("html", "body", "main"):
                    tag.decompose()
            text = soup.get_text("\n")

            # Stage 1: Try specific research-content selectors
            specific_selectors = [
                ".field--name-field-research-interests",
                ".field--name-field-research-summary",
                ".field--name-body",
                "[class*='research']",
                "[class*='biography']",
                "[class*='bio']",
            ]
            body_text = ""
            for sel in specific_selectors:
                el = soup.select_one(sel)
                if el:
                    body_text = clean_text(el.get_text())
                    if len(body_text) >= 100:
                        break

            # Stage 2: Fall back to broad selectors if Stage 1 < 100 chars
            if len(body_text) < 100:
                broad_selectors = ["main", "article", ".content"]
                for sel in broad_selectors:
                    el = soup.select_one(sel)
                    if el:
                        body_text = clean_text(el.get_text())
                        if len(body_text) >= 100:
                            break

            # Final fallback: use entire page
            if len(body_text) < 100:
                body_text = clean_text(soup.get_text())

            research_summary = body_text[:2000] if body_text else ""
            keywords = _extract_keywords(body_text)
            research_topics = _extract_research_topics(body_text)

            lab_url = own_lab or _extract_lab_url(soup, inv["profile_url"])
            lab_members = _extract_lab_members(soup, text)
            lab_projects = _extract_lab_projects(soup, text)
            positions = _extract_positions(soup, text)

            updates = {
                "title": None if inv["title"] else _extract_title(text),
                "keywords": keywords,
                "research_summary": research_summary,
                "research_topics": json.dumps(research_topics) if research_topics else None,
                "lab_url": lab_url or "",
                "lab_members": json.dumps(lab_members) if lab_members else None,
                "lab_projects": json.dumps(lab_projects) if lab_projects else None,
                "specific_positions": json.dumps(positions) if positions else None,
            }
            updates = {k: v for k, v in updates.items() if v}  # never blank out what we know
            updates["profile_checked"] = date.today().isoformat()
            if email and not inv["email"]:
                updates.update(email=email, email_verified=email_quality, email_source="profile_page")

            update_investigator(inv["id"], **updates)
            enriched += 1
            pw._rate_limit()

    return enriched


def _extract_keywords(text):
    """Known research terms on the page. Empty when none are found, never raw page text."""
    text = re.sub(r"\bCell (?:&|and) Systems Biology\b", " ", text, flags=re.I)  # a department, not a topic
    return ", ".join([kw for kw in RESEARCH_KEYWORDS if len(kw) > 1 and has_term(kw, text)][:15])


def _extract_title(text):
    """The person's position, from the top of their page."""
    for line in (" ".join(l.split()) for l in text[:3000].splitlines()):
        if len(line) < 120 and re.search(r"\b(?:professor|scientist|investigator|emerit(?:us|a))\b", line, re.I):
            return re.sub(r"^(?:job )?title:\s*", "", line, flags=re.I)
    return None


def _extract_research_topics(text):
    if not text:
        return []
    topics = []
    sentences = re.split(r'[.!?]+', text)
    for sentence in sentences[:20]:
        sentence = sentence.strip()
        if len(sentence) > 20 and len(sentence) < 200:
            if any(has_term(kw, sentence) for kw in RESEARCH_KEYWORDS[:20]):
                topics.append(sentence)
    return topics[:5]


def _extract_lab_url(soup, base_url, last_name=""):
    """A link to the PI's own lab site, not 'available', 'syllabus' or 'collaborators'."""
    for a in soup.select("a[href]"):
        href, label = a["href"], a.get_text(" ", strip=True)
        if href.startswith(("mailto:", "tel:", "#", "javascript:")):
            continue
        if last_name:  # first pass: only a site with the PI's own name in its address
            host = re.match(r"https?://([^/]+)", href)
            if len(last_name) > 3 and host and (last_name in host[1].lower() or ("lab" in host[1] and last_name in href.lower())):
                return href
            continue
        if len(label) < 60 and re.search(r"\b(?:lab|laboratory|research group|group website)\b", label, re.I) \
                and not re.search(r"\b(?:labs|laboratories|safety|facilit|directory|testing|websites?$)", label, re.I):
            return make_absolute(base_url, href)
        if re.search(r"https?://[^/]*lab[./]", href, re.I) or re.search(r"/lab/", href, re.I):
            return make_absolute(base_url, href)
    return ""


def _extract_lab_members(soup, text):
    members = []
    sections = soup.find_all(["section", "div", "ul", "table"])
    for section in sections:
        header = section.find(["h2", "h3", "h4"])
        if header and any(kw in header.get_text().lower() for kw in ["team", "members", "people", "lab members", "group"]):
            for link in section.find_all("a"):
                name = link.get_text(strip=True)
                if name and len(name) > 2 and len(name) < 50:
                    href = link.get("href", "")
                    members.append({"name": name, "url": href, "role": "member"})
            break

    if not members:
        for header in soup.find_all(["h2", "h3", "h4"]):
            if any(kw in header.get_text().lower() for kw in ["team", "members", "people"]):
                next_el = header.find_next(["ul", "ol", "div"])
                if next_el:
                    for link in next_el.find_all("a"):
                        name = link.get_text(strip=True)
                        if name and len(name) > 2 and len(name) < 50:
                            members.append({"name": name, "role": "member"})
                break

    return members[:20]


def _extract_lab_projects(soup, text):
    projects = []
    sections = soup.find_all(["section", "div"])
    for section in sections:
        header = section.find(["h2", "h3", "h4"])
        if header and any(kw in header.get_text().lower() for kw in ["projects", "research", "current work", "focus"]):
            for item in section.find_all(["li", "p", "div"]):
                title_el = item.find(["strong", "b", "h3", "h4"])
                if title_el:
                    title = title_el.get_text(strip=True)
                    desc = item.get_text(strip=True)
                    if title and len(title) > 5 and len(title) < 100:
                        projects.append({"name": title, "description": desc[:200]})
            break

    return projects[:10]


def _extract_positions(soup, text):
    positions = []
    text_lower = text.lower()

    for keyword in POSITION_KEYWORDS:
        if keyword in text_lower:
            idx = text_lower.index(keyword)
            context = text[max(0, idx - 100):idx + 200]
            sentences = re.split(r'[.!?\n]', context)
            for sentence in sentences:
                sentence = sentence.strip()
                if len(sentence) > 20 and len(sentence) < 300:
                    if any(kw in sentence.lower() for kw in ["position", "opportunity", "student", "assistant", "volunteer"]):
                        positions.append({"title": sentence[:100], "context": sentence})
                        break
            break

    return positions[:5]
