import logging
from datetime import datetime
from database import get_connection, log_email_event

logger = logging.getLogger(__name__)


def log_sent(investigator_id, email_variant=None, metadata=None):
    log_email_event(investigator_id, "sent", email_variant=email_variant, metadata=metadata)


def log_delivered(investigator_id, metadata=None):
    log_email_event(investigator_id, "delivered", metadata=metadata)


def log_opened(investigator_id, metadata=None):
    log_email_event(investigator_id, "opened", metadata=metadata)


def log_replied(investigator_id, metadata=None):
    log_email_event(investigator_id, "replied", metadata=metadata)


def log_bounced(investigator_id, metadata=None):
    log_email_event(investigator_id, "bounced", metadata=metadata)


def get_send_stats():
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("""
        SELECT event_type, COUNT(*) as count
        FROM email_events
        GROUP BY event_type
    """)
    stats = {row["event_type"]: row["count"] for row in cursor.fetchall()}

    cursor.execute("""
        SELECT DATE(event_date) as day, COUNT(*) as count
        FROM email_events
        WHERE event_type = 'sent'
        GROUP BY DATE(event_date)
        ORDER BY day DESC
        LIMIT 30
    """)
    daily = [{"date": row["day"], "count": row["count"]} for row in cursor.fetchall()]

    cursor.execute("""
        SELECT email_variant, COUNT(*) as sent,
               SUM(CASE WHEN event_type = 'replied' THEN 1 ELSE 0 END) as replied
        FROM email_events
        WHERE email_variant IS NOT NULL
        GROUP BY email_variant
    """)
    variants = [{
        "variant": row["email_variant"],
        "sent": row["sent"],
        "replied": row["replied"],
        "reply_rate": round(row["replied"] / row["sent"] * 100, 1) if row["sent"] > 0 else 0,
    } for row in cursor.fetchall()]

    conn.close()

    return {
        "summary": stats,
        "daily": daily,
        "variants": variants,
        "total_sent": stats.get("sent", 0),
        "total_replied": stats.get("replied", 0),
        "reply_rate": round(stats.get("replied", 0) / stats.get("sent", 1) * 100, 1),
    }


def get_response_rate_by_department():
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT i.department,
               COUNT(DISTINCT CASE WHEN e.event_type = 'sent' THEN e.investigator_id END) as contacted,
               COUNT(DISTINCT CASE WHEN e.event_type = 'replied' THEN e.investigator_id END) as replied
        FROM email_events e
        JOIN investigators i ON e.investigator_id = i.id
        WHERE e.event_type IN ('sent', 'replied')
        GROUP BY i.department
        HAVING contacted > 0
        ORDER BY replied DESC
    """)
    results = [{
        "department": row["department"],
        "contacted": row["contacted"],
        "replied": row["replied"],
        "reply_rate": round(row["replied"] / row["contacted"] * 100, 1) if row["contacted"] > 0 else 0,
    } for row in cursor.fetchall()]
    conn.close()
    return results


def get_response_rate_by_seniority():
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT i.title,
               COUNT(DISTINCT CASE WHEN e.event_type = 'sent' THEN e.investigator_id END) as contacted,
               COUNT(DISTINCT CASE WHEN e.event_type = 'replied' THEN e.investigator_id END) as replied
        FROM email_events e
        JOIN investigators i ON e.investigator_id = i.id
        WHERE e.event_type IN ('sent', 'replied')
        GROUP BY i.title
        HAVING contacted > 0
        ORDER BY replied DESC
    """)
    results = [{
        "title": row["title"],
        "contacted": row["contacted"],
        "replied": row["replied"],
        "reply_rate": round(row["replied"] / row["contacted"] * 100, 1) if row["contacted"] > 0 else 0,
    } for row in cursor.fetchall()]
    conn.close()
    return results
