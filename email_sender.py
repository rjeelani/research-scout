import logging
from config import CONTACT_NAME, TEST_EMAIL

logger = logging.getLogger(__name__)

_gmail_available = False
try:
    import gmail_sender as _gmail
    _gmail_available = True
except ImportError:
    pass

_browser_available = False
try:
    import browser_email as _be
    _browser_available = True
except ImportError:
    pass


def is_available():
    if _gmail_available:
        try:
            if _gmail.is_available():
                return True
        except Exception:
            pass
    return False


def get_account_email():
    if _gmail_available:
        try:
            return _gmail.get_account_email()
        except Exception:
            pass
    return None


def send_email(recipient_name, recipient_email, subject, body, attachments=None):
    if _gmail_available:
        try:
            ok, msg = _gmail.send_email(recipient_email, subject, body, attachments)
            if ok:
                return True, msg
            logger.warning(f"Gmail send failed: {msg}")
        except Exception as e:
            logger.warning(f"Gmail send error: {e}")
    return False, "No sending method available (run --setup-gmail first)"


def send_scheduled(recipient_name, recipient_email, subject, body, send_at, attachments=None):
    """Send email immediately (scheduled sending not implemented, sends now)."""
    return send_email(recipient_name, recipient_email, subject, body, attachments)


def send_test_email(subject, body, attachments=None):
    return send_email("Test User", TEST_EMAIL, subject, body, attachments)


def send_batch(draft_ids, progress_callback=None, attachments=None):
    from database import get_connection

    if not is_available():
        return 0, len(draft_ids), 0

    conn = get_connection()
    cursor = conn.cursor()
    sent = 0
    failed = 0

    for i, draft_id in enumerate(draft_ids):
        cursor.execute("SELECT * FROM email_drafts WHERE id = ? AND status = 'draft'", (draft_id,))
        draft = cursor.fetchone()
        if not draft:
            continue

        subject = draft["subject"] if draft["subject"] else "Research opportunity inquiry"
        ok, msg = send_email(
            draft["recipient_name"], draft["recipient_email"],
            subject, draft["draft_text"], attachments,
        )

        if ok:
            from database import mark_draft_sent
            mark_draft_sent(draft_id)
            sent += 1
        else:
            from database import mark_draft_failed
            mark_draft_failed(draft_id)
            failed += 1

        if progress_callback:
            progress_callback(i + 1, len(draft_ids), draft["recipient_name"], ok)

    conn.close()
    return sent, failed, len(draft_ids) - sent - failed


def get_token_status():
    if _gmail_available:
        try:
            available = _gmail.is_available()
            email = _gmail.get_account_email() if available else None
            return available, email or "Connected"
        except Exception:
            pass
    return False, "Not connected"
