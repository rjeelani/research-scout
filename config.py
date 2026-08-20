import os
import json
from dotenv import load_dotenv

load_dotenv()

CONTACT_NAME = os.getenv("NAME", "Your Name")
CONTACT_STUDENT_NUMBER = os.getenv("STUDENT_NUMBER", "")
CONTACT_PHONE = os.getenv("PHONE", "")
CONTACT_EMAIL = os.getenv("EMAIL", "")

CONTACT_FIRST_NAME = (CONTACT_NAME.split()[0] if CONTACT_NAME else "").strip() or "there"

TEST_EMAIL = os.getenv("TEST_EMAIL", "")

STUDENT_YEAR = os.getenv("STUDENT_YEAR", "")
STUDENT_MAJOR = os.getenv("STUDENT_MAJOR", "")
STUDENT_PROGRAM = os.getenv("STUDENT_PROGRAM", "")
STUDENT_SKILLS = os.getenv("STUDENT_SKILLS", "")

DATA_DIR = os.path.join(os.path.dirname(__file__), "data")
RESUME_PATH = os.path.join(DATA_DIR, "attachments", "Resume.pdf")
TRANSCRIPT_PATH = os.path.join(DATA_DIR, "attachments", "Transcript.pdf")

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

OLLAMA_MODEL = "llama3:8b"
OLLAMA_BASE_URL = "http://localhost:11434"
USE_OLLAMA = True

FOLLOWUP_INTERVAL_DAYS = 7
FOLLOWUP_MAX = 2

DB_PATH = os.path.join(os.path.dirname(__file__), "data", "research.db")

# --- Load config.json overrides ---
_config_path = os.path.join(os.path.dirname(__file__), "config.json")
_config = {}
if os.path.isfile(_config_path):
    try:
        with open(_config_path, "r") as f:
            _config = json.load(f)
    except Exception:
        pass

AUTO_APPROVE_THRESHOLD = _config.get("auto_approve_threshold", 70)
MAX_EMAILS_PER_DAY = _config.get("max_emails_per_day", 20)
MAX_EMAILS_PER_HOUR = _config.get("max_emails_per_hour", 5)
FOLLOWUP_INTERVAL_DAYS = _config.get("followup_interval_days", FOLLOWUP_INTERVAL_DAYS)
FOLLOWUP_MAX = _config.get("followup_max", FOLLOWUP_MAX)
USE_OLLAMA = _config.get("use_ollama", USE_OLLAMA)
OLLAMA_MODEL = _config.get("ollama_model", OLLAMA_MODEL)
SEND_WINDOW_ENABLED = _config.get("send_window_enabled", False)
SEND_WINDOW_HOURS = _config.get("send_window_hours", [9, 10, 11])
SEND_WINDOW_DAYS = _config.get("send_window_days", [0, 1, 2, 3, 4])
ENRICHMENT_BATCH_SIZE = _config.get("enrichment_batch_size", 50)
DRY_RUN = _config.get("dry_run", True)
TEST_MODE = _config.get("test_mode", False)
TEST_EMAIL = _config.get("test_email", TEST_EMAIL)
RESUME_PATH = _config.get("resume_path", RESUME_PATH)
TRANSCRIPT_PATH = _config.get("transcript_path", TRANSCRIPT_PATH)
STUDENT_YEAR = _config.get("student_year", STUDENT_YEAR)
STUDENT_MAJOR = _config.get("student_major", STUDENT_MAJOR)
STUDENT_PROGRAM = _config.get("student_program", STUDENT_PROGRAM)
STUDENT_SKILLS = _config.get("student_skills", STUDENT_SKILLS)
DAEMON_INTERVAL_MINUTES = _config.get("daemon_interval_minutes", 30)
REAUTH_NOTIFICATION_INTERVAL_HOURS = _config.get("reauth_notification_interval_hours", 6)
MIN_EMAIL_CONFIDENCE_SCORE = _config.get("min_email_confidence_score", 0.55)
MAX_FOLLOWUPS_PER_PI = _config.get("followup_max", 3)
SAFE_MODE = _config.get("safe_mode", True)
KILL_SWITCH_PATH = os.path.join(DATA_DIR, "kill_switch")
HUMAN_APPROVAL_REQUIRED_FIRST_N = _config.get("human_approval_required_first_n", 10)
LOG_FILE = _config.get("log_file", "data/automation.log")
LOG_LEVEL = _config.get("log_level", "INFO")

GMAIL_CREDENTIALS_PATH = _config.get("gmail_credentials_path", os.path.join(DATA_DIR, "gmail_credentials.json"))
GMAIL_TOKEN_PATH = _config.get("gmail_token_path", os.path.join(DATA_DIR, "gmail_token.json"))
SENDER_EMAIL = _config.get("sender_email", os.getenv("SENDER_EMAIL", ""))


def get_config():
    """Return all config values as a dict."""
    return {
        "contact_name": CONTACT_NAME,
        "contact_first_name": CONTACT_FIRST_NAME,
        "contact_student_number": CONTACT_STUDENT_NUMBER,
        "contact_phone": CONTACT_PHONE,
        "contact_email": CONTACT_EMAIL,
        "student_year": STUDENT_YEAR,
        "student_major": STUDENT_MAJOR,
        "student_program": STUDENT_PROGRAM,
        "student_skills": STUDENT_SKILLS,
        "test_email": TEST_EMAIL,
        "data_dir": DATA_DIR,
        "resume_path": RESUME_PATH,
        "transcript_path": TRANSCRIPT_PATH,
        "auto_approve_threshold": AUTO_APPROVE_THRESHOLD,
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
        "daemon_interval_minutes": DAEMON_INTERVAL_MINUTES,
        "log_file": LOG_FILE,
        "log_level": LOG_LEVEL,
        "db_path": DB_PATH,
        "safe_mode": SAFE_MODE,
        "kill_switch_path": KILL_SWITCH_PATH,
        "human_approval_required_first_n": HUMAN_APPROVAL_REQUIRED_FIRST_N,
        "min_email_confidence_score": MIN_EMAIL_CONFIDENCE_SCORE,
        "reauth_notification_interval_hours": REAUTH_NOTIFICATION_INTERVAL_HOURS,
    }
