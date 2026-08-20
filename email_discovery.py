import re
import time
import logging
import socket
from typing import Optional, Dict, List
import requests
from database import get_connection, update_investigator
from decision_log import log_skipped, log_sent

logger = logging.getLogger(__name__)

INSTITUTION_PATTERNS = {
    "University of Toronto": [
        "{first}.{last}@utoronto.ca",
        "{fi}{last}@utoronto.ca",
        "{fi}.{last}@utoronto.ca",
    ],
    "UHN": [
        "{first}.{last}@uhn.ca",
        "{fi}{last}@uhn.ca",
    ],
    "SickKids": [
        "{first}.{last}@sickkids.ca",
        "{fi}.{last}@sickkids.ca",
    ],
    "UTM": ["{first}.{last}@utoronto.ca"],
    "UTSC": ["{first}.{last}@utoronto.ca"],
    "Hospitals": [
        "{first}.{last}@uhn.ca",
        "{first}.{last}@sickkids.ca",
    ],
}

KNOWN_DOMAINS = {
    "utoronto.ca", "uhn.ca", "sickkids.ca", "uhnresearch.ca",
    "camh.ca", "sunnybrook.ca", "pmh.ca",
}

JUNK_PREFIXES = (
    "noreply", "no-reply", "donotreply", "webmaster", "postmaster",
    "abuse@", "admin@", "info@", "support@", "help@",
)

FREE_EMAIL_PROVIDERS = {
    "gmail.com", "hotmail.com", "yahoo.com", "outlook.com", "icloud.com",
    "live.com", "msn.com", "aol.com", "protonmail.com", "proton.me",
    "mail.com", "zoho.com", "yandex.com",
}

CANADIAN_ISP_DOMAINS = {
    "telus.net", "rogers.com", "bell.net", "shaw.ca", "cogeco.ca",
    "videotron.ca", "mts.net", "sasktel.net", "fido.ca", "koodo.ca",
}

GOVERNMENT_DOMAINS = (
    ".gc.ca", ".gov", ".gov.ca",
)

HEALTHCARE_DOMAINS = (
    ".vha.ca", ".uhn.ca",
)

ACADEMIC_DOMAIN_SUFFIXES = (
    ".edu", ".ac.uk", ".ac.jp", ".ac.nz", ".edu.au",
)

UNIVERSITY_CA_PATTERNS = (
    "utoronto.ca", "utm.ca", "utsc.ca", "utoronto.ca",
    "queensu.ca", "mcmaster.ca", "uwaterloo.ca", "westernu.ca",
    "ualberta.ca", "ucalgary.ca", "ubc.ca", "umanitoba.ca",
    "usask.ca", "dal.ca", "mun.ca", "uottawa.ca", "yorku.ca",
    "ryerson.ca", "tmu.ca", "carleton.ca", "uoguelph.ca",
    "uwo.ca", "uvic.ca", "ucalgary.ca", "ualberta.ca",
    "concordia.ca", "uqam.ca", "usherbrooke.ca", "ulaval.ca",
    "umontreal.ca", "polymtl.ca", "etsmtl.ca",
)

RESEARCH_INSTITUTE_DOMAINS = (
    "rrna.ca",
)


def _is_institutional_email(email):
    if not email or "@" not in email:
        return False

    email = email.strip().lower()
    _, domain = email.split("@", 1)

    if domain in FREE_EMAIL_PROVIDERS:
        return False

    if domain in CANADIAN_ISP_DOMAINS:
        return False

    for gov in GOVERNMENT_DOMAINS:
        if domain.endswith(gov) or domain == gov.lstrip("."):
            return False

    for health in HEALTHCARE_DOMAINS:
        if domain.endswith(health) or domain == health.lstrip("."):
            return False

    if domain.endswith(ACADEMIC_DOMAIN_SUFFIXES):
        return True

    for pattern in UNIVERSITY_CA_PATTERNS:
        if domain == pattern or domain.endswith("." + pattern):
            return True

    for inst in RESEARCH_INSTITUTE_DOMAINS:
        if domain == inst or domain.endswith("." + inst):
            return True

    if domain.endswith(".ca"):
        return False

    return False


def _verify_email_domain(email):
    if not email or "@" not in email:
        return False
    domain = email.split("@", 1)[1]
    if domain in KNOWN_DOMAINS:
        return True
    try:
        import dns.resolver
        answers = dns.resolver.resolve(domain, "MX", lifetime=5)
        return len(answers) > 0
    except Exception:
        try:
            socket.getaddrinfo(domain, 25, socket.AF_INET, socket.SOCK_STREAM)
            return True
        except Exception:
            return False


