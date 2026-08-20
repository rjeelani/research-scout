import re
import json
import logging
from bs4 import BeautifulSoup
from scraper.base import clean_text, make_absolute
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
        SELECT id, name, profile_url, department, email, keywords, lab_url, research_summary
        FROM investigators
        WHERE profile_url IS NOT NULL AND profile_url != ''
        AND (keywords IS NULL OR keywords = '' OR email IS NULL OR email = ''
             OR lab_url IS NULL OR lab_url = '' OR lab_members IS NULL
             OR research_topics IS NULL)
        ORDER BY score DESC
        LIMIT ?
    """, (batch_size,))
    need_enrichment = cursor.fetchall()
    conn.close()

    enriched = 0
    if not need_enrichment:
        return 0

    with PlaywrightScraper(delay=0.1) as pw:
        for inv in need_enrichment:
            try:
                page = pw._browser.new_page()
                page.goto(inv["profile_url"], wait_until="domcontentloaded", timeout=15000)
                html = page.content()
                text = page.inner_text("body")
                soup = BeautifulSoup(html, "html.parser")
                email = _extract_email(page, soup, text, inv)
                page.close()
            except Exception as e:
                logger.debug(f"Failed to load profile for {inv['name']}: {e}")
                try:
                    page.close()
                except Exception:
                    pass
                pw._rate_limit()
                continue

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

            lab_url = _extract_lab_url(soup, inv["profile_url"])
            lab_members = _extract_lab_members(soup, text)
            lab_projects = _extract_lab_projects(soup, text)
            positions = _extract_positions(soup, text)

            updates = {
                "keywords": keywords,
                "research_summary": research_summary,
                "research_topics": json.dumps(research_topics) if research_topics else None,
                "lab_url": lab_url or "",
                "lab_members": json.dumps(lab_members) if lab_members else None,
                "lab_projects": json.dumps(lab_projects) if lab_projects else None,
                "specific_positions": json.dumps(positions) if positions else None,
            }
            if email and (not inv.get("email") or inv["email"] == ""):
                updates["email"] = email

            update_investigator(inv["id"], **updates)
            enriched += 1
            pw._rate_limit()

    return enriched


def _extract_keywords(text):
    if not text:
        return ""
    text_lower = text.lower()
    found = []
    for kw in RESEARCH_KEYWORDS:
        if kw.lower() in text_lower and kw not in found:
            found.append(kw)
    return ", ".join(found[:15]) if found else text[:300]


def _extract_research_topics(text):
    if not text:
        return []
    topics = []
    sentences = re.split(r'[.!?]+', text)
    for sentence in sentences[:20]:
        sentence = sentence.strip()
        if len(sentence) > 20 and len(sentence) < 200:
            if any(kw.lower() in sentence.lower() for kw in RESEARCH_KEYWORDS[:20]):
                topics.append(sentence)
    return topics[:5]


def _extract_lab_url(soup, base_url):
    for a in soup.select("a[href]"):
        href = a.get("href", "")
        t = a.get_text(strip=True).lower()
        if any(w in t for w in ["lab website", "research lab", "group website", "lab", "research group"]):
            return make_absolute(base_url, href)
        if "lab" in href.lower() and ("http" in href or href.startswith("/")):
            if any(t in href.lower() for t in ["/lab/", "lab.html", "lab.php"]):
                return make_absolute(base_url, href)
    return ""


def _extract_email(page, soup, text, inv):
    """Extract PI email from profile page. Prioritizes:
    1. mailto: links (highest confidence)
    2. Name-pattern matching emails (e.g., first.last@)
    3. First non-junk email on page (fallback)
    """
    pi_name = (inv.get("name") or "").lower()
    name_parts = pi_name.split()
    first = name_parts[0].lower() if name_parts else ""
    last = name_parts[-1].lower() if len(name_parts) > 1 else ""

    junk = ("noreply", "no-reply", "donotreply", "webmaster", "postmaster")

    # Strategy 1: mailto: links (highest priority)
    try:
        mailto_els = page.query_selector_all('a[href*="mailto"]')
        if mailto_els:
            for el in mailto_els:
                href = el.get_attribute("href") or ""
                e = href.replace("mailto:", "").split("?")[0].strip().lower()
                if e and "@" in e and "." in e.split("@")[1]:
                    if not e.startswith(junk):
                        return e
    except Exception:
        pass

    # Strategy 2: name-pattern matching in page text
    all_emails = re.findall(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}", text)
    candidate_emails = []
    for e in all_emails:
        e = e.strip().lower()
        if "@" not in e or "." not in e.split("@")[1]:
            continue
        if e.startswith(junk):
            continue
        prefix = e.split("@")[0]
        score = 0
        if first and last:
            if f"{first}.{last}" in prefix:
                score = 100
            elif f"{first[0]}{last}" in prefix or f"{first}{last[0]}" in prefix:
                score = 80
            elif first in prefix and last in prefix:
                score = 60
            elif last in prefix:
                score = 40
        if score > 0:
            candidate_emails.append((score, e))

    if candidate_emails:
        candidate_emails.sort(key=lambda x: x[0], reverse=True)
        return candidate_emails[0][1]

    # Strategy 3: first non-junk email (fallback)
    for e in all_emails:
        e = e.strip().lower()
        if "@" in e and "." in e.split("@")[1]:
            if not e.startswith(junk):
                return e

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
