import logging
import sqlite3
import os
from datetime import date, datetime, timedelta
import config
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
    # A send that never finished may still have gone out. Ask a person; never resend it.
    cutoff = (datetime.now() - timedelta(hours=1)).isoformat()
    cursor.execute(
        "UPDATE email_drafts SET status = 'needs_review' WHERE status = 'sending' "
        "AND (claimed_at IS NULL OR claimed_at < ?)", (cutoff,))
    # Older versions could leave a PI stuck in 'sending' after a failed send.
    cursor.execute("""
        UPDATE pipeline_status SET status = CASE WHEN date_contacted IS NULL THEN 'pending' ELSE 'contacted' END
        WHERE status = 'sending'
    """)
    conn.commit()
    conn.close()

def _run_migrations(cursor):
    """Run schema migrations, tolerating concurrent-process races on ALTER TABLE."""
    for mig in (
        _migrate_investigators, _migrate_pipeline_followup, _migrate_email_drafts,
        _migrate_publications_enhanced, _migrate_investigators_enhanced,
        _init_already_emailed, _init_followup_config, _init_student_profiles, _init_email_events,
        _init_decision_log,
        _migrate_decision_log, _migrate_email_drafts_confidence,
        _migrate_investigators_grant_funding, _migrate_email_drafts_sending_state, _migrate_delivery_tracking,
        _migrate_enrichment_checks, _migrate_unique_publications,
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


def _init_already_emailed(cursor):
    cursor.execute("CREATE TABLE IF NOT EXISTS already_emailed (entry TEXT PRIMARY KEY, added TEXT)")


def _init_followup_config(cursor):
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS followup_config (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            interval_days INTEGER DEFAULT 7,
            max_followups INTEGER DEFAULT 2,
            auto_send INTEGER DEFAULT 0
        )
    """)
    cursor.execute(
        "INSERT OR IGNORE INTO followup_config (id, interval_days, max_followups) VALUES (1, ?, ?)",
        (config.FOLLOWUP_INTERVAL_DAYS, config.FOLLOWUP_MAX))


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
        ("affiliation", "TEXT"),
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


def _add_columns(cursor, table, columns):
    existing = {col[1] for col in cursor.execute(f"PRAGMA table_info({table})").fetchall()}
    for name, col_type in columns:
        if name not in existing:
            cursor.execute(f"ALTER TABLE {table} ADD COLUMN {name} {col_type}")


def _migrate_delivery_tracking(cursor):
    _add_columns(cursor, "email_drafts", [
        ("claimed_at", "TEXT"), ("message_id", "TEXT"), ("thread_id", "TEXT"), ("last_error", "TEXT"),
    ])
    cursor.execute("CREATE TABLE IF NOT EXISTS processed_messages (message_id TEXT PRIMARY KEY, processed_at TEXT NOT NULL)")


def _migrate_enrichment_checks(cursor):
    _add_columns(cursor, "investigators", [
        ("pubmed_checked", "TEXT"), ("profile_checked", "TEXT"), ("email_checked", "TEXT"),
    ])


def _migrate_unique_publications(cursor):
    """INSERT OR IGNORE needs a unique index to ignore anything."""
    if cursor.execute("SELECT 1 FROM sqlite_master WHERE name = 'idx_publications_unique'").fetchone():
        return
    cursor.execute("""
        DELETE FROM publications WHERE pmid IS NOT NULL AND pmid != '' AND id NOT IN (
            SELECT MIN(id) FROM publications GROUP BY investigator_id, pmid)
    """)
    cursor.execute("""
        CREATE UNIQUE INDEX idx_publications_unique ON publications(investigator_id, pmid)
        WHERE pmid IS NOT NULL AND pmid != ''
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
             score, profile_url, unique_name_inst, email_source, email_verified)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        inv["name"], inv.get("title"), inv.get("email"),
        inv.get("department"), inv["institution_id"],
        inv.get("lab_url"), inv.get("lab_status", "unknown"),
        inv.get("source", "department"), inv.get("keywords"),
        inv.get("research_summary"), inv.get("score", 0),
        inv.get("profile_url"), unique_key,
        inv.get("email_source") or ("directory" if inv.get("email") else None),
        inv.get("email_verified"),
    ))
    inv_id = cursor.lastrowid if cursor.rowcount else None
    if not inv_id:
        cursor.execute("SELECT id FROM investigators WHERE unique_name_inst = ?", (unique_key,))
        row = cursor.fetchone()
        inv_id = row["id"] if row else None
        # Seen before: fill gaps, but keep what enrichment or the user already found.
        cursor.execute("""
            UPDATE investigators SET
                email_source = CASE WHEN COALESCE(email, '') = '' AND ? != '' THEN 'directory' ELSE email_source END,
                email_verified = CASE WHEN COALESCE(email, '') = '' THEN ? ELSE email_verified END,
                email = COALESCE(NULLIF(email, ''), ?),
                title = COALESCE(NULLIF(title, ''), ?),
                profile_url = COALESCE(NULLIF(profile_url, ''), ?),
                lab_status = CASE WHEN ? != 'unknown' THEN ? ELSE lab_status END
            WHERE id = ?
        """, (inv.get("email") or "", inv.get("email_verified"), inv.get("email"), inv.get("title"),
              inv.get("profile_url"), inv.get("lab_status", "unknown"), inv.get("lab_status", "unknown"), inv_id))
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
    """Atomically claim a draft. Returns True only for the one caller that got it."""
    conn = get_connection()
    try:
        cursor = conn.execute("""
            UPDATE email_drafts SET status = 'sending', sent_by = ?, claimed_at = ?, last_error = NULL
            WHERE id = ? AND status = 'draft'
        """, (sent_by, datetime.now().isoformat(), draft_id))
        conn.commit()
        return cursor.rowcount > 0
    finally:
        conn.close()


