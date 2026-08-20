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
]


def is_research_stream(title: str) -> bool:
    """Check if a faculty title indicates a research-stream position."""
    title_lower = title.lower()
    for exclude in NON_RESEARCH_TITLES:
        if exclude in title_lower:
            return False
    return True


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
            self._browser = self._play.chromium.launch(headless=self._headless)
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
            page.goto(url, wait_until="networkidle", timeout=timeout)
            return page
        except Exception as e:
            logger.debug(f"Failed to navigate to {url}: {e}")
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

    def get_html(self, url: str, timeout: int = 30000) -> str:
        """Get full HTML content from a page."""
        page = self.goto(url, timeout)
        if not page:
            return ""
        try:
            return page.content()
        except Exception as e:
            logger.debug(f"Failed to get HTML from {url}: {e}")
            return ""
        finally:
            try:
                page.close()
            except Exception:
                pass

    def get_mailto_emails(self, url: str, timeout: int = 30000) -> List[str]:
        """Extract all mailto: email addresses from a page."""
        page = self.goto(url, timeout)
        if not page:
            return []
        try:
            emails = page.evaluate("""
                () => Array.from(document.querySelectorAll('a[href*="mailto"]'))
                    .map(a => a.href.replace('mailto:', '').split('?')[0].trim().toLowerCase())
                    .filter(e => e.includes('@'))
            """)
            return list(set(emails))
        except Exception as e:
            logger.debug(f"Failed to extract mailto emails from {url}: {e}")
            return []
        finally:
            try:
                page.close()
            except Exception:
                pass

    def extract_text_emails(self, text: str) -> List[str]:
        """Extract email addresses from raw text using regex."""
        found = re.findall(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}", text)
        return list(set(f.lower().strip() for f in found))

    def get_all_emails(self, url: str, timeout: int = 30000) -> List[str]:
        """Extract all email addresses from a page (mailto links + text)."""
        page = self.goto(url, timeout)
        if not page:
            return []
        try:
            text = page.inner_text("body")
            mailto_emails = page.evaluate("""
                () => Array.from(document.querySelectorAll('a[href*="mailto"]'))
                    .map(a => a.href.replace('mailto:', '').split('?')[0].trim().toLowerCase())
                    .filter(e => e.includes('@'))
            """)
            text_emails = self.extract_text_emails(text)
            return list(set(mailto_emails + text_emails))
        except Exception as e:
            logger.debug(f"Failed to extract emails from {url}: {e}")
            return []
        finally:
            try:
                page.close()
            except Exception:
                pass

    def evaluate(self, url: str, js_code: str, timeout: int = 30000):
        """Execute JavaScript on a page and return the result."""
        page = self.goto(url, timeout)
        if not page:
            return None
        try:
            return page.evaluate(js_code)
        except Exception as e:
            logger.debug(f"JS evaluation failed on {url}: {e}")
            return None
        finally:
            try:
                page.close()
            except Exception:
                pass
