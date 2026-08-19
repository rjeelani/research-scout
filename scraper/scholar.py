import re
import time
import logging
import requests
from database import get_connection, update_investigator

logger = logging.getLogger(__name__)

SCHOLAR_API_URL = "https://api.semanticscholar.org/graph/v1/author/search"
SCHOLAR_PAPER_URL = "https://api.semanticscholar.org/graph/v1/author/{author_id}"

REQUEST_DELAY = 0.5


def enrich_with_scholar(batch_size=50):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT i.id, i.name, i.department, i.google_scholar_url
        FROM investigators i
        WHERE i.h_index IS NULL
        ORDER BY i.score DESC
        LIMIT ?
    """, (batch_size,))
    investigators = cursor.fetchall()
    conn.close()

    enriched = 0
    for inv in investigators:
        name = inv["name"]
        inv_id = inv["id"]
        department = inv["department"] or ""

        if not name or len(name.split()) < 2:
            continue

        result = _search_scholar(name, department)
        if result:
            update_investigator(
                inv_id,
                h_index=result.get("h_index"),
                citation_count=result.get("citation_count"),
                google_scholar_url=result.get("profile_url"),
            )
            enriched += 1

    return enriched


def _search_scholar(name, department=""):
    try:
        time.sleep(REQUEST_DELAY)
        resp = requests.get(
            SCHOLAR_API_URL,
            params={"query": name, "limit": 5},
            timeout=10,
        )
        if resp.status_code != 200:
            return None

        data = resp.json()
        authors = data.get("data", [])

        if not authors:
            return None

        best_match = None
        best_score = 0

        for author in authors:
            author_name = author.get("name", "").lower()
            score = _name_similarity(name.lower(), author_name)

            if department:
                aff = (author.get("affiliations") or [{}])[0] if author.get("affiliations") else {}
                aff_name = aff.get("name", "").lower()
                if any(term in aff_name for term in department.lower().split()):
                    score += 0.3

            if score > best_score:
                best_score = score
                best_match = author

        if not best_match or best_score < 0.4:
            return None

        author_id = best_match.get("authorId")
        if not author_id:
            return None

        time.sleep(REQUEST_DELAY)
        detail_resp = requests.get(
            SCHOLAR_PAPER_URL.format(author_id=author_id),
            params={"fields": "hIndex,citationCount,paperCount,url"},
            timeout=10,
        )
        if detail_resp.status_code != 200:
            return None

        detail = detail_resp.json()
        return {
            "h_index": detail.get("hIndex"),
            "citation_count": detail.get("citationCount"),
            "paper_count": detail.get("paperCount"),
            "profile_url": detail.get("url"),
        }
    except Exception as e:
        logger.debug(f"Scholar lookup failed for {name}: {e}")
        return None


def _name_similarity(name1, name2):
    parts1 = set(name1.split())
    parts2 = set(name2.split())
    if not parts1 or not parts2:
        return 0
    overlap = parts1 & parts2
    return len(overlap) / max(len(parts1), len(parts2))
