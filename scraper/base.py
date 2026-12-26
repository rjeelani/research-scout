import re
import socket
import unicodedata
import time
import logging
import requests
import urllib3.util.connection
from urllib.parse import urljoin
from typing import Optional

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


# Some U of T sites publish an IPv6 address that never answers, which costs 20 seconds a page.
urllib3.util.connection.allowed_gai_family = lambda: socket.AF_INET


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


EMAIL_RE = re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9-]+(?:\.[a-zA-Z0-9-]+)*\.[a-zA-Z]{2,}")

GENERIC_MAILBOX = re.compile(
    r"^(?:no-?reply|do-?not-?reply|webmaster|postmaster|abuse|admin\w*|info\w*|support|help\w*|contact\w*|office\w*|"
    r"reception|communications?|media|news|events|hr|careers?|jobs|chair\w*|grad\w*|undergrad\w*|student\w*|"
    r"registrar|library|privacy|accessibility|web|feedback|donat\w*|foundation|research|"
    r"(?:[a-z]+[._-])?(?:info|office|admin|chair|dept|department|undergrad|grad|reception|webmaster))$", re.I)

_RANK = {"exact": 3, "initials": 2, "partial": 1}


def _plain(text):
    text = unicodedata.normalize("NFKD", text or "")
    return "".join(c for c in text if not unicodedata.combining(c)).lower()


_DEGREES = {"phd", "md", "msc", "ma", "bsc", "mph", "frcpc", "frcsc", "frsc", "dphil", "scd", "rn", "mba", "jr", "sr"}


def _is_degree(text):
    words = [re.sub(r"[^a-z]", "", w) for w in _plain(text).split()]
    return bool(words) and words[0] in _DEGREES


def normalize_name(name):
    """Turn a scraped label into "First Last". Returns '' when it is not a person's name."""
    name = re.sub(r"[\u200b\u200e\ufeff]", "", name or "")
    name = re.sub(r"\([^)]*\)", " ", name)
    name = re.sub(r"^(?:\s*email\b[:\s]*)+", "", name, flags=re.I)
    name = re.sub(r"^\s*(?:dr|prof|professor)\.?\s+", "", " ".join(name.split()), flags=re.I)
    pieces = [p.strip() for p in name.split(",") if p.strip()]
    if len(pieces) > 1 and not _is_degree(pieces[1]):
        name = f"{pieces[1]} {pieces[0]}"  # "Abbey, Susan E"
    else:
        name = pieces[0] if pieces else ""
    words = name.split()
    while len(words) > 2 and _is_degree(words[-1]):
        words.pop()
    if re.search(r"(?i)professor|director|programs?\b", name) or len(name) > 50:
        return ""  # a job title stuck to the name
    if not 2 <= len(words) <= 6 or re.search(r"[\d:?!@/&|\"]", name):
        return ""
    if not (words[0][0].isupper() and words[-1][0].isalpha()):
        return ""
    return " ".join(words)


def name_parts(name):
    """(first, last) in plain lowercase letters, ignoring titles, degrees and initials."""
    words = _plain(normalize_name(name) or name).replace(",", " ").split()
    words = [re.sub(r"[^a-z]", "", w) for w in words]
    words = [w for w in words if w and w not in ("dr", "prof", "professor") and w not in _DEGREES]
    return (words[0], words[-1]) if len(words) > 1 else ("", words[0] if words else "")


# Short forms that are really the same name. Sharing a beginning is not enough: Hong is not Hongbo.
_NICKNAMES = [set(group.split()) for group in (
    "alexander alexandra alex sandy", "andrew andy drew", "anthony antonio tony", "benjamin ben", "charles charlie chuck",
    "christopher christine christina christopher chris", "daniel danielle dan danny", "david dave", "deborah debra deb",
    "donald don", "douglas doug", "edward ed eddie ted", "elizabeth liz beth", "frederick fred", "geoffrey geoff", "gregory greg",
    "jacob jake", "jacqueline jackie", "james jim jamie", "jeffrey jeff", "jennifer jen jenny", "jessica jess", "john jack",
    "jonathan jon", "joseph joe", "joshua josh", "katherine kathryn catherine kate kathy cathy katie", "kenneth ken", "kimberly kim",
    "lawrence larry", "margaret maggie peggy", "matthew matt", "michael mike", "nathaniel nathan nate", "nicholas nick", "pamela pam",
    "patricia pat patty tricia", "patrick pat", "peter pete", "philip phillip phil", "rebecca becky", "richard rich rick dick",
    "robert rob bob", "ronald ron", "samuel samantha sam", "stephanie steph", "stephen steven steve", "susan sue", "theodore ted",
    "theresa teresa terry", "thomas tom", "timothy tim", "valerie val", "victoria vicky", "vincent vince", "william will bill",
    "zachary zach")]


_SURNAME_PARTS = {"de", "da", "di", "del", "della", "der", "den", "van", "von", "la", "le", "el", "al", "bin", "ibn", "dos", "st", "ten", "ter"}


def _given_names(name):
    words = [re.sub(r"[^a-z]", "", w) for w in _plain(name).replace(",", " ").split()]
    words = [w for w in words if w and w not in ("dr", "prof", "professor") and w not in _DEGREES]
    return words[:1] + [w for w in words[1:-1] if w not in _SURNAME_PARTS]


