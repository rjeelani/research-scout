import re
import time
import logging
import requests
from bs4 import BeautifulSoup
from database import get_connection, insert_hospital_program

logger = logging.getLogger(__name__)

PROGRAMS = [
    {
        "name": "UHN Summer Research Studentship Program",
        "hospital": "University Health Network (UHN)",
        "url": "https://www.uhnresearch.ca/education/summer-students",
        "focus": "Clinical and basic science research across UHN hospitals",
    },
    {
        "name": "SickKids Summer Student Program",
        "hospital": "Hospital for Sick Children (SickKids)",
        "url": "https://www.sickkids.ca/en/learning/our-programs-and-courses/summer-student-program/",
        "focus": "Pediatric research, genetics, developmental biology",
    },
    {
        "name": "Princess Margaret Cancer Centre Research",
        "hospital": "Princess Margaret Cancer Centre",
        "url": "https://www.uhn.ca/PrincessMargaret/Research",
        "focus": "Cancer research, oncology, immunotherapy",
    },
    {
        "name": "CAMH Research Student Program",
        "hospital": "Centre for Addiction and Mental Health (CAMH)",
        "url": "https://www.camh.ca/en/science-and-research",
        "focus": "Mental health research, neuroscience, addiction",
    },
    {
        "name": "Sunnybrook Research Institute Programs",
        "hospital": "Sunnybrook Health Sciences Centre",
        "url": "https://sunnybrook.ca/research/content/?page=sri-education-programs",
        "focus": "Trauma, cardiac, cancer, brain science research",
    },
    {
        "name": "Toronto General Hospital Research",
        "hospital": "Toronto General Hospital",
        "url": "https://www.uhn.ca/Corporates/AboutUHN/Research",
        "focus": "Organ transplantation, cardiology, infectious disease",
    },
]


class HospitalProgramsScraper:
    def __init__(self):
        self.programs = PROGRAMS

    def scrape_all(self):
        """Scrape all hospital program pages and store coordinator info."""
        results = {"scraped": 0, "found": 0, "emails": 0}

        for program in self.programs:
            try:
                data = self.scrape_program(program)
                if data:
                    insert_hospital_program(data)
                    results["found"] += 1
                    if data.get("coordinator_email"):
                        results["emails"] += 1
                results["scraped"] += 1
                time.sleep(2)
            except Exception as e:
                logger.warning(f"Failed to scrape {program['name']}: {e}")

        return results

    def scrape_program(self, program):
        """Scrape a single program page for coordinator info."""
        url = program["url"]
        try:
            resp = requests.get(url, timeout=15, headers={"User-Agent": "Mozilla/5.0"})
            if resp.status_code != 200:
                logger.debug(f"HTTP {resp.status_code} for {url}")
                return None

            soup = BeautifulSoup(resp.text, "html.parser")
            text = soup.get_text()

            coordinator_name = self._extract_coordinator_name(soup, text)
            coordinator_email = self._extract_coordinator_email(soup, text, url)
            application_url = self._extract_application_url(soup, url)

            return {
                "hospital_name": program["hospital"],
                "program_name": program["name"],
                "coordinator_name": coordinator_name,
                "coordinator_email": coordinator_email,
                "program_url": application_url or url,
                "notes": f"Focus: {program['focus']}",
            }

        except Exception as e:
            logger.debug(f"Scraping failed for {url}: {e}")
            return None

    def _extract_coordinator_name(self, soup, text):
        """Try to find a coordinator/contact name."""
        patterns = [
            r'(?:coordinator|contact|program director|director)[:\s]+([A-Z][a-z]+ [A-Z][a-z]+)',
            r'(?:Dr\.|Prof\.)\s+([A-Z][a-z]+ [A-Z][a-z]+)',
        ]
        for pattern in patterns:
            match = re.search(pattern, text, re.I)
            if match:
                return match.group(1).strip()

        for el in soup.select("strong, b, h2, h3, h4"):
            text_el = el.get_text(strip=True)
            if any(kw in text_el.lower() for kw in ["coordinator", "contact", "director"]):
                next_el = el.find_next(["p", "span", "div"])
                if next_el:
                    name_match = re.search(r'([A-Z][a-z]+ [A-Z][a-z]+)', next_el.get_text())
                    if name_match:
                        return name_match.group(1)

        return None

    def _extract_coordinator_email(self, soup, text, base_url):
        """Try to find a coordinator email."""
        for a in soup.select("a[href*='mailto']"):
            href = a.get("href", "")
            email = href.replace("mailto:", "").split("?")[0].strip().lower()
            if email and "@" in email and not email.startswith(("noreply", "webmaster", "admin")):
                return email

        emails = re.findall(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}", text)
        for email in emails:
            email = email.strip().lower()
            if not email.startswith(("noreply", "webmaster", "admin", "info@")):
                return email

        return None

    def _extract_application_url(self, soup, base_url):
        """Try to find an application URL."""
        for a in soup.select("a[href]"):
            text = a.get_text(strip=True).lower()
            href = a.get("href", "")
            if any(kw in text for kw in ["apply", "application", "register", "sign up"]):
                if href.startswith("http"):
                    return href
                elif href.startswith("/"):
                    from urllib.parse import urljoin
                    return urljoin(base_url, href)
        return None
