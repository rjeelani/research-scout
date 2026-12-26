from datetime import date, datetime, timedelta
from database import get_connection


def _as_date(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(value)


def schedule_initial_followup(investigator_id, date_sent, interval_days=7, max_followups=2):
    next_date = (_as_date(date_sent) + timedelta(days=interval_days)).isoformat()
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO pipeline_status (investigator_id, status, followup_count, next_followup_date, replied)
        VALUES (?, 'contacted', 0, ?, 0)
        ON CONFLICT(investigator_id) DO UPDATE SET
            followup_count = 0,
            next_followup_date = excluded.next_followup_date,
            replied = 0
    """, (investigator_id, next_date))
    conn.commit()
    conn.close()


def get_due_followups():
    """PIs whose next follow-up date has arrived and who have not replied."""
    conn = get_connection()
    rows = conn.execute("""
        SELECT i.id, i.name, i.email, i.department, i.institution_id,
               i.keywords, i.research_summary, i.title,
               p.date_contacted, p.followup_count, p.next_followup_date, p.replied,
               inst.name as institution_name
        FROM investigators i
        JOIN pipeline_status p ON i.id = p.investigator_id
        JOIN institutions inst ON i.institution_id = inst.id
        WHERE p.next_followup_date IS NOT NULL
          AND p.next_followup_date <= ?
          AND (p.replied = 0 OR p.replied IS NULL)
          AND p.status = 'contacted'
        ORDER BY p.next_followup_date ASC
    """, (date.today().isoformat(),)).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_followup_status(investigator_id):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT followup_count, next_followup_date, replied
        FROM pipeline_status WHERE investigator_id = ?
    """, (investigator_id,))
    row = cursor.fetchone()
    conn.close()
    if not row:
        return "none"
    if row["replied"]:
        return "replied"
    count = row["followup_count"] or 0
    next_date = row["next_followup_date"]
    if next_date and next_date <= date.today().isoformat():
        return "due"
    if next_date:
        return "scheduled"
    if count > 0:
        return "done"
    return "none"


def mark_replied(investigator_id):
    conn = get_connection()
    conn.execute("INSERT OR IGNORE INTO pipeline_status (investigator_id, status) VALUES (?, 'contacted')",
                 (investigator_id,))
    conn.execute("""
        UPDATE pipeline_status
        SET replied = 1, next_followup_date = NULL,
            status = CASE WHEN status = 'rejected' THEN status ELSE 'replied' END
        WHERE investigator_id = ?
    """, (investigator_id,))
    conn.commit()
    conn.close()


def cancel_followups(investigator_id):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        UPDATE pipeline_status
        SET next_followup_date = NULL
        WHERE investigator_id = ?
    """, (investigator_id,))
    conn.commit()
    conn.close()


def get_scheduled_followups():
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT i.id, i.name, i.email, i.department,
               p.date_contacted, p.followup_count, p.next_followup_date, p.replied,
               inst.name as institution_name
        FROM investigators i
        JOIN pipeline_status p ON i.id = p.investigator_id
        JOIN institutions inst ON i.institution_id = inst.id
        WHERE p.next_followup_date IS NOT NULL
          AND (p.replied = 0 OR p.replied IS NULL)
          AND p.status = 'contacted'
        ORDER BY p.next_followup_date ASC
    """)
    rows = cursor.fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_replied_followups():
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT i.id, i.name, i.email, i.department,
               p.date_contacted, p.followup_count, p.replied,
               inst.name as institution_name
        FROM investigators i
        JOIN pipeline_status p ON i.id = p.investigator_id
        JOIN institutions inst ON i.institution_id = inst.id
        WHERE p.replied = 1
        ORDER BY p.date_contacted DESC
    """)
    rows = cursor.fetchall()
    conn.close()
    return [dict(r) for r in rows]
