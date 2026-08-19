"""Shared test configuration."""

import os
import sys
import json
import sqlite3
import pytest
from pathlib import Path
from unittest.mock import patch, MagicMock

# Add project root to sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS institutions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    type TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS investigators (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    title TEXT,
    email TEXT,
    department TEXT,
    institution_id INTEGER,
    lab_url TEXT,
    lab_status TEXT DEFAULT 'unknown',
    source TEXT,
    last_checked TEXT,
    keywords TEXT,
    research_summary TEXT,
    score REAL DEFAULT 0,
    profile_url TEXT,
    unique_name_inst TEXT,
    email_verified TEXT,
    h_index INTEGER,
    citation_count INTEGER,
    google_scholar_url TEXT,
    lab_members TEXT,
    lab_projects TEXT,
    specific_positions TEXT,
    research_topics TEXT,
    grant_funding TEXT,
    email_source TEXT,
    FOREIGN KEY (institution_id) REFERENCES institutions(id)
);
CREATE TABLE IF NOT EXISTS publications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    investigator_id INTEGER,
    title TEXT,
    journal TEXT,
    year INTEGER,
    pmid TEXT,
    abstract TEXT,
    authors TEXT,
    mesh_terms TEXT,
    author_keywords TEXT,
    doi TEXT,
    citation_count INTEGER,
    funding_acknowledgments TEXT,
    FOREIGN KEY (investigator_id) REFERENCES investigators(id)
);
CREATE TABLE IF NOT EXISTS pipeline_status (
    investigator_id INTEGER PRIMARY KEY,
    status TEXT DEFAULT 'pending',
    date_contacted TEXT,
    notes TEXT,
    email_draft TEXT,
    followup_count INTEGER DEFAULT 0,
    next_followup_date TEXT,
    replied INTEGER DEFAULT 0,
    followup_sending INTEGER DEFAULT 0,
    FOREIGN KEY (investigator_id) REFERENCES investigators(id)
);
CREATE TABLE IF NOT EXISTS email_drafts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    recipient_type TEXT,
    recipient_id INTEGER,
    recipient_name TEXT,
    recipient_email TEXT,
    draft_text TEXT,
    subject TEXT,
    status TEXT DEFAULT 'draft',
    followup_number INTEGER DEFAULT 0,
    created_date TEXT DEFAULT (datetime('now')),
    sent_date TEXT,
    confidence_score REAL,
    idempotency_key TEXT,
    sent_by TEXT,
    email_source TEXT
);
CREATE TABLE IF NOT EXISTS hospital_programs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    hospital_name TEXT,
    program_name TEXT,
    coordinator_name TEXT,
    coordinator_email TEXT,
    program_url TEXT
);
CREATE TABLE IF NOT EXISTS student_profiles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT,
    email TEXT,
    phone TEXT,
    student_number TEXT,
    skills TEXT,
    tools TEXT,
    projects TEXT,
    experience TEXT,
    gpa REAL,
    top_courses TEXT,
    grade_trend TEXT,
    research_interests TEXT,
    student_narrative TEXT,
    resume_path TEXT,
    transcript_path TEXT,
    created_date TEXT DEFAULT (datetime('now')),
    updated_date TEXT DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS email_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    investigator_id INTEGER,
    event_type TEXT,
    event_date TEXT DEFAULT (datetime('now')),
    email_variant TEXT,
    metadata TEXT,
    FOREIGN KEY (investigator_id) REFERENCES investigators(id)
);
CREATE INDEX IF NOT EXISTS idx_email_events_date ON email_events(event_date);
CREATE INDEX IF NOT EXISTS idx_email_events_type ON email_events(event_type);
CREATE TABLE IF NOT EXISTS ab_tests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    test_name TEXT,
    variant_a_template TEXT,
    variant_b_template TEXT,
    status TEXT DEFAULT 'running',
    a_sent INTEGER DEFAULT 0,
    b_sent INTEGER DEFAULT 0,
    a_replied INTEGER DEFAULT 0,
    b_replied INTEGER DEFAULT 0,
    confidence REAL DEFAULT 0,
    winner TEXT,
    created_date TEXT DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS email_templates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT,
    field TEXT,
    subject_template TEXT,
    body_template TEXT,
    is_active INTEGER DEFAULT 1
);
CREATE TABLE IF NOT EXISTS followup_config (
    id INTEGER PRIMARY KEY DEFAULT 1,
    interval_days INTEGER DEFAULT 7,
    max_followups INTEGER DEFAULT 2,
    auto_send INTEGER DEFAULT 0
);
INSERT OR IGNORE INTO followup_config (id) VALUES (1);
CREATE TABLE IF NOT EXISTS decision_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,
    action TEXT NOT NULL,
    investigator_id INTEGER,
    investigator_name TEXT,
    reason TEXT,
    score REAL,
    email_subject TEXT,
    metadata TEXT,
    created_at TEXT DEFAULT (datetime('now')),
    FOREIGN KEY (investigator_id) REFERENCES investigators(id)
);
CREATE INDEX IF NOT EXISTS idx_decision_log_date ON decision_log(created_at);
CREATE INDEX IF NOT EXISTS idx_decision_log_action ON decision_log(action);
CREATE TABLE IF NOT EXISTS linkedin_targets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    title TEXT,
    company TEXT,
    linkedin_url TEXT UNIQUE,
    email TEXT,
    email_source TEXT,
    summary TEXT,
    job_posting_url TEXT,
    job_title TEXT,
    target_type TEXT,
    match_score REAL,
    status TEXT DEFAULT 'pending',
    contacted_at TEXT,
    replied_at TEXT,
    reply_classification TEXT,
    created_at TEXT DEFAULT (datetime('now'))
);
"""


class _NoCloseConnection:
    """Wrapper around sqlite3.Connection that makes close() a no-op."""

    def __init__(self, conn):
        object.__setattr__(self, "_conn", conn)

    def close(self):
        pass

    def __getattr__(self, name):
        return getattr(object.__getattribute__(self, "_conn"), name)

    def __setattr__(self, name, value):
        setattr(object.__getattribute__(self, "_conn"), name, value)


@pytest.fixture
def db_conn():
    """Create an in-memory SQLite database with full schema."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.executescript(SCHEMA_SQL)
    conn.commit()
    yield conn
    conn.close()


