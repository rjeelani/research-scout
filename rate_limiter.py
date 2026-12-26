import logging
from typing import Tuple
from datetime import datetime, timedelta
from database import get_connection

logger = logging.getLogger(__name__)

MAX_BOUNCE_RATE = 0.05
PAUSE_ON_BOUNCE_THRESHOLD = 3


def _get_limits() -> Tuple[int, int, int]:
    """Get current rate limits from config.

    Returns:
        Tuple of (max_emails_per_day, max_emails_per_hour, max_followups_per_pi).
    """
    import config
    from followup_config import get_followup_config
    return config.MAX_EMAILS_PER_DAY, config.MAX_EMAILS_PER_HOUR, get_followup_config()["max_followups"]


def check_rate_limit() -> Tuple[bool, str]:
    """Check if we're within email sending rate limits.

    Checks daily limit, hourly limit, and bounce rate.

    Returns:
        Tuple of (is_allowed, status_message).
    """
    MAX_EMAILS_PER_DAY, MAX_EMAILS_PER_HOUR, _ = _get_limits()
    conn = get_connection()
    cursor = conn.cursor()
    try:
        now = datetime.now()
        day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        hour_start = now - timedelta(hours=1)

        cursor.execute("""
            SELECT COUNT(*) as count FROM email_events
            WHERE event_type IN ('sent', 'test_sent') AND event_date >= ?
        """, (day_start.isoformat(),))
        day_count = cursor.fetchone()["count"]

        cursor.execute("""
            SELECT COUNT(*) as count FROM email_events
            WHERE event_type IN ('sent', 'test_sent') AND event_date >= ?
        """, (hour_start.isoformat(),))
        hour_count = cursor.fetchone()["count"]

        cursor.execute("""
            SELECT SUM(CASE WHEN event_type = 'sent' THEN 1 ELSE 0 END) as total,
                   SUM(CASE WHEN event_type = 'bounced' THEN 1 ELSE 0 END) as bounces
            FROM email_events
            WHERE event_date >= ?
        """, ((day_start - timedelta(days=7)).isoformat(),))
        row = cursor.fetchone()
        total = row["total"] or 0
        bounces = row["bounces"] or 0

        bounce_rate = bounces / total if total > 0 else 0

        if day_count >= MAX_EMAILS_PER_DAY:
            return False, f"Daily limit reached ({day_count}/{MAX_EMAILS_PER_DAY})"

        if hour_count >= MAX_EMAILS_PER_HOUR:
            return False, f"Hourly limit reached ({hour_count}/{MAX_EMAILS_PER_HOUR})"

        if bounces >= PAUSE_ON_BOUNCE_THRESHOLD and bounce_rate > MAX_BOUNCE_RATE:
            return False, f"Bounce rate too high ({bounce_rate:.1%}, {bounces} bounces)"

        return True, f"OK ({day_count}/{MAX_EMAILS_PER_DAY} today, {hour_count}/{MAX_EMAILS_PER_HOUR} this hour)"
    except Exception as e:
        logger.error(f"Rate limit check failed: {e}")
        # Fail-safe: deny sending on error
        return False, f"Rate limit check failed: {e}"
    finally:
        conn.close()


def check_followup_limit(investigator_id: int) -> Tuple[bool, str]:
    """Check if we've hit the max follow-up limit for a given PI.

    Args:
        investigator_id: The investigator's database ID.

    Returns:
        Tuple of (is_allowed, status_message).
    """
    _, _, MAX_FOLLOWUPS_PER_PI = _get_limits()
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("""
            SELECT followup_count FROM pipeline_status
            WHERE investigator_id = ?
        """, (investigator_id,))
        row = cursor.fetchone()

        if not row:
            return True, "No pipeline record"

        count = row["followup_count"] or 0
        if count >= MAX_FOLLOWUPS_PER_PI:
            return False, f"Max follow-ups reached ({count}/{MAX_FOLLOWUPS_PER_PI})"

        return True, f"OK ({count}/{MAX_FOLLOWUPS_PER_PI})"
    except Exception as e:
        logger.error(f"Follow-up limit check failed for {investigator_id}: {e}")
        return False, f"Check failed: {e}"
    finally:
        conn.close()


def get_daily_send_count() -> int:
    """Get the number of emails sent today."""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        day_start = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        cursor.execute("""
            SELECT COUNT(*) as count FROM email_events
            WHERE event_type IN ('sent', 'test_sent') AND event_date >= ?
        """, (day_start.isoformat(),))
        return cursor.fetchone()["count"]
    except Exception as e:
        logger.error(f"Failed to get daily send count: {e}")
        return 0
    finally:
        conn.close()


def get_hourly_send_count() -> int:
    """Get the number of emails sent in the last hour."""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        hour_start = (datetime.now() - timedelta(hours=1)).isoformat()
        cursor.execute("""
            SELECT COUNT(*) as count FROM email_events
            WHERE event_type IN ('sent', 'test_sent') AND event_date >= ?
        """, (hour_start,))
        return cursor.fetchone()["count"]
    except Exception as e:
        logger.error(f"Failed to get hourly send count: {e}")
        return 0
    finally:
        conn.close()


def get_bounce_rate(days: int = 7) -> float:
    """Get the bounce rate over the given period.

    Args:
        days: Number of days to look back.

    Returns:
        Bounce rate as a float (0.0 to 1.0).
    """
    conn = get_connection()
    cursor = conn.cursor()
    try:
        since = (datetime.now() - timedelta(days=days)).isoformat()
        cursor.execute("""
            SELECT SUM(CASE WHEN event_type = 'sent' THEN 1 ELSE 0 END) as total,
                   SUM(CASE WHEN event_type = 'bounced' THEN 1 ELSE 0 END) as bounces
            FROM email_events
            WHERE event_date >= ?
        """, (since,))
        row = cursor.fetchone()
        total = row["total"] or 0
        bounces = row["bounces"] or 0
        return bounces / total if total > 0 else 0
    except Exception as e:
        logger.error(f"Failed to get bounce rate: {e}")
        return 0.0
    finally:
        conn.close()
