import re
import time
from playwright.sync_api import sync_playwright

REQUEST_DELAY = 0.5

NON_RESEARCH_TITLES = [
    "emeritus", "teaching stream", "part-time", "adjunct",
    "lecturer", "sessional", "clta", "associate member",
    "courtesy appointment", "professor of practice",
]

def is_research_stream(title):
    title_lower = title.lower()
    for exclude in NON_RESEARCH_TITLES:
        if exclude in title_lower:
            return False
    return True


class PlaywrightScraper:
    def __init__(self, headless=True, delay=REQUEST_DELAY):
        self.delay = delay
        self._play = None
        self._browser = None

    def __enter__(self):
        self._play = sync_playwright().start()
        self._browser = self._play.chromium.launch(headless=True)
        return self

    def __exit__(self, *args):
        if self._browser:
            self._browser.close()
        if self._play:
            self._play.stop()

    def _rate_limit(self):
        if self.delay:
            time.sleep(self.delay)

    def goto(self, url, timeout=30000):
        page = self._browser.new_page()
        try:
            page.goto(url, wait_until="networkidle", timeout=timeout)
            return page
        except Exception:
            page.close()
            return None

    def get_text(self, url, timeout=30000):
        page = self.goto(url, timeout)
        if not page:
            return ""
        try:
            text = page.inner_text("body")
            return text
        finally:
            page.close()

    def get_html(self, url, timeout=30000):
        page = self.goto(url, timeout)
        if not page:
            return ""
        try:
            return page.content()
        finally:
            page.close()

    def get_mailto_emails(self, url, timeout=30000):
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
        finally:
            page.close()

    def extract_text_emails(self, text):
        found = re.findall(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}", text)
        return list(set(f.lower().strip() for f in found))

    def get_all_emails(self, url, timeout=30000):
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
            all_emails = list(set(mailto_emails + text_emails))
            return all_emails
        finally:
            page.close()

    def evaluate(self, url, js_code, timeout=30000):
        page = self.goto(url, timeout)
        if not page:
            return None
        try:
            return page.evaluate(js_code)
        finally:
            page.close()
