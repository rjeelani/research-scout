import re
import time
import logging
import requests
from urllib.parse import urljoin
from typing import Optional, List

logger = logging.getLogger(__name__)

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
}

REQUEST_DELAY = 0.3
DEFAULT_TIMEOUT = 12
MAX_RETRIES = 2

TEACHING_KEYWORDS = ["teaching stream", "emeritus", "part-time", "clta", "sessional", "lecturer"]


def is_research_stream(title: str) -> bool:
    """Check if a faculty title indicates a research-stream position."""
    if not title:
        return False
    t = title.lower()
    if any(k in t for k in TEACHING_KEYWORDS):
        return False
    if any(k in t for k in ["professor", "scientist", "investigator", "chair"]):
        return True
    return True


def safe_request(url: str, timeout: int = DEFAULT_TIMEOUT, retries: int = MAX_RETRIES) -> Optional[str]:
    """Make an HTTP GET request with retry logic and error handling.

    Args:
        url: The URL to fetch.
        timeout: Request timeout in seconds.
        retries: Number of retry attempts on failure.

    Returns:
        Response text on success, None on failure.
    """
    time.sleep(REQUEST_DELAY)
    last_error = None
    for attempt in range(retries + 1):
        try:
            resp = requests.get(url, headers=HEADERS, timeout=timeout)
            resp.raise_for_status()
            return resp.text
        except requests.Timeout as e:
            last_error = e
            logger.warning(f"Timeout fetching {url} (attempt {attempt + 1}/{retries + 1})")
        except requests.HTTPError as e:
            last_error = e
            status = e.response.status_code if e.response is not None else None
            if status == 429:
                wait = min(30, 2 ** (attempt + 1))
                logger.warning(f"Rate limited on {url}, waiting {wait}s")
                time.sleep(wait)
            elif status and status >= 500:
                logger.warning(f"Server error {status} on {url} (attempt {attempt + 1})")
                time.sleep(2)
            else:
                logger.debug(f"HTTP {status} for {url}")
                return None
        except requests.RequestException as e:
            last_error = e
            logger.debug(f"Request failed for {url}: {e}")
            return None
        except Exception as e:
            last_error = e
            logger.debug(f"Unexpected error for {url}: {e}")
            return None
    logger.warning(f"All {retries + 1} attempts failed for {url}: {last_error}")
    return None

def extract_emails(text):
    pattern = r'[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}'
    return list(set(re.findall(pattern, text or "")))

def clean_text(text):
    if not text:
        return ""
    text = re.sub(r'\s+', ' ', text).strip()

    research_match = re.search(
        r'Research Interests?\s*(.*?)(?=Education|Teaching|Other|Primary|Back to|Selected Publications|$)',
        text, re.IGNORECASE
    )
    if research_match:
        research_text = research_match.group(1).strip()
        if len(research_text) > 30:
            return research_text

    boilerplate_patterns = [
        r'Email Address\(es\)\s*\S+',
        r'Office Phone[\s:]*[\d\-\(\)\s]+',
        r'Office Address.*?(?=Research|Education|Teaching|Selected|Publications|$)',
        r'Faculty Member\s+[\w\s]+?(?=Email|Office|Division|Position|Research|Education|$)',
        r'Follow Ushttps?://\S+',
        r'^(?:Home|Our People|People|Faculty|Directory)\s*',
        r'Website\(s\)\s+\S+',
        r'Phone:\s*[\d\-\(\)\s]+',
        r'^\d{3}[-.]?\d{3}[-.]?\d{4}\s*$',
        r'^https?://\S+\s*$',
        r'Division\(s\)/Institute\(s\)\s*[\w\s/]+?(?=Position|SGS|Appointment|Research|$)',
        r'SGS Status\s+[\w\s]+?(?=Appointment|Position|Research|$)',
        r'Appointment Status\s+[\w\s]+',
        r'Position\s+(?:Assistant |Associate )?Professor',
        r'Breadcrumb\s+Home\s+',
        r'Our People\s+',
    ]
    for pattern in boilerplate_patterns:
        text = re.sub(pattern, '', text, flags=re.IGNORECASE)

    text = re.sub(r'\s+', ' ', text).strip()
    return text

def make_absolute(base_url, relative_url):
    if not relative_url:
        return None
    if relative_url.startswith("http"):
        return relative_url
    return urljoin(base_url, relative_url)