def release_draft(draft_id, status, error=None):
    """Move a claimed draft out of 'sending' when it was not recorded as sent."""
    if status not in ("draft", "failed", "needs_review"):
        raise ValueError(f"Cannot release a draft to {status!r}")
    conn = get_connection()
    try:
        conn.execute("UPDATE email_drafts SET status = ?, last_error = ? WHERE id = ? AND status = 'sending'",
                     (status, error, draft_id))
        conn.commit()
    finally:
        conn.close()


def get_email_draft(draft_id):
    conn = get_connection()
    try:
        row = conn.execute("SELECT * FROM email_drafts WHERE id = ?", (draft_id,)).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def save_draft(investigator, subject, body, confidence=None, sent_by="pipeline", followup_number=0):
    """Create or refresh the one draft a PI has for this step.

    Returns the draft id, or None when that step was already sent, is being
    sent, or needs a person to check whether it went out.
    """
    inv_id = investigator["id"]
    key = f"fu_{inv_id}_{followup_number}" if followup_number else f"inv_{inv_id}"
    conn = get_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        rows = conn.execute(
            "SELECT id, status FROM email_drafts WHERE recipient_id = ? AND COALESCE(followup_number, 0) = ? "
            "AND status NOT IN ('discarded', 'bounced') ORDER BY id DESC", (inv_id, followup_number)).fetchall()
        if any(r["status"] in ("sent", "sending", "needs_review") for r in rows):
            conn.rollback()
            return None
        email_source = investigator.get("email_source")
        if rows:
            draft_id = rows[0]["id"]
            conn.execute("""
                UPDATE email_drafts SET subject = ?, draft_text = ?, confidence_score = ?, recipient_email = ?,
                       recipient_name = ?, email_source = ?, sent_by = ?, status = 'draft', last_error = NULL
                WHERE id = ?
            """, (subject, body, confidence, investigator.get("email"), investigator.get("name"),
                  email_source, sent_by, draft_id))
        else:
            draft_id = conn.execute("""
                INSERT INTO email_drafts (recipient_type, recipient_id, recipient_name, recipient_email, draft_text,
                    status, created_date, subject, followup_number, confidence_score, idempotency_key, sent_by, email_source)
                VALUES ('investigator', ?, ?, ?, ?, 'draft', ?, ?, ?, ?, ?, ?, ?)
            """, (inv_id, investigator.get("name"), investigator.get("email"), body, date.today().isoformat(),
                  subject, followup_number, confidence, key, sent_by, email_source)).lastrowid
        conn.commit()
        return draft_id
    finally:
        conn.close()


def mark_bounced(investigator_id, thread_id="", draft_id=None):
    """Record that the last email never arrived.

    A first email that bounced reached nobody, so the person counts as not yet emailed and can be written to
    at another address. Returns the bounced draft's id, or None when it was a follow-up or nothing matches.
    """
    conn = get_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("UPDATE pipeline_status SET next_followup_date = NULL WHERE investigator_id = ?", (investigator_id,))
        row = conn.execute("""
            SELECT id, COALESCE(followup_number, 0) AS number FROM email_drafts WHERE recipient_id = ? AND status = 'sent'
            AND (? = '' OR thread_id = ?) AND (? IS NULL OR id = ?) ORDER BY id DESC LIMIT 1
        """, (investigator_id, thread_id or "", thread_id or "", draft_id, draft_id)).fetchone()
        replied = conn.execute("SELECT 1 FROM pipeline_status WHERE investigator_id = ? AND (replied = 1 OR status = 'replied')",
                               (investigator_id,)).fetchone()
        first_email = bool(row) and not row["number"] and not replied
        if first_email:
            conn.execute("UPDATE email_drafts SET status = 'bounced', idempotency_key = NULL, last_error = ? WHERE id = ?",
                         ("The email bounced, so nobody received it.", row["id"]))
            conn.execute("UPDATE pipeline_status SET status = 'approved', date_contacted = NULL, followup_count = 0, notes = ? "
                         "WHERE investigator_id = ?", ("The email bounced. Find another address.", investigator_id))
        conn.commit()
        return row["id"] if first_email else None
    finally:
        conn.close()


