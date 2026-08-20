import logging
import sqlite3
import os
from datetime import date, datetime
from config import DB_PATH

logger = logging.getLogger(__name__)

def get_connection():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=30000")
    return conn

def _filter_columns(conn, table, kwargs):
    """Return only kwargs whose keys are real columns of `table`, preventing SQL injection via dynamic column names."""
    cols = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    return {k: v for k, v in kwargs.items() if k in cols}

def init_db():
    conn = get_connection()
    cursor = conn.cursor()
    cursor.executescript("""
        CREATE TABLE IF NOT EXISTS institutions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE,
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
            source TEXT DEFAULT 'department',
            last_checked TEXT,
            keywords TEXT,
            research_summary TEXT,
            score REAL DEFAULT 0,
            profile_url TEXT,
            unique_name_inst TEXT UNIQUE,
            FOREIGN KEY (institution_id) REFERENCES institutions(id)
        );
        CREATE TABLE IF NOT EXISTS publications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            investigator_id INTEGER,
            title TEXT,
            journal TEXT,
            year INTEGER,
            pmid TEXT,
            FOREIGN KEY (investigator_id) REFERENCES investigators(id)
        );
        CREATE TABLE IF NOT EXISTS pipeline_status (
            investigator_id INTEGER PRIMARY KEY,
            status TEXT DEFAULT 'pending',
            date_contacted TEXT,
            notes TEXT,
            followup_date TEXT,
            email_draft TEXT,
            FOREIGN KEY (investigator_id) REFERENCES investigators(id)
        );
        CREATE TABLE IF NOT EXISTS hospital_programs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            hospital_name TEXT NOT NULL,
            program_name TEXT,
            coordinator_name TEXT,
            coordinator_email TEXT,
            program_url TEXT,
            notes TEXT
        );
        CREATE TABLE IF NOT EXISTS email_drafts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            recipient_type TEXT,
            recipient_id INTEGER,
            recipient_name TEXT,
            recipient_email TEXT,
            draft_text TEXT,
            status TEXT DEFAULT 'draft',
            created_date TEXT,
            sent_date TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_investigators_email ON investigators(email);
        CREATE INDEX IF NOT EXISTS idx_investigators_name ON investigators(name);
        CREATE INDEX IF NOT EXISTS idx_investigators_lab_status ON investigators(lab_status);
        CREATE INDEX IF NOT EXISTS idx_investigators_source ON investigators(source);
        CREATE INDEX IF NOT EXISTS idx_investigators_score ON investigators(score);
        CREATE INDEX IF NOT EXISTS idx_pipeline_status_status ON pipeline_status(status);
    """)
    _run_migrations(cursor)
    cursor.execute(
        "UPDATE email_drafts SET status = 'draft' WHERE status = 'sending' "
        "AND created_date IS NOT NULL AND created_date < date('now', '-1 day')"
    )
    conn.commit()
    conn.close()

def _run_migrations(cursor):
    """Run schema migrations, tolerating concurrent-process races on ALTER TABLE."""
    for mig in (
        _migrate_investigators, _migrate_pipeline_followup, _migrate_email_drafts,
        _migrate_publications_enhanced, _migrate_investigators_enhanced,
        _init_followup_config, _init_student_profiles, _init_email_events,
        _init_ab_tests, _init_email_templates, _init_decision_log,
        _migrate_decision_log, _migrate_email_drafts_confidence,
        _migrate_investigators_grant_funding, _init_linkedin_targets,
        _migrate_email_drafts_sending_state,
    ):
        try:
            mig(cursor)
        except sqlite3.OperationalError as e:
            if "duplicate column" not in str(e) and "already exists" not in str(e):
                raise
            logger.warning("Migration %s raced with another process (ignored): %s", mig.__name__, e)

def _migrate_investigators(cursor):
    existing = [col[1] for col in cursor.execute("PRAGMA table_info(investigators)").fetchall()]
    for col_name, col_type in [
        ("lab_status", "TEXT DEFAULT 'unknown'"),
        ("source", "TEXT DEFAULT 'department'"),
        ("last_checked", "TEXT"),
        ("email_verified", "TEXT"),
    ]:
        if col_name not in existing:
            cursor.execute(f"ALTER TABLE investigators ADD COLUMN {col_name} {col_type}")


