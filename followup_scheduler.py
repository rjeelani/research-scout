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


def schedule_next_followup(investigator_id, interval_days=7, max_followups=2):
    """Advance the follow-up schedule after one has been sent.

    Assumes followup_count was already incremented for this send. When the new
    count reaches max_followups, the schedule is ended (NULL).
    """
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        UPDATE pipeline_status
        SET next_followup_date = CASE
            WHEN followup_count >= ? THEN NULL
            ELSE date('now', '+' || ? || ' days')
        END
        WHERE investigator_id = ?
    """, (max_followups, interval_days, investigator_id))
    conn.commit()
    conn.close()


def get_due_followups(claim=False):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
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
          AND (p.followup_sending IS NULL OR p.followup_sending = 0)
        ORDER BY p.next_followup_date ASC
    """, (date.today().isoformat(),))
    rows = cursor.fetchall()

    if rows and claim:
        inv_ids = [r["id"] for r in rows]
        placeholders = ",".join("?" * len(inv_ids))
        cursor.execute(f"""
            UPDATE pipeline_status
            SET followup_sending = 1
            WHERE investigator_id IN ({placeholders})
        """, inv_ids)
        conn.commit()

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
    cursor = conn.cursor()
    cursor.execute("""
        UPDATE pipeline_status
        SET replied = 1, next_followup_date = NULL, followup_sending = 0
        WHERE investigator_id = ?
    """, (investigator_id,))
    conn.commit()
    conn.close()


def cancel_followups(investigator_id):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        UPDATE pipeline_status
        SET next_followup_date = NULL, followup_sending = 0
        WHERE investigator_id = ?
    """, (investigator_id,))
    conn.commit()
    conn.close()


def clear_followup_sending(investigator_id):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        UPDATE pipeline_status
        SET followup_sending = 0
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