def is_author(author, name):
    """Whether a printed author ("Jane A Smith") can be this person. Surname, given name and any middle initial must agree."""
    person = normalize_name(name) or name
    (_, author_last), (first, last) = name_parts(author), name_parts(person)
    theirs, ours = _given_names(author), _given_names(person)
    if not theirs or not ours or not first or author_last != last:
        return False
    # "Hai Ying" and "Hai-Ying" are one name printed two ways.
    if len(theirs[0]) > 1 and len(ours[0]) > 1 and (theirs[0] in ("".join(ours[:2]), "".join(ours))
                                                    or ours[0] in ("".join(theirs[:2]), "".join(theirs))):
        return True
    if len(theirs[0]) == 1 or len(ours[0]) == 1:
        same = theirs[0][0] == ours[0][0]
    else:
        # "Ibukun-Oluwa" also prints as "Ibukun", but a short half such as Hong-Bo is not Hong.
        halves = [_plain(n).split()[0].split("-")[0] for n in (author, person)]
        same = theirs[0] == ours[0] or any(len(h) > 4 and h == other for h, other in zip(halves, (ours[0], theirs[0]), strict=True)) or any({theirs[0], ours[0]} <= group for group in _NICKNAMES)
    middles_clash = len(theirs) > 1 and len(ours) > 1 and theirs[1][0] != ours[1][0]
    return same and not middles_clash


_WORKPLACES = {
    "uhn": r"University Health Network|\bUHN\b|Toronto General|Toronto Western|Princess Margaret|Krembil|Toronto Rehab|\bKITE\b|Ajmera|McEwen",
    "sickkids": r"Sick ?Kids|Sick Children|Peter Gilgan", "sunnybrook": r"Sunnybrook|Hurvitz|Odette|Schulich Heart",
    "camh": r"Addiction and Mental Health|\bCAMH\b", "sinai": r"Sinai|Lunenfeld", "lunenfeld": r"Sinai|Lunenfeld", "unityhealth": r"Unity Health|St\.? Michael|St\.? Joseph",
    "smh": r"Unity Health|St\.? Michael", "baycrest": r"Baycrest|Rotman Research", "wchospital": r"Women's College",
    "hollandbloorview": r"Holland Bloorview|Bloorview", "oahpp": r"Public Health Ontario|Agency for Health Protection",
    "iwh.": r"Institute for Work", "ices.": r"\bICES\b|Clinical Evaluative Sciences", "ontariohealth": r"Ontario Health|Cancer Care Ontario",
}


def works_there(address, department="", email=""):
    """Whether an author's printed address fits where we know this person works. True when there is nothing to compare."""
    address, email = address or "", (email or "").lower()
    if not address.strip() or re.search(r"University of Toronto", address, re.I) or email and email in address.lower():
        return True
    known = f"{department} {email.rpartition('@')[2]}".lower()
    expected = [pattern for key, pattern in _WORKPLACES.items() if key in known]
    if expected:
        return any(re.search(pattern, address, re.I) for pattern in expected)
    # University people often print only their hospital, so only another university is a warning sign.
    return not re.search(r"\bUniversit", address) or any(re.search(p, address, re.I) for p in _WORKPLACES.values())


def match_email_to_name(name, email):
    """How well an address fits a name: exact, initials, partial or unverified."""
    first, last = name_parts(name)
    raw = _plain(email.split("@")[0])
    prefix = re.sub(r"[^a-z]", "", raw)
    if not first or len(last) < 2:
        return "unverified"
    if prefix in (first + last, last + first):
        return "exact"
    if prefix in (first[0] + last, last + first[0], first[:2] + last, first + last[0]):
        return "initials"
    if len(prefix) >= 6 and (first[0] + last).startswith(prefix):
        return "initials"  # older accounts are cut to eight letters: manderso
    if len(last) > 3 and last in prefix:
        return "partial"
    pieces = [p for p in re.split(r"[^a-z]+", raw) if p]
    if last in pieces or (len(first) > 3 and first in pieces):
        return "partial"
    return "unverified"


def pick_email(name, emails):
    """Choose the address that belongs to this person. Returns (email, quality).

    An address that does not resemble the name is only accepted when it is the
    single personal address on the page, and it stays marked 'unverified'.
    """
    personal = []
    for email in emails:
        email = (email or "").strip().strip(".").lower()
        if EMAIL_RE.fullmatch(email) and not GENERIC_MAILBOX.match(email.split("@")[0]) and email not in personal:
            personal.append(email)
    ranked = sorted(personal, key=lambda e: _RANK.get(match_email_to_name(name, e), 0), reverse=True)
    if ranked and match_email_to_name(name, ranked[0]) != "unverified":
        return ranked[0], match_email_to_name(name, ranked[0])
    if len(personal) == 1:
        return personal[0], "unverified"
    return "", ""


def emails_in_page(soup, text=""):
    """Every address on a page: mailto links first, then plain text."""
    found = [a["href"].split(":", 1)[1].split("?")[0] for a in soup.select("a[href^='mailto:' i]")]
    return found + EMAIL_RE.findall(text or soup.get_text(" "))


def has_term(term, text):
    """Whole-word search, so 'R' does not match every word containing an r."""
    flags = 0 if len(term) == 1 else re.I
    return re.search(rf"(?<![\w&]){re.escape(term)}(?![\w&])", text or "", flags) is not None
