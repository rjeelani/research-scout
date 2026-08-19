import re
import time
import requests
from urllib.parse import urljoin

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
}

REQUEST_DELAY = 0.3

TEACHING_KEYWORDS = ["teaching stream", "emeritus", "part-time", "clta", "sessional", "lecturer"]

def is_research_stream(title):
    if not title:
        return False
    t = title.lower()
    if any(k in t for k in TEACHING_KEYWORDS):
        return False
    if any(k in t for k in ["professor", "scientist", "investigator", "chair"]):
        return True
    return True

def safe_request(url, timeout=12):
    time.sleep(REQUEST_DELAY)
    try:
        resp = requests.get(url, headers=HEADERS, timeout=timeout)
        resp.raise_for_status()
        return resp.text
    except Exception:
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
