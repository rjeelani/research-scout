"""Central configuration.

Precedence for every setting: config.json, then .env, then the default here.
If config.json exists but cannot be read, dry-run is forced on, so a typo can
never turn into real emails.
"""
import json
import logging
import os

from dotenv import load_dotenv

logger = logging.getLogger(__name__)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
# "python demo.py" sets this. The demo has its own data and settings and can never send.
DEMO = os.getenv("RESEARCHSCOUT_DEMO") == "1"
DATA_DIR = os.path.join(BASE_DIR, "demo_data" if DEMO else "data")

if not DEMO:
    load_dotenv(os.path.join(BASE_DIR, ".env"))

_config = {}
CONFIG_ERROR = ""
CONFIG_PATH = os.path.join(DATA_DIR if DEMO else BASE_DIR, "config.json")
if os.path.isfile(CONFIG_PATH):
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8-sig") as f:
            _config = json.load(f)
        if not isinstance(_config, dict):
            raise ValueError("config.json must contain a JSON object")
    except (OSError, ValueError) as e:
        _config = {}
        CONFIG_ERROR = f"config.json could not be read ({e}). Dry-run is forced on until it is fixed."
        logger.error(CONFIG_ERROR)

_TRUE = {"1", "true", "yes", "on"}
_FALSE = {"0", "false", "no", "off"}


# The examples in .env.example. Someone who copied the file has not chosen these.
_PLACEHOLDERS = {"your name", "your full name", "you@institution.ca", "you@gmail.com", "you@example.com"}


def _setting(key, env=None, default=None):
    """Look a setting up in config.json, then .env. Blank and example values count as unset."""
    if key in (_config.get("cleared") or []):
        return default
    value = _config.get(key)
    if value is None or value == "":
        value = os.getenv(env) if env and not DEMO else None
    if isinstance(value, str) and value.strip().lower() in _PLACEHOLDERS:
        value = None
    return default if value is None or value == "" else value


def _flag(key, env=None, default=False):
    value = _setting(key, env, default)
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in _TRUE:
        return True
    if text in _FALSE:
        return False
    logger.warning("Setting %s has unrecognised value %r; using %s", key, value, default)
    return default


def _path(key, env, default):
    """Resolve relative paths against the project, not the current directory."""
    value = os.path.expanduser(str(_setting(key, env, default)))
    return value if os.path.isabs(value) else os.path.join(BASE_DIR, value)


# --- Who you are ---
CONTACT_NAME = _setting("contact_name", "NAME", "Your Name")
CONTACT_FIRST_NAME = (CONTACT_NAME.split() or ["there"])[0]
CONTACT_STUDENT_NUMBER = _setting("student_number", "STUDENT_NUMBER", "")
CONTACT_PHONE = _setting("phone", "PHONE", "")
CONTACT_EMAIL = _setting("contact_email", "EMAIL", "")
SENDER_EMAIL = _setting("sender_email", "SENDER_EMAIL", "")
TEST_EMAIL = _setting("test_email", "TEST_EMAIL", "")

STUDENT_YEAR = _setting("student_year", "STUDENT_YEAR", "")
STUDENT_MAJOR = _setting("student_major", "STUDENT_MAJOR", "")
STUDENT_PROGRAM = _setting("student_program", "STUDENT_PROGRAM", "")
STUDENT_SKILLS = _setting("student_skills", "STUDENT_SKILLS", "")
STUDENT_ABOUT = _setting("student_about", "STUDENT_ABOUT", "")  # a sentence in your own words, used as written

RESUME_PATH = _path("resume_path", "RESUME_PATH", os.path.join(DATA_DIR, "attachments", "Resume.pdf"))
TRANSCRIPT_PATH = _path("transcript_path", "TRANSCRIPT_PATH", os.path.join(DATA_DIR, "attachments", "Transcript.pdf"))
ATTACH_TRANSCRIPT = _flag("attach_transcript", None, False)  # it shows grades, so only when you ask for it

# --- Storage and logging ---
DB_PATH = os.path.join(DATA_DIR, "research.db")
LOG_FILE = _path("log_file", None, os.path.join(DATA_DIR, "automation.log"))
LOG_LEVEL = _setting("log_level", None, "INFO")

# --- Sending ---
EMAIL_TRANSPORT = str(_setting("email_transport", "EMAIL_TRANSPORT", "gmail")).lower()
GMAIL_CREDENTIALS_PATH = _path("gmail_credentials_path", "GMAIL_CREDENTIALS_PATH",
                               os.path.join(DATA_DIR, "gmail_credentials.json"))
GMAIL_TOKEN_PATH = _path("gmail_token_path", "GMAIL_TOKEN_PATH", os.path.join(DATA_DIR, "gmail_token.json"))

