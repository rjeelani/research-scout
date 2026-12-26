"""Shared test setup: the app's real schema in a temporary database, and no way to reach the network."""
import json
import socket
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


@pytest.fixture(autouse=True)
def isolated_app(tmp_path, monkeypatch):
    """No test can touch the user's database, settings, mailbox or browser."""
    import _browser_send
    import auth_manager
    import config
    import database
    import gmail_sender
    import ollama_client

    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "test.db"))
    for name, value in {
        "DATA_DIR": str(tmp_path), "KILL_SWITCH_PATH": str(tmp_path / "kill_switch"), "CONFIG_ERROR": "", "DEMO": False,
        "CONTACT_NAME": "Test Student", "CONTACT_EMAIL": "student@example.com", "SENDER_EMAIL": "student@example.com",
        "TEST_EMAIL": "", "DRY_RUN": True, "TEST_MODE": False, "SAFE_MODE": True, "EMAIL_TRANSPORT": "gmail",
        "RESUME_PATH": str(tmp_path / "Resume.pdf"), "TRANSCRIPT_PATH": str(tmp_path / "Transcript.pdf"),
        "SEND_WINDOW_ENABLED": False, "ATTACH_TRANSCRIPT": False, "CONFIG_PATH": str(tmp_path / "config.json"), "_config": {}, "_loaded_version": None,
        "STUDENT_YEAR": "", "STUDENT_MAJOR": "", "STUDENT_PROGRAM": "", "STUDENT_SKILLS": "", "STUDENT_ABOUT": "",
        "CONTACT_FIRST_NAME": "Test", "MAX_EMAILS_PER_DAY": 20, "MAX_EMAILS_PER_HOUR": 5,
        "GMAIL_CREDENTIALS_PATH": str(tmp_path / "gmail_credentials.json"),
    }.items():
        monkeypatch.setattr(config, name, value)
    monkeypatch.setattr(auth_manager, "REAUTH_FLAG", str(tmp_path / "reauth_needed.txt"))
    monkeypatch.setattr(ollama_client, "is_available", lambda: False)
    monkeypatch.setattr(gmail_sender, "_load_token", lambda: None)
    monkeypatch.setattr(gmail_sender, "_creds", None)
    monkeypatch.setattr(gmail_sender, "_service", None)

    def no_browser(*args, **kwargs):
        raise AssertionError("a test tried to open a browser")
    monkeypatch.setattr(_browser_send, "_get_driver", no_browser)

    real_connect = socket.socket.connect

    def local_only(self, address):
        if isinstance(address, tuple) and address[0] not in ("127.0.0.1", "::1", "localhost"):
            raise OSError(f"tests may not use the network: {address}")
        return real_connect(self, address)
    monkeypatch.setattr(socket.socket, "connect", local_only)

    database.init_db()


@pytest.fixture
def db_conn():
    from database import get_connection
    conn = get_connection()
    yield conn
    conn.close()


@pytest.fixture
def mock_db(db_conn):
    """Kept for older tests: a connection to the temporary database."""
    return db_conn


@pytest.fixture
def outbox(monkeypatch):
    """Turn sending on, but collect emails in a list. Set outbox.result to change what the transport reports."""
    import config
    import email_sender
    from delivery import Delivery

    class Outbox(list):
        result = None

    sent = Outbox()

    def deliver(to, subject, body, attachments=None, thread_id=None):
        sent.append({"to": to, "subject": subject, "body": body, "attachments": attachments, "thread_id": thread_id})
        return sent.result or Delivery("sent", "ok", f"m{len(sent)}", f"t{len(sent)}")

    monkeypatch.setattr(email_sender, "deliver", deliver)
    monkeypatch.setattr(config, "DRY_RUN", False)
    return sent


@pytest.fixture
def make_pi():
    """Create a PI, by default one that is ready to be emailed."""
    from database import get_investigator, get_or_create_institution, init_pipeline_status, insert_investigator, update_investigator

    def make(name="Jane Smith", email="jane.smith@utoronto.ca", **extra):
        inv_id = insert_investigator({
            "name": name, "email": email, "title": "Professor", "department": "Biology",
            "institution_id": get_or_create_institution("UTSC", "uoft_utsc"), "keywords": "genomics", "score": 80,
            "source": "department", "lab_status": "unknown", **extra})
        init_pipeline_status(inv_id)
        update_investigator(inv_id, email_verified="exact")
        return get_investigator(inv_id)
    return make


@pytest.fixture
def sample_institution(db_conn):
    """Insert a sample institution and return its ID."""
    cursor = db_conn.cursor()
    cursor.execute("INSERT INTO institutions (name, type) VALUES (?, ?)", ("UTSC", "uoft_utsc"))
    db_conn.commit()
    return cursor.lastrowid


@pytest.fixture
def sample_investigator(db_conn, sample_institution):
    """Insert a sample investigator and return its ID."""
    cursor = db_conn.cursor()
    cursor.execute(
        """INSERT INTO investigators
           (name, title, email, department, institution_id, lab_status, score, keywords, research_summary)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            "Jane Smith",
            "Assistant Professor",
            "jane.smith@utoronto.ca",
            "Computer Science",
            sample_institution,
            "accepting",
            85.0,
            "bioinformatics, machine learning, genomics",
            "Research focuses on computational biology and single-cell RNA-seq analysis",
        ),
    )
    db_conn.commit()
    return cursor.lastrowid


@pytest.fixture
def sample_student_profile(db_conn):
    """Insert a sample student profile and return its ID."""
    cursor = db_conn.cursor()
    cursor.execute(
        """INSERT INTO student_profiles
           (name, skills, research_interests, top_courses, projects, created_date, updated_date)
           VALUES (?, ?, ?, ?, ?, '2026-01-01', '2026-01-01')""",
        (
            "Test Student",
            json.dumps(["Python", "R", "machine learning", "bioinformatics"]),
            json.dumps([{"topic": "computational biology", "confidence": 0.9}]),
            json.dumps([{"course": "CSC108 Python", "grade": "A"}]),
            json.dumps([{"name": "scRNA-seq pipeline"}]),
        ),
    )
    db_conn.commit()
    return cursor.lastrowid