class EmailDiscovery:
    """Discovers PI email addresses using multiple strategies.

    Strategies (in order of reliability):
    1. Profile page scraping (mailto links + text extraction)
    2. PubMed affiliation parsing
    3. Institutional pattern matching (last resort, unverified)
    """

    def __init__(self):
        self.strategies = [
            "profile_page_scrape",
            "pubmed_affiliation_parse",
            "institutional_pattern",  # LAST RESORT — unverified, blocks auto-send
        ]

    def discover_email(self, investigator: Dict) -> Optional[str]:
        """Discover an email address for a given investigator.

        Args:
            investigator: Dict with 'name', 'id', 'profile_url', 'institution_name'.

        Returns:
            Verified institutional email address, or None if not found.
        """
        for strategy in self.strategies:
            try:
                result = self._try_strategy(strategy, investigator)
                if result and self._validate_email(result, investigator.get("institution_name", "")):
                    if not _verify_email_domain(result):
                        logger.debug(f"Email {result} failed domain verification for {investigator['name']}")
                        continue
                    if not _is_institutional_email(result):
                        self._log_discovery(investigator["id"], strategy, result, email_source="personal_or_non_academic")
                        logger.info(f"Non-institutional email {result} for PI {investigator['name']} — stored but will not generate draft")
                        return None
                    self._log_discovery(investigator["id"], strategy, result)
                    return result
            except Exception as e:
                logger.debug(f"Strategy {strategy} failed for {investigator['name']}: {e}")
            time.sleep(0.5)
        return None

    def _try_strategy(self, strategy, investigator):
        if strategy == "profile_page_scrape":
            return self._scrape_profile_page(investigator)
        elif strategy == "institutional_pattern":
            return self._try_institutional_pattern(investigator)
        elif strategy == "pubmed_affiliation_parse":
            return self._try_pubmed_affiliation(investigator)
        return None

    def _scrape_profile_page(self, investigator):
        profile_url = investigator.get("profile_url")
        if not profile_url:
            return None

        try:
            import requests as req
            from bs4 import BeautifulSoup

            resp = req.get(profile_url, timeout=10, headers={"User-Agent": "Mozilla/5.0"})
            if resp.status_code != 200:
                return None

            soup = BeautifulSoup(resp.text, "html.parser")

            for a in soup.select("a[href*='mailto']"):
                href = a.get("href", "")
                email = href.replace("mailto:", "").split("?")[0].strip().lower()
                if email and "@" in email:
                    return email

            text = soup.get_text()
            emails = re.findall(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}", text)
            for email in emails:
                email = email.strip().lower()
                if not email.startswith(JUNK_PREFIXES):
                    return email

        except Exception as e:
            logger.debug(f"Profile scrape failed for {investigator['name']}: {e}")

        return None

    def _try_institutional_pattern(self, investigator):
        name = investigator.get("name", "")
        inst_name = investigator.get("institution_name", "")

        parts = name.strip().split()
        if len(parts) < 2:
            return None

        first = parts[0].lower()
        last = parts[-1].lower()
        fi = first[0] if first else ""

        patterns = INSTITUTION_PATTERNS.get(inst_name, INSTITUTION_PATTERNS.get("University of Toronto", []))

        for pattern in patterns:
            email = pattern.format(first=first, last=last, fi=fi)
            if self._validate_email(email, inst_name):
                return email

        return None

    def _try_pubmed_affiliation(self, investigator):
        name = investigator.get("name", "")
        if not name or len(name.split()) < 2:
            return None

        parts = name.split()
        last_name = parts[-1]
        first_name = parts[0]

        try:
            resp = requests.get(
                "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi",
                params={
                    "db": "pubmed",
                    "term": f'{last_name}[Author] {first_name}[Author]',
                    "retmax": 1,
                },
                timeout=10,
            )
            if resp.status_code != 200:
                return None

            import xml.etree.ElementTree as ET
            root = ET.fromstring(resp.content)
            pmids = [el.text for el in root.findall(".//Id") if el.text]
            if not pmids:
                return None

            time.sleep(0.5)
            fetch_resp = requests.get(
                "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi",
                params={"db": "pubmed", "id": pmids[0], "retmode": "xml"},
                timeout=10,
            )
            if fetch_resp.status_code != 200:
                return None

            affil_root = ET.fromstring(fetch_resp.content)
            for affil in affil_root.findall(".//Affiliation"):
                if affil.text:
                    emails = re.findall(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}", affil.text)
                    for email in emails:
                        email = email.strip().lower()
                        if not email.startswith(JUNK_PREFIXES) and self._validate_email(email, ""):
                            return email

        except Exception as e:
            logger.debug(f"PubMed affiliation parse failed for {name}: {e}")

        return None

    def _validate_email(self, email, institution_name):
        if not email or "@" not in email:
            return False

        email = email.strip().lower()
        prefix, domain = email.split("@", 1)

        if not prefix or not domain:
            return False

        if "." not in domain:
            return False

        if email.startswith(JUNK_PREFIXES):
            return False

        if len(prefix) > 64:
            return False

        return True

    def _log_discovery(self, investigator_id, strategy, email, email_source=None):
        source = email_source or strategy
        logger.info(f"Discovered email for PI {investigator_id}: {email} (strategy: {strategy})")
        update_investigator(investigator_id, email=email, email_verified=strategy, email_source=source)

    def run_batch(self, limit: int = 100) -> Dict:
        """Run email discovery on a batch of investigators without emails.

        Args:
            limit: Maximum number of investigators to process.

        Returns:
            Dict with 'checked', 'found', and 'strategies' counts.
        """
        conn = get_connection()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT i.id, i.name, i.profile_url, i.department, i.institution_id,
                   i.email, inst.name as institution_name
            FROM investigators i
            JOIN institutions inst ON i.institution_id = inst.id
            WHERE (i.email IS NULL OR i.email = '' OR length(i.email) < 4)
            AND i.profile_url IS NOT NULL AND i.profile_url != ''
            ORDER BY i.score DESC
            LIMIT ?
        """, (limit,))
        investigators = cursor.fetchall()
        conn.close()

        if not investigators:
            return {"checked": 0, "found": 0, "strategies": {}}

        stats: Dict = {"checked": 0, "found": 0, "strategies": {}}

        for inv in investigators:
            try:
                inv_dict = dict(inv)
                email = self.discover_email(inv_dict)
                if email:
                    stats["found"] += 1
                    strategy = inv_dict.get("email_verified", "unknown")
                    stats["strategies"][strategy] = stats["strategies"].get(strategy, 0) + 1
            except Exception as e:
                logger.debug(f"Email discovery failed for {inv['name']}: {e}")
            stats["checked"] += 1
            time.sleep(2)

        return stats