def _migrate_pipeline_followup(cursor):
    existing = [col[1] for col in cursor.execute("PRAGMA table_info(pipeline_status)").fetchall()]
    for col_name, col_type in [
        ("followup_count", "INTEGER DEFAULT 0"),
        ("next_followup_date", "TEXT"),
        ("replied", "INTEGER DEFAULT 0"),
        ("followup_sending", "INTEGER DEFAULT 0"),
    ]:
        if col_name not in existing:
            cursor.execute(f"ALTER TABLE pipeline_status ADD COLUMN {col_name} {col_type}")


def _migrate_email_drafts(cursor):
    existing = [col[1] for col in cursor.execute("PRAGMA table_info(email_drafts)").fetchall()]
    for col_name, col_type in [
        ("followup_number", "INTEGER DEFAULT 0"),
        ("subject", "TEXT DEFAULT 'Research opportunity inquiry'"),
    ]:
        if col_name not in existing:
            cursor.execute(f"ALTER TABLE email_drafts ADD COLUMN {col_name} {col_type}")


def _init_followup_config(cursor):
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS followup_config (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            interval_days INTEGER DEFAULT 7,
            max_followups INTEGER DEFAULT 2,
            auto_send INTEGER DEFAULT 0
        )
    """)
    cursor.execute("INSERT OR IGNORE INTO followup_config (id) VALUES (1)")


def _migrate_publications_enhanced(cursor):
    existing = [col[1] for col in cursor.execute("PRAGMA table_info(publications)").fetchall()]
    for col_name, col_type in [
        ("abstract", "TEXT"),
        ("authors", "TEXT"),
        ("mesh_terms", "TEXT"),
        ("author_keywords", "TEXT"),
        ("doi", "TEXT"),
        ("citation_count", "INTEGER"),
        ("funding_acknowledgments", "TEXT"),
    ]:
        if col_name not in existing:
            cursor.execute(f"ALTER TABLE publications ADD COLUMN {col_name} {col_type}")


def _migrate_investigators_enhanced(cursor):
    existing = [col[1] for col in cursor.execute("PRAGMA table_info(investigators)").fetchall()]
    for col_name, col_type in [
        ("h_index", "INTEGER"),
        ("citation_count", "INTEGER"),
        ("google_scholar_url", "TEXT"),
        ("lab_members", "TEXT"),
        ("lab_projects", "TEXT"),
        ("specific_positions", "TEXT"),
        ("research_topics", "TEXT"),
    ]:
        if col_name not in existing:
            cursor.execute(f"ALTER TABLE investigators ADD COLUMN {col_name} {col_type}")


def _init_student_profiles(cursor):
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS student_profiles (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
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
            created_date TEXT NOT NULL,
            updated_date TEXT NOT NULL
        )
    """)


def _init_email_events(cursor):
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS email_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            investigator_id INTEGER NOT NULL,
            event_type TEXT NOT NULL,
            event_date TEXT NOT NULL,
            email_variant TEXT,
            metadata TEXT,
            FOREIGN KEY (investigator_id) REFERENCES investigators(id)
        )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_email_events_investigator ON email_events(investigator_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_email_events_type ON email_events(event_type)")


def _init_ab_tests(cursor):
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS ab_tests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            test_name TEXT NOT NULL,
            variant_a_template TEXT NOT NULL,
            variant_b_template TEXT NOT NULL,
            status TEXT DEFAULT 'running',
            a_sent INTEGER DEFAULT 0,
            b_sent INTEGER DEFAULT 0,
            a_replied INTEGER DEFAULT 0,
            b_replied INTEGER DEFAULT 0,
            confidence REAL,
            winner TEXT,
            created_date TEXT NOT NULL
        )
    """)


def _init_email_templates(cursor):
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS email_templates (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            field TEXT,
            subject_template TEXT NOT NULL,
            body_template TEXT NOT NULL,
            is_active INTEGER DEFAULT 1,
            created_date TEXT NOT NULL
        )
    """)


def _init_decision_log(cursor):
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS decision_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL,
            investigator_id INTEGER,
            investigator_name TEXT,
            action TEXT NOT NULL,
            reason TEXT NOT NULL,
            score REAL,
            email_subject TEXT,
            metadata TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_decision_log_timestamp ON decision_log(timestamp)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_decision_log_action ON decision_log(action)")


