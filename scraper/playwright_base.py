import re
import time
import logging
from typing import Optional, List
from playwright.sync_api import sync_playwright

logger = logging.getLogger(__name__)

REQUEST_DELAY = 0.5

NON_RESEARCH_TITLES = [
    "emeritus", "teaching stream", "part-time", "adjunct",
    "lecturer", "sessional", "clta", "associate member",
    "courtesy appointment", "professor of practice",
    "postdoctoral", "research associate", "student",
]


def is_research_stream(title: str) -> bool:
    """Check if a faculty title indicates a research-stream position."""
    title_lower = title.lower()
    for exclude in NON_RESEARCH_TITLES:
        if exclude in title_lower:
            return False
    return True


def _launch(play, headless):
    """Playwright's own Chromium, or the Edge or Chrome already on this computer.
    Always a clean profile: the user's own browser session is never touched."""
    error = None
    for channel in (None, "msedge", "chrome"):
        try:
            return play.chromium.launch(headless=headless, channel=channel)
        except Exception as e:
            error = error or e
    raise RuntimeError("No browser for scraping. Run: python -m playwright install chromium") from error


class PlaywrightScraper:
    """Context-managed Playwright browser scraper with rate limiting and error handling."""

    def __init__(self, headless: bool = True, delay: float = REQUEST_DELAY):
        self.delay = delay
        self._play = None
        self._browser = None
        self._headless = headless

    def __enter__(self):
        try:
            self._play = sync_playwright().start()
            self._browser = _launch(self._play, self._headless)
            return self
        except Exception as e:
            logger.error(f"Failed to start Playwright browser: {e}")
            if self._play:
                self._play.stop()
            raise

    def __exit__(self, *args):
        try:
            if self._browser:
                self._browser.close()
        except Exception as e:
            logger.debug(f"Error closing browser: {e}")
        try:
            if self._play:
                self._play.stop()
        except Exception as e:
            logger.debug(f"Error stopping Playwright: {e}")

    def _rate_limit(self) -> None:
        """Enforce rate limiting between requests."""
        if self.delay:
            time.sleep(self.delay)

    def goto(self, url: str, timeout: int = 30000) -> Optional[object]:
        """Navigate to a URL and return the page, or None on failure."""
        if not self._browser:
            logger.error("Browser not initialized")
            return None
        page = None
        try:
            page = self._browser.new_page()
            page.goto(url, wait_until="domcontentloaded", timeout=timeout)
            try:  # analytics can keep a page busy forever, so quiet is a hope, not a requirement
                page.wait_for_load_state("networkidle", timeout=8000)
            except Exception:
                pass
            return page
        except Exception as e:
            logger.warning(f"Failed to navigate to {url}: {e}")
            if page:
                try:
                    page.close()
                except Exception:
                    pass
            return None

    def get_text(self, url: str, timeout: int = 30000) -> str:
        """Get visible text content from a page."""
        page = self.goto(url, timeout)
        if not page:
            return ""
        try:
            return page.inner_text("body")
        except Exception as e:
            logger.debug(f"Failed to get text from {url}: {e}")
            return ""
        finally:
            try:
                page.close()
            except Exception:
                pass

    def extract_text_emails(self, text: str) -> List[str]:
        """Extract email addresses from raw text using regex."""
        found = re.findall(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}", text)
        return list(set(f.lower().strip() for f in found))

    def evaluate_all(self, url: str, js_code: str, key: str, next_js: str = "", max_pages: int = 60) -> List[dict]:
        """Like evaluate(), for a listing split over several pages.

        Without next_js the pages are ?page=1, ?page=2 and so on (Drupal). With it,
        next_js must click the "next" control and return false on the last page.
        """
        found = {}

        def add(rows):
            before = len(found)
            for row in rows or []:
                found.setdefault(row[key], row)
            return len(found) > before

        if not next_js:
            for number in range(max_pages):
                joiner = "&" if "?" in url else "?"
                if not add(self.evaluate(f"{url}{joiner}page={number}" if number else url, js_code)):
                    break
                self._rate_limit()
            return list(found.values())

        page = self.goto(url)
        if not page:
            return []
        try:
            add(page.evaluate(js_code))
            for _ in range(max_pages):
                if not page.evaluate(next_js):
                    break
                for _ in range(40):  # the list is replaced in place, so wait for new names
                    page.wait_for_timeout(200)
                    if add(page.evaluate(js_code)):
                        break
                else:
                    logger.warning(f"Stopped early: {url} showed nothing new after 'next'")
                    break
        except Exception as e:
            logger.warning(f"Paging stopped on {url} after {len(found)} entries: {e}")
        finally:
            page.close()
        return list(found.values())

    def evaluate(self, url: str, js_code: str, timeout: int = 30000):
        """Run JavaScript on a page and return the result, or None. Tries twice: big pages sometimes crash a tab."""
        for attempt in range(2):
            page = self.goto(url, timeout)
            if not page:
                return None
            try:
                return page.evaluate(js_code)
            except Exception as e:
                logger.warning(f"Reading {url} failed (attempt {attempt + 1} of 2): {e}")
            finally:
                try:
                    page.close()
                except Exception:
                    pass
        return None