# --- Safety ---
DRY_RUN = True if CONFIG_ERROR or DEMO else _flag("dry_run", "DRY_RUN", True)
TEST_MODE = _flag("test_mode", "TEST_MODE", False)
SAFE_MODE = _flag("safe_mode", "SAFE_MODE", True)
KILL_SWITCH_PATH = os.path.join(DATA_DIR, "kill_switch")
HUMAN_APPROVAL_REQUIRED_FIRST_N = _setting("human_approval_required_first_n", None, 10)
AUTO_APPROVE_THRESHOLD = _setting("auto_approve_threshold", None, 70)
MIN_EMAIL_CONFIDENCE_SCORE = _setting("min_email_confidence_score", None, 0.55)
MAX_EMAILS_PER_DAY = _setting("max_emails_per_day", None, 20)
MAX_EMAILS_PER_HOUR = _setting("max_emails_per_hour", None, 5)
SEND_WINDOW_ENABLED = _flag("send_window_enabled", None, False)
SEND_WINDOW_HOURS = _setting("send_window_hours", None, [9, 10, 11])
SEND_WINDOW_DAYS = _setting("send_window_days", None, [0, 1, 2, 3, 4])

# --- Follow-ups. These seed the database once; after that the Follow-Ups page owns them. ---
FOLLOWUP_INTERVAL_DAYS = _setting("followup_interval_days", None, 7)
FOLLOWUP_MAX = _setting("followup_max", None, 2)

# --- Automation ---
DAEMON_INTERVAL_MINUTES = _setting("daemon_interval_minutes", None, 30)
ENRICHMENT_BATCH_SIZE = _setting("enrichment_batch_size", None, 50)
REAUTH_NOTIFICATION_INTERVAL_HOURS = _setting("reauth_notification_interval_hours", None, 6)

# --- Matching ---
DEFAULT_SCORING_WEIGHTS = {
    "research_fit": 35, "publications": 20, "availability": 25,
    "response_likelihood": 10, "skill_match": 20, "email_confidence": 15, "lab_size": 10,
}
SCORING_WEIGHTS = {**DEFAULT_SCORING_WEIGHTS, **(_config.get("scoring_weights") or {})}

# --- Outside services ---
USE_OLLAMA = _flag("use_ollama", "USE_OLLAMA", True)
OLLAMA_MODEL = _setting("ollama_model", "OLLAMA_MODEL", "llama3:8b")
OLLAMA_BASE_URL = str(_setting("ollama_base_url", "OLLAMA_BASE_URL", "http://localhost:11434")).rstrip("/")
NCBI_API_KEY = _setting("ncbi_api_key", "NCBI_API_KEY", "")

BIO_MATH_KEYWORDS = [
    "bioinformatics", "computational biology", "mathematical biology",
    "biostatistics", "genomics", "proteomics", "systems biology",
    "machine learning", "deep learning", "data science",
    "dynamical systems", "statistical modeling", "population genetics",
    "epidemiology", "neural networks", "image analysis",
    "signal processing", "quantitative biology", "network analysis",
    "single-cell", "transcriptomics", "metagenomics",
    "phylogenetics", "computational neuroscience", "biomathematics",
    "data analysis", "python", "r programming", "statistics",
    "mathematical modeling", "computational", "quantitative",
]

_PLACEHOLDER_NAMES = {"", "your name", "your full name"}

# What the Settings page may change: config.json key -> name in this module.
EDITABLE = {
    "contact_name": "CONTACT_NAME", "contact_email": "CONTACT_EMAIL", "sender_email": "SENDER_EMAIL",
    "test_email": "TEST_EMAIL", "student_year": "STUDENT_YEAR", "student_major": "STUDENT_MAJOR",
    "student_program": "STUDENT_PROGRAM", "student_about": "STUDENT_ABOUT", "email_transport": "EMAIL_TRANSPORT",
    "dry_run": "DRY_RUN", "test_mode": "TEST_MODE", "attach_transcript": "ATTACH_TRANSCRIPT",
    "max_emails_per_day": "MAX_EMAILS_PER_DAY", "max_emails_per_hour": "MAX_EMAILS_PER_HOUR",
}


def _modified():
    try:
        return os.stat(CONFIG_PATH).st_mtime_ns
    except OSError:
        return None


_loaded_version = _modified()


def refresh():
    """Pick up what the Settings page changed since this process started. An unreadable file means dry-run."""
    global _loaded_version, DRY_RUN
    version = _modified()
    if version is None or version == _loaded_version:
        return
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8-sig") as f:
            stored = json.load(f)
        if not isinstance(stored, dict):
            raise ValueError("not a JSON object")
    except (OSError, ValueError) as e:
        logger.error("config.json could not be read (%s). Dry-run is on until it is fixed.", e)
        DRY_RUN = True
        return
    _loaded_version = version
    _config.clear()
    _config.update(stored)
    for key, name in EDITABLE.items():
        if key in ("dry_run", "test_mode", "attach_transcript"):
            globals()[name] = _flag(key, name, key == "dry_run") or (DEMO and key == "dry_run")
        elif key in stored:
            globals()[name] = stored[key] or globals()[name] if key not in (stored.get("cleared") or []) else ""