@pytest.fixture
def no_close_conn(db_conn):
    """In-memory connection wrapped so close() is a no-op."""
    return _NoCloseConnection(db_conn)


@pytest.fixture
def mock_db(no_close_conn):
    """Patch database.get_connection to return our in-memory connection."""
    with patch("database.get_connection", return_value=no_close_conn):
        # Also patch modules that import get_connection directly
        patches = []
        for mod_name in [
            "rate_limiter", "followup_scheduler", "learning_loop",
            "ab_testing", "followup_config", "email_templates",
            "orchestrator", "followup_generator", "decision_log",
            "email_discovery", "linkedin_scraper", "scraper.hospital_programs_full",
            "reporter", "auth_manager",
        ]:
            try:
                p = patch(f"{mod_name}.get_connection", return_value=no_close_conn)
                p.start()
                patches.append(p)
            except (ImportError, AttributeError):
                pass
        yield no_close_conn
        for p in patches:
            p.stop()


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
           (name, skills, research_interests, top_courses, projects)
           VALUES (?, ?, ?, ?, ?)""",
        (
            "Rahim Jeelani",
            json.dumps(["Python", "R", "machine learning", "bioinformatics"]),
            json.dumps([{"topic": "computational biology", "confidence": 0.9}]),
            json.dumps([{"course": "CSC108 Python", "grade": "A"}]),
            json.dumps([{"name": "scRNA-seq pipeline"}]),
        ),
    )
    db_conn.commit()
    return cursor.lastrowid
