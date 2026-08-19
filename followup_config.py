from database import get_connection


def get_followup_config():
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM followup_config WHERE id = 1")
    row = cursor.fetchone()
    conn.close()
    if row:
        return {
            "interval_days": row["interval_days"],
            "max_followups": row["max_followups"],
            "auto_send": bool(row["auto_send"]),
        }
    return {"interval_days": 7, "max_followups": 2, "auto_send": False}


def update_followup_config(interval_days=7, max_followups=2, auto_send=False):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        UPDATE followup_config
        SET interval_days = ?, max_followups = ?, auto_send = ?
        WHERE id = 1
    """, (interval_days, max_followups, int(auto_send)))
    conn.commit()
    conn.close()
