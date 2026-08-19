import logging
from datetime import datetime, date, timedelta
from database import get_connection
from config import CONTACT_NAME, TEST_EMAIL

logger = logging.getLogger(__name__)


class DailyReporter:
    def generate_report(self):
        """Generate a plain-text daily summary."""
        conn = get_connection()
        c = conn.cursor()

        today = date.today().isoformat()
        week_ago = (date.today() - timedelta(days=7)).isoformat()
        month_ago = (date.today() - timedelta(days=30)).isoformat()

        c.execute("SELECT COUNT(*) as cnt FROM investigators")
        total_pis = c.fetchone()["cnt"]

        c.execute("SELECT COUNT(*) as cnt FROM investigators WHERE email IS NOT NULL AND length(email) > 3")
        pis_with_email = c.fetchone()["cnt"]

        c.execute("SELECT COUNT(DISTINCT investigator_id) as cnt FROM publications")
        pis_enriched = c.fetchone()["cnt"]

        c.execute("SELECT COUNT(*) as cnt FROM email_events WHERE event_type = 'sent' AND event_date >= ?", (today,))
        sent_today = c.fetchone()["cnt"]

        c.execute("SELECT COUNT(*) as cnt FROM email_events WHERE event_type = 'sent' AND event_date >= ?", (week_ago,))
        sent_week = c.fetchone()["cnt"]

        c.execute("SELECT COUNT(*) as cnt FROM email_events WHERE event_type = 'sent'")
        sent_total = c.fetchone()["cnt"]

        c.execute("SELECT COUNT(*) as cnt FROM email_events WHERE event_type = 'replied' AND event_date >= ?", (today,))
        replied_today = c.fetchone()["cnt"]

        c.execute("SELECT COUNT(*) as cnt FROM email_events WHERE event_type = 'replied'")
        replied_total = c.fetchone()["cnt"]

        c.execute("SELECT COUNT(*) as cnt FROM pipeline_status WHERE status = 'contacted' AND (replied = 0 OR replied IS NULL)")
        pending_replies = c.fetchone()["cnt"]

        c.execute("SELECT COUNT(*) as cnt FROM email_drafts WHERE status = 'draft'")
        pending_drafts = c.fetchone()["cnt"]

        c.execute("SELECT COUNT(*) as cnt FROM email_events WHERE event_type = 'replied' AND event_date >= ?", (week_ago,))
        replied_week = c.fetchone()["cnt"]

        reply_rate_week = (replied_week / sent_week * 100) if sent_week > 0 else 0
        reply_rate_all = (replied_total / sent_total * 100) if sent_total > 0 else 0

        c.execute("""
            SELECT i.name, i.department, p.notes
            FROM pipeline_status p
            JOIN investigators i ON p.investigator_id = i.id
            WHERE p.status = 'replied' AND p.date_contacted >= ?
            ORDER BY p.date_contacted DESC
            LIMIT 10
        """, (week_ago,))
        recent_replies = c.fetchall()

        c.execute("""
            SELECT i.name, i.department, i.score
            FROM investigators i
            LEFT JOIN pipeline_status p ON i.id = p.investigator_id
            WHERE (p.investigator_id IS NULL OR p.status = 'pending')
            AND i.email IS NOT NULL AND length(i.email) > 3
            ORDER BY i.score DESC
            LIMIT 5
        """)
        top_uncontacted = c.fetchall()

        try:
            from decision_log import get_decision_summary
            decisions = get_decision_summary()
        except Exception:
            decisions = {}

        try:
            from auth_manager import AuthManager
            auth = AuthManager()
            auth_status = "OK" if auth.check_session_health() else "EXPIRED"
        except Exception:
            auth_status = "Unknown"

        conn.close()

        lines = [
            f"Daily Outreach Report — {date.today().isoformat()}",
            "=" * 50,
            "",
            "DATABASE",
            f"  Total PIs:           {total_pis}",
            f"  PIs with emails:     {pis_with_email} ({pis_with_email/max(total_pis,1)*100:.0f}%)",
            f"  PIs enriched:        {pis_enriched} ({pis_enriched/max(total_pis,1)*100:.0f}%)",
            "",
            "EMAILS",
            f"  Sent today:          {sent_today}",
            f"  Sent this week:      {sent_week}",
            f"  Total sent:          {sent_total}",
            f"  Pending drafts:      {pending_drafts}",
            "",
            "REPLIES",
            f"  Replies today:       {replied_today}",
            f"  Reply rate (today):  {reply_rate_week:.1f}%",
            f"  Reply rate (all):    {reply_rate_all:.1f}%",
            f"  Pending replies:     {pending_replies}",
            "",
        ]

        if recent_replies:
            lines.append("RECENT REPLIES")
            for reply in recent_replies:
                name = reply["name"]
                dept = reply["department"] or ""
                notes = (reply["notes"] or "")[:80]
                lines.append(f"  {name} ({dept}): {notes}")
            lines.append("")

        if top_uncontacted:
            lines.append("TOP UNCONTACTED PIs")
            for inv in top_uncontacted:
                lines.append(f"  {inv['name']} (score: {inv['score']:.0f}, {inv['department'] or ''})")
            lines.append("")

        if decisions:
            lines.append("DECISIONS TODAY")
            for action, count in sorted(decisions.items()):
                lines.append(f"  {action}: {count}")
            lines.append("")

        lines.extend([
            "SYSTEM",
            f"  Auth status:         {auth_status}",
            f"  Report generated:    {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        ])

        return "\n".join(lines)

    def send_report(self):
        """Generate and send the daily report."""
        report = self.generate_report()
        logger.info(f"Daily report generated ({len(report)} chars)")

        try:
            from email_sender import send_email
            subject = f"Outreach Report — {date.today().isoformat()}"
            ok, msg = send_email(CONTACT_NAME, TEST_EMAIL, subject, report)
            if ok:
                logger.info(f"Daily report sent to {TEST_EMAIL}")
            else:
                logger.warning(f"Failed to send daily report: {msg}")
            return ok, msg
        except Exception as e:
            logger.error(f"Failed to send daily report: {e}")
            return False, str(e)