def _migrate_email_drafts_confidence(cursor):
    existing = [col[1] for col in cursor.execute("PRAGMA table_info(email_drafts)").fetchall()]
    if "confidence_score" not in existing:
        cursor.execute("ALTER TABLE email_drafts ADD COLUMN confidence_score REAL")


def _migrate_investigators_grant_funding(cursor):
    existing = [col[1] for col in cursor.execute("PRAGMA table_info(investigators)").fetchall()]
    if "grant_funding" not in existing:
        cursor.execute("ALTER TABLE investigators ADD COLUMN grant_funding TEXT")
    if "email_source" not in existing:
        cursor.execute("ALTER TABLE investigators ADD COLUMN email_source TEXT")


def _init_linkedin_targets(cursor):
    cursor.execute("""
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
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    """)


def _migrate_email_drafts_sending_state(cursor):
    existing = [col[1] for col in cursor.execute("PRAGMA table_info(email_drafts)").fetchall()]
    if "idempotency_key" not in existing:
        cursor.execute("ALTER TABLE email_drafts ADD COLUMN idempotency_key TEXT")
    if "sent_by" not in existing:
        cursor.execute("ALTER TABLE email_drafts ADD COLUMN sent_by TEXT")
    if "email_source" not in existing:
        cursor.execute("ALTER TABLE email_drafts ADD COLUMN email_source TEXT")
    cursor.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS idx_email_drafts_idempotency
        ON email_drafts(idempotency_key)
        WHERE idempotency_key IS NOT NULL
    """)


def _migrate_decision_log(cursor):
    existing = [col[1] for col in cursor.execute("PRAGMA table_info(decision_log)").fetchall()]
    if "investigator_name" not in existing:
        cursor.execute("ALTER TABLE decision_log ADD COLUMN investigator_name TEXT")
    if "email_subject" not in existing:
        cursor.execute("ALTER TABLE decision_log ADD COLUMN email_subject TEXT")


def get_or_create_institution(name, inst_type):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT id FROM institutions WHERE name = ?", (name,))
    row = cursor.fetchone()
    if row:
        inst_id = row["id"]
    else:
        cursor.execute("INSERT INTO institutions (name, type) VALUES (?, ?)", (name, inst_type))
        inst_id = cursor.lastrowid
    conn.commit()
    conn.close()
    return inst_id

def insert_investigator(inv):
    conn = get_connection()
    cursor = conn.cursor()
    unique_key = f"{inv['name']}|{inv['institution_id']}"
    cursor.execute("""
        INSERT OR IGNORE INTO investigators
            (name, title, email, department, institution_id, lab_url,
             lab_status, source, keywords, research_summary,
             score, profile_url, unique_name_inst)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        inv["name"], inv.get("title"), inv.get("email"),
        inv.get("department"), inv["institution_id"],
        inv.get("lab_url"), inv.get("lab_status", "unknown"),
        inv.get("source", "department"), inv.get("keywords"),
        inv.get("research_summary"), inv.get("score", 0),
        inv.get("profile_url"), unique_key
    ))
    inv_id = cursor.lastrowid
    if not inv_id:
        cursor.execute("SELECT id FROM investigators WHERE unique_name_inst = ?", (unique_key,))
        row = cursor.fetchone()
        inv_id = row["id"] if row else None
    conn.commit()
    conn.close()
    return inv_id

def update_investigator(investigator_id, **kwargs):
    conn = get_connection()
    cursor = conn.cursor()
    import json as _json
    kwargs = _filter_columns(conn, "investigators", kwargs)
    fields = []
    params = []
    for key, val in kwargs.items():
        fields.append(f"{key} = ?")
        if isinstance(val, (list, dict)):
            val = _json.dumps(val)
        params.append(val)
    if fields:
        params.append(investigator_id)
        cursor.execute(f"UPDATE investigators SET {', '.join(fields)} WHERE id = ?", params)
    conn.commit()
    conn.close()

