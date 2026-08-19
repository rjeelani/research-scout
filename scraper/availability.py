import re
import json
import logging
from database import get_connection, update_investigator

logger = logging.getLogger(__name__)

ACCEPTING_PATTERNS = [
    re.compile(r'accepting\s+(?:undergraduate|graduate|new\s+)?students', re.I),
    re.compile(r'looking\s+for\s+(?:undergraduate|graduate|new\s+)?students', re.I),
    re.compile(r'hiring\s+(?:undergraduate|graduate|new\s+)?students', re.I),
    re.compile(r'seeking\s+(?:undergraduate|graduate|new\s+)?researchers', re.I),
    re.compile(r'open\s+positions?\s+available', re.I),
    re.compile(r'we\s+are\s+a\s+(?:growing|expanding)', re.I),
    re.compile(r'interested\s+students?\s+(?:should|can|are)', re.I),
    re.compile(r'join\s+(?:our|the)\s+lab', re.I),
]

FULL_PATTERNS = [
    re.compile(r'not\s+accepting', re.I),
    re.compile(r'no\s+(?:open|available)\s+positions', re.I),
    re.compile(r'lab\s+is\s+full', re.I),
    re.compile(r'not\s+taking\s+new\s+students', re.I),
    re.compile(r'no\s+ openings\s+at\s+this\s+time', re.I),
]

FUNDING_KEYWORDS = [
    "NSERC", "CIHR", "SSHRC", "NSF", "NIH", "CCSRI", "CFC", "CRC",
    "CIHR", "CFI", "ORF", "Connaught", "Victoria", "Provost",
    "grant", "funded", "funding", "award", "endowment",
]


def detect_lab_availability(investigator):
    signals = []

    lab_url = investigator.get("lab_url")
    if lab_url:
        lab_signal = _check_lab_page(lab_url)
        if lab_signal:
            signals.append(lab_signal)

    pub_signal = _check_publication_velocity(investigator)
    if pub_signal:
        signals.append(pub_signal)

    grant_signal = _check_grant_funding(investigator)
    if grant_signal:
        signals.append(grant_signal)

    member_signal = _check_lab_turnover(investigator)
    if member_signal:
        signals.append(member_signal)

    position_signal = _check_positions(investigator)
    if position_signal:
        signals.append(position_signal)

    return _aggregate_signals(signals)


def detect_all_availability(batch_size=200):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT i.id, i.name, i.lab_url, i.lab_status, i.lab_members,
               i.specific_positions, i.grant_funding, i.research_summary
        FROM investigators i
        WHERE i.lab_status = 'unknown'
        AND i.lab_url IS NOT NULL AND i.lab_url != ''
        ORDER BY i.score DESC
        LIMIT ?
    """, (batch_size,))
    investigators = cursor.fetchall()
    conn.close()

    updated = 0
    for inv in investigators:
        inv_dict = dict(inv)
        result = detect_lab_availability(inv_dict)
        if result["status"] != "unknown":
            update_investigator(inv["id"], lab_status=result["status"])
            updated += 1

    return updated


def _check_lab_page(lab_url):
    try:
        import requests
        from bs4 import BeautifulSoup

        resp = requests.get(lab_url, timeout=10, headers={"User-Agent": "Mozilla/5.0"})
        if resp.status_code != 200:
            return None

        soup = BeautifulSoup(resp.text, "html.parser")
        text = soup.get_text()

        for pattern in ACCEPTING_PATTERNS:
            if pattern.search(text):
                return ("lab_page_accepting", 0.8)

        for pattern in FULL_PATTERNS:
            if pattern.search(text):
                return ("lab_page_full", -0.5)

    except Exception as e:
        logger.debug(f"Lab page check failed for {lab_url}: {e}")

    return None


def _check_publication_velocity(investigator):
    pub_count = investigator.get("publication_count") or 0
    recent_count = investigator.get("recent_publication_count") or 0

    if recent_count >= 5:
        return ("high_activity", 0.6)
    elif recent_count >= 3:
        return ("moderate_activity", 0.3)
    elif recent_count == 0 and pub_count > 0:
        return ("low_activity", -0.3)

    return None


def _check_grant_funding(investigator):
    grant_funding = investigator.get("grant_funding")
    if grant_funding:
        if isinstance(grant_funding, str):
            try:
                grant_funding = json.loads(grant_funding)
            except Exception:
                grant_funding = [grant_funding]

        if isinstance(grant_funding, list) and len(grant_funding) > 0:
            return ("funded", 0.7)

    return None


def _check_lab_turnover(investigator):
    lab_members = investigator.get("lab_members")
    if not lab_members:
        return None

    try:
        if isinstance(lab_members, str):
            members = json.loads(lab_members)
        else:
            members = lab_members
    except Exception:
        return None

    if not isinstance(members, list):
        return None

    graduated = sum(1 for m in members if m.get("role") in ("graduated", "alumni", "former"))
    current = sum(1 for m in members if m.get("role") not in ("graduated", "alumni", "former"))

    if graduated >= 2 and current < 5:
        return ("high_turnover", 0.5)
    elif graduated >= 1:
        return ("some_turnover", 0.3)

    return None


def _check_positions(investigator):
    positions = investigator.get("specific_positions")
    if not positions:
        return None

    try:
        if isinstance(positions, str):
            positions = json.loads(positions)
        else:
            positions = positions
    except Exception:
        return None

    if isinstance(positions, list) and len(positions) > 0:
        return ("has_openings", 0.9)

    return None


def _aggregate_signals(signals):
    if not signals:
        return {"status": "unknown", "confidence": 0, "signals": []}

    total_weight = sum(abs(s[1]) for s in signals)
    if total_weight == 0:
        return {"status": "unknown", "confidence": 0, "signals": signals}

    weighted_score = sum(s[1] for s in signals) / total_weight

    if weighted_score > 0.3:
        status = "accepting"
    elif weighted_score < -0.2:
        status = "full"
    else:
        status = "unknown"

    confidence = min(1.0, total_weight / 3)

    return {
        "status": status,
        "confidence": round(confidence, 2),
        "signals": signals,
        "weighted_score": round(weighted_score, 2),
    }