def edit_draft(draft_id, subject, body):
    """Save edits to a draft that has not been sent. Returns True if it was still editable."""
    conn = get_connection()
    try:
        cur = conn.execute("UPDATE email_drafts SET subject = ?, draft_text = ? WHERE id = ? AND status = 'draft'",
                           (subject, body, draft_id))
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def retry_draft(draft_id):
    """Put a draft that definitely failed back in the queue."""
    conn = get_connection()
    try:
        cur = conn.execute("UPDATE email_drafts SET status = 'draft', last_error = NULL WHERE id = ? AND status = 'failed'",
                           (draft_id,))
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def resolve_needs_review(draft_id):
    """The user checked and the email did NOT go out, so allow sending it."""
    conn = get_connection()
    try:
        cur = conn.execute("UPDATE email_drafts SET status = 'draft', last_error = NULL WHERE id = ? AND status = 'needs_review'",
                           (draft_id,))
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def discard_draft(draft_id):
    conn = get_connection()
    try:
        cur = conn.execute("UPDATE email_drafts SET status = 'discarded', idempotency_key = NULL "
                           "WHERE id = ? AND status IN ('draft', 'failed')", (draft_id,))
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def has_existing_draft(investigator_id):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT 1 FROM email_drafts WHERE recipient_id = ? AND COALESCE(followup_number, 0) = 0 AND status != 'discarded'",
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
        if pub.get("affiliation") and pub.get("pmid"):  # also fills it in on papers stored earlier
            cursor.execute("UPDATE publications SET affiliation = ? WHERE investigator_id = ? AND pmid = ?",
                           (pub["affiliation"], investigator_id, pub["pmid"]))
    conn.commit()
    conn.close()

def remove_other_peoples_papers():
    """Drop stored papers whose authors do not include the person they are filed under, and fix years dated ahead."""
    import json as _json
    from scraper.base import is_author
    conn = get_connection()
    try:
        rows = conn.execute("SELECT p.id, p.authors, i.name FROM publications p JOIN investigators i ON i.id = p.investigator_id").fetchall()
        wrong = []
        for row in rows:
            try:
                authors = _json.loads(row["authors"] or "[]")
            except ValueError:
                continue
            if isinstance(authors, list) and authors and not any(is_author(str(a), row["name"]) for a in authors):
                wrong.append((row["id"],))
        conn.executemany("DELETE FROM publications WHERE id = ?", wrong)
        conn.execute("UPDATE publications SET year = ? WHERE year > ?", (date.today().year, date.today().year))
        conn.commit()
        return len(wrong)
    finally:
        conn.close()


def init_pipeline_status(investigator_id):
    conn = get_connection()
    conn.execute("INSERT OR IGNORE INTO pipeline_status (investigator_id, status) VALUES (?, 'pending')",
                 (investigator_id,))
    conn.commit()
    conn.close()


def get_investigators(status=None, institution_id=None, search=None, lab_status=None, source=None, sort_by="score"):
    conn = get_connection()
    cursor = conn.cursor()
    query = """
        SELECT i.*, p.status, p.date_contacted, p.replied, p.notes, p.email_draft,
               inst.name as institution_name, inst.type as institution_type
        FROM investigators i
        JOIN institutions inst ON i.institution_id = inst.id
        LEFT JOIN pipeline_status p ON i.id = p.investigator_id
        WHERE 1=1
    """
    params = []
    if status:
        query += " AND (p.status = ? OR (p.status IS NULL AND ? = 'pending'))"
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

def get_publications_by_investigator():
    """Every paper, grouped by investigator id, in one query."""
    conn = get_connection()
    try:
        grouped = {}
        for row in conn.execute("SELECT * FROM publications ORDER BY year DESC"):
            grouped.setdefault(row["investigator_id"], []).append(dict(row))
        return grouped
    finally:
        conn.close()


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
    cursor.execute("INSERT OR IGNORE INTO pipeline_status (investigator_id, status) VALUES (?, 'pending')",
                   (investigator_id,))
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

def mark_contacted_by_email(email, notes=None):
    """Record that a PI was already emailed outside the app. Returns how many PIs changed."""
    conn = get_connection()
    try:
        ids = [r["id"] for r in conn.execute("SELECT id FROM investigators WHERE LOWER(email) = LOWER(?)", (email,))]
        changed = 0
        for inv_id in ids:
            conn.execute("INSERT OR IGNORE INTO pipeline_status (investigator_id, status) VALUES (?, 'pending')", (inv_id,))
            changed += conn.execute("""
                UPDATE pipeline_status SET status = 'contacted', date_contacted = COALESCE(date_contacted, ?),
                       notes = COALESCE(?, notes)
                WHERE investigator_id = ? AND status NOT IN ('contacted', 'replied', 'rejected')
            """, (date.today().isoformat(), notes, inv_id)).rowcount
        conn.commit()
        return changed
    finally:
        conn.close()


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

def clear_email_drafts():
    """Delete unsent drafts only. Sent history is what prevents emailing someone twice."""
    conn = get_connection()
    cur = conn.execute("DELETE FROM email_drafts WHERE status IN ('draft', 'failed', 'discarded')")
    conn.commit()
    conn.close()
    return cur.rowcount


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


def get_latest_student_profile():
    conn = get_connection()
    row = conn.execute("SELECT * FROM student_profiles ORDER BY id DESC LIMIT 1").fetchone()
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