def get_unchecked_investigators():
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT i.*, inst.name as institution_name
        FROM investigators i
        JOIN institutions inst ON i.institution_id = inst.id
        WHERE i.lab_status = 'unknown'
        ORDER BY i.score DESC
    """)
    rows = cursor.fetchall()
    conn.close()
    return [dict(r) for r in rows]

def get_investigators_by_source(source):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT i.*, p.status, inst.name as institution_name
        FROM investigators i
        JOIN institutions inst ON i.institution_id = inst.id
        LEFT JOIN pipeline_status p ON i.id = p.investigator_id
        WHERE i.source = ?
        ORDER BY i.score DESC
    """, (source,))
    rows = cursor.fetchall()
    conn.close()
    return [dict(r) for r in rows]

def insert_hospital_program(program):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT OR IGNORE INTO hospital_programs
            (hospital_name, program_name, coordinator_name, coordinator_email, program_url, notes)
        VALUES (?, ?, ?, ?, ?, ?)
    """, (
        program["hospital_name"], program.get("program_name"),
        program.get("coordinator_name"), program.get("coordinator_email"),
        program.get("program_url"), program.get("notes")
    ))
    conn.commit()
    conn.close()

def get_hospital_programs():
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM hospital_programs")
    rows = cursor.fetchall()
    conn.close()
    return [dict(r) for r in rows]

def insert_email_draft(draft):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO email_drafts
            (recipient_type, recipient_id, recipient_name, recipient_email,
             draft_text, status, created_date, subject, followup_number,
             confidence_score, idempotency_key, sent_by, email_source)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        draft["recipient_type"], draft.get("recipient_id"),
        draft["recipient_name"], draft["recipient_email"],
        draft["draft_text"], draft.get("status", "draft"),
        date.today().isoformat(),
        draft.get("subject", "Research opportunity inquiry"),
        draft.get("followup_number", 0),
        draft.get("confidence_score"),
        draft.get("idempotency_key"),
        draft.get("sent_by"),
        draft.get("email_source"),
    ))
    draft_id = cursor.lastrowid
    conn.commit()
    conn.close()
    return draft_id


def claim_draft_for_sending(draft_id, sent_by="pipeline"):
    """Atomically claim a draft for sending. Returns True if claimed, False if already claimed."""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("""
            UPDATE email_drafts
            SET status = 'sending', sent_by = ?
            WHERE id = ? AND status = 'draft'
        """, (sent_by, draft_id))
        conn.commit()
        claimed = cursor.rowcount > 0
        return claimed
    except Exception:
        logger.exception("claim_draft_for_sending failed for draft %s", draft_id)
        conn.rollback()
        return False
    finally:
        conn.close()


def mark_draft_sent(draft_id):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        UPDATE email_drafts SET status = 'sent', sent_date = ?
        WHERE id = ? AND status = 'sending'
    """, (date.today().isoformat(), draft_id))
    affected = cursor.rowcount
    conn.commit()
    conn.close()
    return affected > 0


def mark_draft_failed(draft_id):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        UPDATE email_drafts SET status = 'failed'
        WHERE id = ? AND status = 'sending'
    """, (draft_id,))
    conn.commit()
    conn.close()


def has_idempotency_key(key):
    if not key:
        return False
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT 1 FROM email_drafts WHERE idempotency_key = ?", (key,))
    exists = cursor.fetchone() is not None
    conn.close()
    return exists

def has_existing_draft(investigator_id):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT 1 FROM email_drafts WHERE recipient_id = ? AND status IN ('draft', 'sent')",
        (investigator_id,)
    )
    exists = cursor.fetchone() is not None
    conn.close()
    return exists

def get_email_drafts(status=None):
    conn = get_connection()
    cursor = conn.cursor()
    query = "SELECT * FROM email_drafts"
    params = []
    if status:
        query += " WHERE status = ?"
        params.append(status)
    query += " ORDER BY created_date DESC"
    cursor.execute(query, params)
    rows = cursor.fetchall()
    conn.close()
    return [dict(r) for r in rows]

def insert_publications(investigator_id, pubs):
    if not pubs:
        return
    conn = get_connection()
    cursor = conn.cursor()
    import json as _json
    for pub in pubs:
        authors = pub.get("authors", [])
        if isinstance(authors, list):
            authors = _json.dumps(authors)
        mesh_terms = pub.get("mesh_terms", [])
        if isinstance(mesh_terms, list):
            mesh_terms = _json.dumps(mesh_terms)
        author_keywords = pub.get("author_keywords", [])
        if isinstance(author_keywords, list):
            author_keywords = _json.dumps(author_keywords)
        cursor.execute("""
            INSERT OR IGNORE INTO publications
                (investigator_id, title, journal, year, pmid, abstract, authors, mesh_terms, author_keywords, doi, citation_count, funding_acknowledgments)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            investigator_id, pub.get("title"), pub.get("journal"),
            pub.get("year"), pub.get("pmid"), pub.get("abstract", ""),
            authors, mesh_terms, author_keywords,
            pub.get("doi", ""), pub.get("citation_count"),
            _json.dumps(pub.get("funding_acknowledgments", [])),
        ))
    conn.commit()
    conn.close()