def save_settings(**changes):
    """Write settings to config.json and use them straight away. Keeps everything else in the file."""
    global CONTACT_FIRST_NAME, _loaded_version
    if CONFIG_ERROR:
        raise ValueError(CONFIG_ERROR)
    unknown = set(changes) - set(EDITABLE)
    if unknown:
        raise ValueError(f"Not editable here: {', '.join(sorted(unknown))}")
    if DEMO:
        changes.pop("dry_run", None)
        os.makedirs(DATA_DIR, exist_ok=True)
    stored = {}
    if os.path.isfile(CONFIG_PATH):
        with open(CONFIG_PATH, "r", encoding="utf-8-sig") as f:
            stored = json.load(f)
    changes = {k: v.strip() if isinstance(v, str) else v for k, v in changes.items()}
    # Blank normally means "use .env", so remember which settings were emptied on purpose.
    cleared = (set(stored.get("cleared") or []) - set(changes)) | {k for k, v in changes.items() if v == ""}
    stored.update(changes)
    stored["cleared"] = sorted(cleared)
    temporary = CONFIG_PATH + ".tmp"
    with open(temporary, "w", encoding="utf-8") as f:
        json.dump(stored, f, indent=2, ensure_ascii=False)
    os.replace(temporary, CONFIG_PATH)
    _loaded_version = _modified()
    _config.clear()
    _config.update(stored)
    for key, value in changes.items():
        globals()[EDITABLE[key]] = value
    CONTACT_FIRST_NAME = (CONTACT_NAME.split() or ["there"])[0]


def identity_problem():
    """Say what is missing before an email could honestly be signed, or ''."""
    if CONTACT_NAME.strip().lower() in _PLACEHOLDER_NAMES:
        return "Your name is not set. Add it on the Settings page."
    return ""


def get_attachments():
    """The files a first email carries: your resume, and your transcript only if you turned that on."""
    return [p for p in (RESUME_PATH, TRANSCRIPT_PATH if ATTACH_TRANSCRIPT else "") if os.path.isfile(p)]


def get_config():
    """Return the effective settings as a dict (no secrets)."""
    return {
        "contact_name": CONTACT_NAME,
        "contact_first_name": CONTACT_FIRST_NAME,
        "contact_student_number": CONTACT_STUDENT_NUMBER,
        "contact_phone": CONTACT_PHONE,
        "contact_email": CONTACT_EMAIL,
        "sender_email": SENDER_EMAIL,
        "student_year": STUDENT_YEAR,
        "student_major": STUDENT_MAJOR,
        "student_program": STUDENT_PROGRAM,
        "student_skills": STUDENT_SKILLS,
        "test_email": TEST_EMAIL,
        "data_dir": DATA_DIR,
        "resume_path": RESUME_PATH,
        "transcript_path": TRANSCRIPT_PATH,
        "email_transport": EMAIL_TRANSPORT,
        "auto_approve_threshold": AUTO_APPROVE_THRESHOLD,
        "min_email_confidence_score": MIN_EMAIL_CONFIDENCE_SCORE,
        "max_emails_per_day": MAX_EMAILS_PER_DAY,
        "max_emails_per_hour": MAX_EMAILS_PER_HOUR,
        "followup_interval_days": FOLLOWUP_INTERVAL_DAYS,
        "followup_max": FOLLOWUP_MAX,
        "use_ollama": USE_OLLAMA,
        "ollama_model": OLLAMA_MODEL,
        "ollama_base_url": OLLAMA_BASE_URL,
        "send_window_enabled": SEND_WINDOW_ENABLED,
        "send_window_hours": SEND_WINDOW_HOURS,
        "send_window_days": SEND_WINDOW_DAYS,
        "enrichment_batch_size": ENRICHMENT_BATCH_SIZE,
        "dry_run": DRY_RUN,
        "test_mode": TEST_MODE,
        "safe_mode": SAFE_MODE,
        "kill_switch_path": KILL_SWITCH_PATH,
        "human_approval_required_first_n": HUMAN_APPROVAL_REQUIRED_FIRST_N,
        "daemon_interval_minutes": DAEMON_INTERVAL_MINUTES,
        "reauth_notification_interval_hours": REAUTH_NOTIFICATION_INTERVAL_HOURS,
        "log_file": LOG_FILE,
        "log_level": LOG_LEVEL,
        "db_path": DB_PATH,
    }
