"""Check stored email addresses against profile pages."""
import logging

from bs4 import BeautifulSoup

from database import get_connection, update_investigator
from scraper.base import emails_in_page, match_email_to_name, pick_email, safe_request

logger = logging.getLogger(__name__)


def verify_emails(batch_size=200):
    """Compare stored addresses with each PI's profile page.

    A stored address is only replaced by one that fits the person's name better.
    """
    conn = get_connection()
    investigators = conn.execute("""
        SELECT id, name, profile_url, email FROM investigators
        WHERE profile_url LIKE 'http%' AND email_verified IS NULL
        ORDER BY score DESC LIMIT ?
    """, (batch_size,)).fetchall()
    conn.close()

    stats = {"checked": 0, "verified": 0, "new_emails": 0, "mismatches": 0, "errors": 0}
    for inv in investigators:
        html = safe_request(inv["profile_url"], retries=0)
        stored = (inv["email"] or "").lower()
        if not html:
            stats["errors"] += 1
            if stored:
                update_investigator(inv["id"], email_verified=match_email_to_name(inv["name"], stored))
            continue
        stats["checked"] += 1
        found = [e.strip().lower() for e in emails_in_page(BeautifulSoup(html, "lxml"))]
        best, quality = pick_email(inv["name"], found)
        stored_quality = match_email_to_name(inv["name"], stored) if stored else ""
        if stored and (stored in found or not best or quality == "unverified" or stored_quality in ("exact", "initials")):
            confirmed = "partial" if stored in found and stored_quality == "unverified" else stored_quality
            update_investigator(inv["id"], email_verified=confirmed)
            stats["verified"] += stored in found
        elif best:
            stats["mismatches" if stored else "new_emails"] += 1
            update_investigator(inv["id"], email=best, email_verified=quality, email_source="profile_page")
    return stats