def init_pipeline_status(investigator_id):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT OR IGNORE INTO pipeline_status (investigator_id, status)
        VALUES (?, 'pending')
    """, (investigator_id,))
    conn.commit()
    conn.close()

def get_investigators(status=None, institution_id=None, search=None, lab_status=None, source=None, sort_by="score"):
    conn = get_connection()
    cursor = conn.cursor()
    query = """
        SELECT i.*, p.status, p.date_contacted, p.notes, p.email_draft,
               inst.name as institution_name, inst.type as institution_type
        FROM investigators i
        JOIN institutions inst ON i.institution_id = inst.id
        LEFT JOIN pipeline_status p ON i.id = p.investigator_id
        WHERE 1=1
    """
    params = []
    if status:
        query += " AND (p.status = ? OR p.status IS NULL AND ? = 'pending')"
        params.extend([status, status])
    if institution_id:
        query += " AND i.institution_id = ?"
        params.append(institution_id)
    if lab_status:
        query += " AND i.lab_status = ?"
        params.append(lab_status)
    if source:
        query += " AND i.source = ?"
        params.append(source)
    if search:
        query += " AND (i.name LIKE ? OR i.keywords LIKE ? OR i.department LIKE ?)"
        params.extend([f"%{search}%", f"%{search}%", f"%{search}%"])
    ALLOWED_SORT = {"score", "name", "id", "lab_status"}
    sort_col = sort_by if sort_by in ALLOWED_SORT else "score"
    query += f" ORDER BY i.{sort_col} DESC"
    cursor.execute(query, params)
    rows = cursor.fetchall()
    conn.close()
    return [dict(r) for r in rows]

def get_investigator(investigator_id):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT i.*, p.status, p.date_contacted, p.notes, p.email_draft,
               inst.name as institution_name, inst.type as institution_type
        FROM investigators i
        JOIN institutions inst ON i.institution_id = inst.id
        LEFT JOIN pipeline_status p ON i.id = p.investigator_id
        WHERE i.id = ?
    """, (investigator_id,))
    row = cursor.fetchone()
    conn.close()
    return dict(row) if row else None

def get_publications(investigator_id):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM publications WHERE investigator_id = ? ORDER BY year DESC", (investigator_id,))
    rows = cursor.fetchall()
    conn.close()
    return [dict(r) for r in rows]

def update_pipeline_status(investigator_id, status, notes=None, date_contacted=None, email_draft=None):
    conn = get_connection()
    cursor = conn.cursor()
    fields = ["status = ?"]
    params = [status]
    if notes is not None:
        fields.append("notes = ?")
        params.append(notes)
    if date_contacted is not None:
        fields.append("date_contacted = ?")
        params.append(date_contacted)
    if email_draft is not None:
        fields.append("email_draft = ?")
        params.append(email_draft)
    params.append(investigator_id)
    cursor.execute(f"UPDATE pipeline_status SET {', '.join(fields)} WHERE investigator_id = ?", params)
    conn.commit()
    conn.close()

def get_pipeline_summary():
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT p.status, COUNT(*) as count
        FROM pipeline_status p
        GROUP BY p.status
    """)
    rows = cursor.fetchall()
    conn.close()
    return {r["status"]: r["count"] for r in rows}

def get_institution_counts():
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT inst.name, COUNT(i.id) as count
        FROM institutions inst
        LEFT JOIN investigators i ON inst.id = i.institution_id
        GROUP BY inst.id
    """)
    rows = cursor.fetchall()
    conn.close()
    return [dict(r) for r in rows]

