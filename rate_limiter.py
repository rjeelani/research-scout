import logging
from datetime import datetime, timedelta
from database import get_connection

logger = logging.getLogger(__name__)

MAX_BOUNCE_RATE = 0.05
PAUSE_ON_BOUNCE_THRESHOLD = 3


def _get_limits():
    from config import MAX_EMAILS_PER_DAY, MAX_EMAILS_PER_HOUR, MAX_FOLLOWUPS_PER_PI
    return MAX_EMAILS_PER_DAY, MAX_EMAILS_PER_HOUR, MAX_FOLLOWUPS_PER_PI


def check_rate_limit():
    MAX_EMAILS_PER_DAY, MAX_EMAILS_PER_HOUR, _ = _get_limits()
    conn = get_connection()
    cursor = conn.cursor()
    now = datetime.now()
    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    hour_start = now - timedelta(hours=1)

    cursor.execute("""
        SELECT COUNT(*) as count FROM email_events
        WHERE event_type = 'sent' AND event_date >= ?
    """, (day_start.isoformat(),))
    day_count = cursor.fetchone()["count"]

    cursor.execute("""
        SELECT COUNT(*) as count FROM email_events
        WHERE event_type = 'sent' AND event_date >= ?
    """, (hour_start.isoformat(),))
    hour_count = cursor.fetchone()["count"]

    cursor.execute("""
        SELECT COUNT(*) as total,
               SUM(CASE WHEN event_type = 'bounced' THEN 1 ELSE 0 END) as bounces
        FROM email_events
        WHERE event_date >= ?
    """, ((day_start - timedelta(days=7)).isoformat(),))
    row = cursor.fetchone()
    total = row["total"] or 0
    bounces = row["bounces"] or 0
    conn.close()

    bounce_rate = bounces / total if total > 0 else 0

    if day_count >= MAX_EMAILS_PER_DAY:
        return False, f"Daily limit reached ({day_count}/{MAX_EMAILS_PER_DAY})"

    if hour_count >= MAX_EMAILS_PER_HOUR:
        return False, f"Hourly limit reached ({hour_count}/{MAX_EMAILS_PER_HOUR})"

    if bounces >= PAUSE_ON_BOUNCE_THRESHOLD and bounce_rate > MAX_BOUNCE_RATE:
        return False, f"Bounce rate too high ({bounce_rate:.1%}, {bounces} bounces)"

    return True, f"OK ({day_count}/{MAX_EMAILS_PER_DAY} today, {hour_count}/{MAX_EMAILS_PER_HOUR} this hour)"


def check_followup_limit(investigator_id):
    _, _, MAX_FOLLOWUPS_PER_PI = _get_limits()
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT followup_count FROM pipeline_status
        WHERE investigator_id = ?
    """, (investigator_id,))
    row = cursor.fetchone()
    conn.close()

    if not row:
        return True, "No pipeline record"

    count = row["followup_count"] or 0
    if count >= MAX_FOLLOWUPS_PER_PI:
        return False, f"Max follow-ups reached ({count}/{MAX_FOLLOWUPS_PER_PI})"

    return True, f"OK ({count}/{MAX_FOLLOWUPS_PER_PI})"


def get_daily_send_count():
    conn = get_connection()
    cursor = conn.cursor()
    day_start = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    cursor.execute("""
        SELECT COUNT(*) as count FROM email_events
        WHERE event_type = 'sent' AND event_date >= ?
    """, (day_start.isoformat(),))
    count = cursor.fetchone()["count"]
    conn.close()
    return count


def get_hourly_send_count():
    conn = get_connection()
    cursor = conn.cursor()
    hour_start = (datetime.now() - timedelta(hours=1)).isoformat()
    cursor.execute("""
        SELECT COUNT(*) as count FROM email_events
        WHERE event_type = 'sent' AND event_date >= ?
    """, (hour_start,))
    count = cursor.fetchone()["count"]
    conn.close()
    return count


def get_bounce_rate(days=7):
    conn = get_connection()
    cursor = conn.cursor()
    since = (datetime.now() - timedelta(days=days)).isoformat()
    cursor.execute("""
        SELECT COUNT(*) as total,
               SUM(CASE WHEN event_type = 'bounced' THEN 1 ELSE 0 END) as bounces
        FROM email_events
        WHERE event_date >= ?
    """, (since,))
    row = cursor.fetchone()
    conn.close()
    total = row["total"] or 0
    bounces = row["bounces"] or 0
    return bounces / total if total > 0 else 0
