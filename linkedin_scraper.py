import re
import time
import json
import logging
from database import get_connection

logger = logging.getLogger(__name__)

TARGET_QUERIES = [
    "research scientist Toronto bioinformatics",
    "research scientist Toronto computational biology",
    "research intern computational genomics Canada",
    "co-op research life sciences Toronto",
    "research scientist Deep Genomics",
    "researcher BenchSci Toronto",
    "scientist Recursion Pharmaceuticals Toronto",
    "research scientist Insitro",
    "research intern Genentech Canada",
    "researcher Toronto General Hospital",
    "scientist Princess Margaret Cancer Centre",
    "research coordinator Sunnybrook Hospital",
]


def _get_linkedin_driver():
    """Get a Selenium driver with LinkedIn cookies from the Chrome profile."""
    try:
        from _browser_send import _get_or_create_driver, _is_logged_in
        driver = _get_or_create_driver(headless=True)
        driver.get("https://www.linkedin.com/feed/")
        time.sleep(3)
        if "login" in driver.current_url.lower():
            logger.warning("Not logged into LinkedIn — skipping")
            return None
        return driver
    except Exception as e:
        logger.warning(f"Failed to get LinkedIn driver: {e}")
        return None


class LinkedInScraper:
    def __init__(self):
        self.driver = None

    def scrape_all(self):
        """Run all LinkedIn scraping tasks."""
        from config import _config
        if not _config.get("linkedin_enabled", False):
            logger.info("LinkedIn scraping disabled in config")
            return {"skipped": True, "reason": "disabled"}

        self.driver = _get_linkedin_driver()
        if not self.driver:
            return {"error": "Not logged into LinkedIn"}

        results = {"queries": 0, "profiles": 0, "emails_found": 0}

        try:
            for query in TARGET_QUERIES:
                try:
                    postings = self.scrape_job_postings(query)
                    results["queries"] += 1

                    for posting in postings:
                        if posting.get("poster_profile_url"):
                            person = self.scrape_person_profile(posting["poster_profile_url"])
                            if person:
                                email = self.discover_email_from_profile(person)
                                if email:
                                    self._store_target(person, email, posting)
                                    results["emails_found"] += 1
                                else:
                                    self._store_target(person, None, posting)
                                results["profiles"] += 1
                                time.sleep(8)

                    time.sleep(3)
                except Exception as e:
                    logger.warning(f"Query '{query}' failed: {e}")

        finally:
            if self.driver:
                try:
                    self.driver.quit()
                except Exception:
                    pass
                self.driver = None

        return results

    def scrape_job_postings(self, query):
        """Scrape LinkedIn job search results for a query."""
        from urllib.parse import quote_plus
        url = f"https://www.linkedin.com/jobs/search/?keywords={quote_plus(query)}&f_TPR=r2592000&f_WT=2"

        try:
            self.driver.get(url)
            time.sleep(3)

            from selenium.webdriver.common.by import By
            postings = []

            cards = self.driver.find_elements(By.CSS_SELECTOR, '.job-card-container, .jobs-search-results__card')

            for card in cards[:10]:
                try:
                    title_el = card.find_element(By.CSS_SELECTOR, '.job-card-list__title, .artdeco-entity-lockup__title')
                    title = title_el.text.strip() if title_el else ""

                    company_el = card.find_element(By.CSS_SELECTOR, '.artdeco-entity-lockup__subtitle, .job-card-container__primary-description')
                    company = company_el.text.strip() if company_el else ""

                    link_el = card.find_element(By.CSS_SELECTOR, 'a[href*="/jobs/view/"]')
                    apply_url = link_el.get_attribute("href") if link_el else ""

                    poster_el = card.find_elements(By.CSS_SELECTOR, '.job-card-container__link, .artdeco-entity-lockup__image')
                    poster_url = ""
                    if poster_el:
                        poster_url = poster_el[0].get_attribute("href") or ""

                    if title:
                        postings.append({
                            "job_title": title,
                            "company": company,
                            "apply_url": apply_url,
                            "poster_profile_url": poster_url,
                            "query": query,
                        })
                except Exception:
                    continue

            return postings

        except Exception as e:
            logger.debug(f"Job posting scrape failed: {e}")
            return []

    def scrape_person_profile(self, profile_url):
        """Scrape a LinkedIn person's profile for basic info."""
        if not profile_url or "linkedin.com/in/" not in profile_url:
            return None

        try:
            self.driver.get(profile_url)
            time.sleep(3)

            from selenium.webdriver.common.by import By

            name = ""
            title = ""
            summary = ""

            try:
                name_el = self.driver.find_element(By.CSS_SELECTOR, 'h1.text-heading-xlarge')
                name = name_el.text.strip() if name_el else ""
            except Exception:
                pass

            try:
                title_el = self.driver.find_element(By.CSS_SELECTOR, '.text-body-medium.break-words')
                title = title_el.text.strip() if title_el else ""
            except Exception:
                pass

            try:
                summary_el = self.driver.find_elements(By.CSS_SELECTOR, '.pv-about__summary-text, .pv-about-section .inline-show-more-text')
                if summary_el:
                    summary = summary_el[0].text.strip()[:500]
            except Exception:
                pass

            if name:
                return {
                    "name": name,
                    "title": title,
                    "summary": summary,
                    "linkedin_url": profile_url,
                }

        except Exception as e:
            logger.debug(f"Profile scrape failed for {profile_url}: {e}")

        return None

    def discover_email_from_profile(self, person):
        """Try to find an email from a LinkedIn profile."""
        try:
            contact_button = self.driver.find_elements(By.CSS_SELECTOR, '[data-control-name="contact_see_more"]')
            if contact_button:
                contact_button[0].click()
                time.sleep(2)

                from selenium.webdriver.common.by import By
                emails = self.driver.find_elements(By.CSS_SELECTOR, 'a[href*="mailto"]')
                for el in emails:
                    href = el.get_attribute("href") or ""
                    email = href.replace("mailto:", "").split("?")[0].strip().lower()
                    if email and "@" in email:
                        return email

                text = self.driver.find_element(By.CSS_SELECTOR, '.pv-contact-info').text
                email_match = re.search(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}", text)
                if email_match:
                    return email_match.group(0).lower()

        except Exception:
            pass

        return None

    def _store_target(self, person, email, posting=None):
        """Store a LinkedIn target in the database."""
        conn = get_connection()
        cursor = conn.cursor()

        target_type = "industry_scientist"
        company = posting.get("company", "") if posting else ""
        if "recruiter" in (person.get("title", "") or "").lower():
            target_type = "recruiter"

        try:
            cursor.execute("""
                INSERT OR IGNORE INTO linkedin_targets
                    (name, title, company, linkedin_url, email, email_source,
                     summary, job_posting_url, job_title, target_type, status)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending')
            """, (
                person.get("name", ""),
                person.get("title", ""),
                company,
                person.get("linkedin_url", ""),
                email,
                "linkedin" if email else None,
                person.get("summary", ""),
                posting.get("apply_url", "") if posting else None,
                posting.get("job_title", "") if posting else None,
                target_type,
            ))
            conn.commit()
        except Exception as e:
            logger.debug(f"Failed to store LinkedIn target: {e}")
        finally:
            conn.close()