def get_lab_status_summary():
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT lab_status, COUNT(*) as count
        FROM investigators
        GROUP BY lab_status
    """)
    rows = cursor.fetchall()
    conn.close()
    return {r["lab_status"]: r["count"] for r in rows}

def get_source_summary():
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT source, COUNT(*) as count
        FROM investigators
        GROUP BY source
    """)
    rows = cursor.fetchall()
    conn.close()
    return {r["source"]: r["count"] for r in rows}

def mark_contacted_by_email(email):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        UPDATE pipeline_status
        SET status = 'contacted', date_contacted = date('now')
        WHERE investigator_id IN (
            SELECT id FROM investigators WHERE email = ?
        )
    """, (email,))
    affected = cursor.rowcount
    conn.commit()
    conn.close()
    return affected

def update_email_draft(draft_id, status=None, sent_date=None):
    conn = get_connection()
    cursor = conn.cursor()
    fields = []
    params = []
    if status:
        fields.append("status = ?")
        params.append(status)
    if sent_date:
        fields.append("sent_date = ?")
        params.append(sent_date)
    if not fields:
        conn.close()
        return
    params.append(draft_id)
    cursor.execute(f"UPDATE email_drafts SET {', '.join(fields)} WHERE id = ?", params)
    conn.commit()
    conn.close()


def increment_followup_count(investigator_id):
    """Atomically increment followup_count. Returns new count."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        UPDATE pipeline_status
        SET followup_count = followup_count + 1
        WHERE investigator_id = ?
    """, (investigator_id,))
    if cursor.rowcount == 0:
        cursor.execute("""
            INSERT INTO pipeline_status (investigator_id, status, followup_count)
            VALUES (?, 'contacted', 1)
        """, (investigator_id,))
    conn.commit()
    cursor.execute("SELECT followup_count FROM pipeline_status WHERE investigator_id = ?",
                   (investigator_id,))
    row = cursor.fetchone()
    count = (row["followup_count"] or 0) if row else 0
    conn.close()
    return count


def set_pipeline_sending(investigator_id):
    """Set pipeline status to 'sending' to prevent concurrent operations."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        UPDATE pipeline_status
        SET status = 'sending'
        WHERE investigator_id = ? AND status NOT IN ('replied', 'rejected', 'sending')
    """, (investigator_id,))
    affected = cursor.rowcount
    conn.commit()
    conn.close()
    return affected > 0

def count_email_drafts(status=None):
    conn = get_connection()
    cursor = conn.cursor()
    query = "SELECT COUNT(*) FROM email_drafts"
    params = []
    if status:
        query += " WHERE status = ?"
        params.append(status)
    cursor.execute(query, params)
    count = cursor.fetchone()[0]
    conn.close()
    return count

def reset_pipeline():
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM email_drafts")
    cursor.execute("DELETE FROM hospital_programs")
    cursor.execute("DELETE FROM pipeline_status")
    cursor.execute("DELETE FROM publications")
    cursor.execute("DELETE FROM investigators")
    cursor.execute("DELETE FROM institutions")
    conn.commit()
    conn.close()

def clear_email_drafts():
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM email_drafts")
    cursor.execute("UPDATE pipeline_status SET email_draft = NULL WHERE email_draft IS NOT NULL")
    conn.commit()
    conn.close()


def insert_student_profile(profile):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO student_profiles
            (name, email, phone, student_number, skills, tools, projects,
             experience, gpa, top_courses, grade_trend, research_interests,
             student_narrative, resume_path, transcript_path, created_date, updated_date)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        profile["name"], profile.get("email"), profile.get("phone"),
        profile.get("student_number"), profile.get("skills"),
        profile.get("tools"), profile.get("projects"),
        profile.get("experience"), profile.get("gpa"),
        profile.get("top_courses"), profile.get("grade_trend"),
        profile.get("research_interests"), profile.get("student_narrative"),
        profile.get("resume_path"), profile.get("transcript_path"),
        date.today().isoformat(), date.today().isoformat()
    ))
    profile_id = cursor.lastrowid
    conn.commit()
    conn.close()
    return profile_id


def get_student_profile(profile_id):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM student_profiles WHERE id = ?", (profile_id,))
    row = cursor.fetchone()
    conn.close()
    return dict(row) if row else None


def update_student_profile(profile_id, **kwargs):
    conn = get_connection()
    cursor = conn.cursor()
    kwargs = _filter_columns(conn, "student_profiles", kwargs)
    fields = []
    params = []
    for key, val in kwargs.items():
        fields.append(f"{key} = ?")
        params.append(val)
    fields.append("updated_date = ?")
    params.append(date.today().isoformat())
    if fields:
        params.append(profile_id)
        cursor.execute(f"UPDATE student_profiles SET {', '.join(fields)} WHERE id = ?", params)
    conn.commit()
    conn.close()


def log_email_event(investigator_id, event_type, email_variant=None, metadata=None):
    import json
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO email_events (investigator_id, event_type, event_date, email_variant, metadata)
        VALUES (?, ?, ?, ?, ?)
    """, (
        investigator_id, event_type, datetime.now().isoformat(),
        email_variant, json.dumps(metadata) if metadata else None
    ))
    event_id = cursor.lastrowid
    conn.commit()
    conn.close()
    return event_id


