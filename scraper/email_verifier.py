import re
import logging
from bs4 import BeautifulSoup
from scraper.base import clean_text
from scraper.playwright_base import PlaywrightScraper
from database import get_connection, update_investigator

logger = logging.getLogger(__name__)


def _extract_emails_from_page(page, html_content):
    emails = set()

    mailto_els = page.query_selector_all('a[href*="mailto"]')
    for el in mailto_els:
        href = el.get_attribute("href") or ""
        e = href.replace("mailto:", "").split("?")[0].strip().lower()
        if e and "@" in e and "." in e.split("@")[1]:
            emails.add(e)

    text = page.inner_text("body") if page else ""
    text_emails = re.findall(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}", text)
    for e in text_emails:
        e = e.strip().lower()
        if "@" in e and "." in e.split("@")[1]:
            emails.add(e)

    if html_content:
        soup = BeautifulSoup(html_content, "html.parser")
        for a in soup.select("a[href*='mailto']"):
            href = a.get("href", "")
            e = href.replace("mailto:", "").split("?")[0].strip().lower()
            if e and "@" in e and "." in e.split("@")[1]:
                emails.add(e)
        page_text = soup.get_text()
        text_emails2 = re.findall(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}", page_text)
        for e in text_emails2:
            e = e.strip().lower()
            if "@" in e and "." in e.split("@")[1]:
                emails.add(e)

    junk_prefixes = ("noreply", "no-reply", "donotreply", "webmaster", "postmaster", "abuse@")
    emails = {e for e in emails if not e.startswith(junk_prefixes)}
    return list(emails)


def _extract_research_data(html_content, page_text=""):
    keywords = ""
    research_summary = ""

    if html_content:
        soup = BeautifulSoup(html_content, "lxml")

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

        research_summary = body_text[:1000]
        keywords = body_text[:500]

    return keywords, research_summary


def _match_email_to_name(name, email):
    prefix = email.split("@")[0].lower().strip()
    parts = name.strip().split()
    if len(parts) < 2:
        return "unknown"
    first = parts[0].lower()
    last = parts[-1].lower()

    if first + last == prefix or first + "." + last == prefix:
        return "exact"
    if first[:1] + last == prefix:
        return "initials"
    if first[:2] + last == prefix:
        return "initials"
    if last in prefix and (first[:3] in prefix or len(first) <= 3):
        return "partial"
    if first in prefix and len(first) > 2:
        return "partial"
    if last in prefix:
        return "partial"
    return "unverified"


def verify_emails(batch_size=200):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT id, name, profile_url, department, email, keywords, research_summary
        FROM investigators
        WHERE profile_url IS NOT NULL AND profile_url != ''
        AND profile_url NOT LIKE '%uhnresearch.ca%'
        ORDER BY
            CASE WHEN email IS NOT NULL AND length(email) > 3 THEN 0 ELSE 1 END,
            id DESC
        LIMIT ?
    """, (batch_size,))
    investigators = cursor.fetchall()
    conn.close()

    if not investigators:
        return {"checked": 0, "verified": 0, "new_emails": 0, "mismatches": 0, "errors": 0}

    stats = {"checked": 0, "verified": 0, "new_emails": 0, "mismatches": 0, "errors": 0, "enriched": 0}

    with PlaywrightScraper(delay=0.2) as pw:
        for inv in investigators:
            inv_id = inv["id"]
            inv_name = inv["name"]
            existing_email = inv["email"] or ""
            profile_url = inv["profile_url"]

            page = pw._browser.new_page()
            html_content = None
            page_text = ""
            try:
                page.goto(profile_url, wait_until="domcontentloaded", timeout=15000)
                html_content = page.content()
                page_text = page.inner_text("body")
            except Exception as e:
                logger.debug(f"Failed to visit {profile_url}: {e}")
                stats["errors"] += 1
                page.close()
                pw._rate_limit()
                continue

            found_emails = _extract_emails_from_page(page, html_content)
            keywords, research_summary = _extract_research_data(html_content, page_text)

            best_email = ""
            if found_emails:
                if existing_email and existing_email in found_emails:
                    best_email = existing_email
                else:
                    for e in found_emails:
                        if "utoronto" in e or "cs.toronto" in e or "sickkids" in e:
                            best_email = e
                            break
                    if not best_email:
                        best_email = found_emails[0]

            updates = {}

            if best_email:
                if existing_email and existing_email != best_email:
                    stats["mismatches"] += 1
                    logger.warning(
                        f"Email mismatch for {inv_name}: "
                        f"had '{existing_email}', profile has '{best_email}'"
                    )
                    updates["email"] = best_email
                    match_type = _match_email_to_name(inv_name, best_email)
                    updates["email_verified"] = match_type
                elif existing_email == best_email:
                    stats["verified"] += 1
                    match_type = _match_email_to_name(inv_name, best_email)
                    updates["email_verified"] = match_type
                else:
                    stats["new_emails"] += 1
                    updates["email"] = best_email
                    match_type = _match_email_to_name(inv_name, best_email)
                    updates["email_verified"] = match_type
                    logger.info(f"Found new email for {inv_name}: {best_email}")
            elif existing_email:
                match_type = _match_email_to_name(inv_name, existing_email)
                updates["email_verified"] = match_type

            if keywords and not inv["keywords"]:
                updates["keywords"] = keywords
                stats["enriched"] += 1
            if research_summary and not inv["research_summary"]:
                updates["research_summary"] = research_summary

            if updates:
                update_investigator(inv_id, **updates)

            stats["checked"] += 1
            page.close()
            pw._rate_limit()

    return stats


def get_verification_summary():
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("""
        SELECT email_verified, COUNT(*) as count
        FROM investigators
        WHERE email IS NOT NULL AND length(email) > 3
        GROUP BY email_verified
    """)
    by_status = {r["email_verified"] or "unverified": r["count"] for r in cursor.fetchall()}

    cursor.execute("SELECT COUNT(*) FROM investigators WHERE email IS NOT NULL AND length(email) > 3")
    total_with_email = cursor.fetchone()[0]

    cursor.execute("SELECT COUNT(*) FROM investigators WHERE email IS NULL OR length(email) < 4")
    total_no_email = cursor.fetchone()[0]

    cursor.execute("SELECT COUNT(*) FROM investigators WHERE profile_url IS NOT NULL AND profile_url != ''")
    total_with_profile = cursor.fetchone()[0]

    conn.close()

    return {
        "total_with_email": total_with_email,
        "total_no_email": total_no_email,
        "total_with_profile": total_with_profile,
        "by_status": by_status,
    }
