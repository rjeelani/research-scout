import json
import logging
from datetime import datetime, date
from database import get_connection

logger = logging.getLogger(__name__)


def log_decision(investigator_id, action, reason, score=None, metadata=None,
                 investigator_name=None, email_subject=None):
    try:
        conn = get_connection()
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO decision_log (timestamp, action, investigator_id, investigator_name, reason, score,
                                      email_subject, metadata)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            datetime.now().isoformat(),
            action,
            investigator_id,
            investigator_name,
            reason,
            score,
            email_subject,
            json.dumps(metadata) if metadata else None,
        ))
        conn.commit()
        conn.close()
        logger.debug(f"Decision logged: {action} for PI {investigator_id} — {reason}")
    except Exception as e:
        logger.warning(f"Failed to log decision (non-critical): {e}")


def log_skipped(investigator_id, reason, score=None):
    log_decision(investigator_id, "skip", reason, score)


def log_sent(investigator_id, reason, score=None, metadata=None):
    log_decision(investigator_id, "send", reason, score, metadata)


def log_draft(investigator_id, reason, score=None, metadata=None):
    log_decision(investigator_id, "draft", reason, score, metadata)


def log_followup(investigator_id, reason, metadata=None):
    log_decision(investigator_id, "followup", reason, metadata=metadata)


def log_reply_classified(investigator_id, reason, metadata=None):
    log_decision(investigator_id, "reply_classified", reason, metadata=metadata)


def get_recent_decisions(limit=50):
    try:
        conn = get_connection()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT *
            FROM decision_log
            ORDER BY created_at DESC
            LIMIT ?
        """, (limit,))
        rows = cursor.fetchall()
        conn.close()
        return [dict(r) for r in rows]
    except Exception as e:
        logger.warning(f"Failed to read decisions: {e}")
        return []


def get_decision_summary(target_date=None):
    try:
        conn = get_connection()
        cursor = conn.cursor()
        if target_date:
            cursor.execute("""
                SELECT action, COUNT(*) as count
                FROM decision_log
                WHERE DATE(created_at) = ?
                GROUP BY action
            """, (target_date,))
        else:
            cursor.execute("""
                SELECT action, COUNT(*) as count
                FROM decision_log
                GROUP BY action
            """)
        rows = cursor.fetchall()
        conn.close()
        return {row["action"]: row["count"] for row in rows}
    except Exception as e:
        logger.warning(f"Failed to read decision summary: {e}")
        return {}


def get_decision_count(action=None, since=None):
    try:
        conn = get_connection()
        cursor = conn.cursor()
        query = "SELECT COUNT(*) as count FROM decision_log WHERE 1=1"
        params = []
        if action:
            query += " AND action = ?"
            params.append(action)
        if since:
            query += " AND created_at >= ?"
            params.append(since)
        cursor.execute(query, params)
        count = cursor.fetchone()["count"]
        conn.close()
        return count
    except Exception as e:
        logger.warning(f"Failed to count decisions: {e}")
        return 0