def get_email_events(investigator_id=None, event_type=None, limit=100):
    conn = get_connection()
    cursor = conn.cursor()
    query = "SELECT * FROM email_events WHERE 1=1"
    params = []
    if investigator_id:
        query += " AND investigator_id = ?"
        params.append(investigator_id)
    if event_type:
        query += " AND event_type = ?"
        params.append(event_type)
    query += " ORDER BY event_date DESC, id DESC LIMIT ?"
    params.append(limit)
    cursor.execute(query, params)
    rows = cursor.fetchall()
    conn.close()
    return [dict(r) for r in rows]


def create_ab_test(test_name, variant_a_template, variant_b_template):
    from datetime import datetime
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO ab_tests (test_name, variant_a_template, variant_b_template, created_date)
        VALUES (?, ?, ?, ?)
    """, (test_name, variant_a_template, variant_b_template, datetime.now().isoformat()))
    test_id = cursor.lastrowid
    conn.commit()
    conn.close()
    return test_id


def get_ab_test(test_id):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM ab_tests WHERE id = ?", (test_id,))
    row = cursor.fetchone()
    conn.close()
    return dict(row) if row else None


def get_running_ab_tests():
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM ab_tests WHERE status = 'running'")
    rows = cursor.fetchall()
    conn.close()
    return [dict(r) for r in rows]


def update_ab_test(test_id, **kwargs):
    conn = get_connection()
    cursor = conn.cursor()
    kwargs = _filter_columns(conn, "ab_tests", kwargs)
    fields = []
    params = []
    for key, val in kwargs.items():
        fields.append(f"{key} = ?")
        params.append(val)
    if fields:
        params.append(test_id)
        cursor.execute(f"UPDATE ab_tests SET {', '.join(fields)} WHERE id = ?", params)
    conn.commit()
    conn.close()


def insert_email_template(template):
    from datetime import datetime
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO email_templates (name, field, subject_template, body_template, is_active, created_date)
        VALUES (?, ?, ?, ?, ?, ?)
    """, (
        template["name"], template.get("field"),
        template["subject_template"], template["body_template"],
        template.get("is_active", 1), datetime.now().isoformat()
    ))
    template_id = cursor.lastrowid
    conn.commit()
    conn.close()
    return template_id


def get_email_templates(field=None, active_only=True):
    conn = get_connection()
    cursor = conn.cursor()
    query = "SELECT * FROM email_templates WHERE 1=1"
    params = []
    if active_only:
        query += " AND is_active = 1"
    if field:
        query += " AND (field = ? OR field IS NULL)"
        params.append(field)
    cursor.execute(query, params)
    rows = cursor.fetchall()
    conn.close()
    return [dict(r) for r in rows]


def increment_ab_test_field(test_id, field_name):
    conn = get_connection()
    cursor = conn.cursor()
    allowed = {"a_sent", "b_sent", "a_replied", "b_replied"}
    if field_name in allowed:
        cursor.execute(f"UPDATE ab_tests SET {field_name} = {field_name} + 1 WHERE id = ?", (test_id,))
    conn.commit()
    conn.close()
