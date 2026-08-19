import os
import sys
import time
import logging

logger = logging.getLogger(__name__)

_bs = None


def _get_bs():
    global _bs
    if _bs is None:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import _browser_send as _bs_mod
        _bs = _bs_mod
    return _bs


def is_logged_in():
    try:
        from auth_manager import AuthManager
        auth = AuthManager()
        return auth.check_session_health()
    except Exception as e:
        logger.debug(f"Session health check failed: {e}")
        return False


def open_browser():
    try:
        bs = _get_bs()
        bs.cmd_open()
        return True, "Browser opened"
    except Exception as e:
        logger.error(f"Failed to open browser: {e}")
        return False, str(e)


def send_email(recipient_email, subject, body, attachments=None):
    try:
        bs = _get_bs()
        ok, msg = bs.send_email_in_process(recipient_email, subject, body, attachments)
        logger.info(f"browser_email send: ok={ok}, msg={msg}")
        return ok, msg
    except Exception as e:
        logger.error(f"browser_email send error: {e}")
        return False, str(e)


def send_batch(draft_ids, progress_callback=None, attachments=None):
    from database import get_connection

    if not is_logged_in():
        return 0, 0, len(draft_ids)

    conn = None
    sent = 0
    failed = 0

    try:
        conn = get_connection()
        cursor = conn.cursor()

        for i, draft_id in enumerate(draft_ids):
            cursor.execute("SELECT * FROM email_drafts WHERE id = ? AND status = 'draft'", (draft_id,))
            draft = cursor.fetchone()
            if not draft:
                continue

            subject = draft["subject"] if draft["subject"] else "Research opportunity inquiry"
            success, msg = send_email(draft["recipient_email"], subject, draft["draft_text"], attachments)

            if success:
                cursor.execute(
                    "UPDATE email_drafts SET status = 'sent', sent_date = ? WHERE id = ?",
                    (time.strftime("%Y-%m-%d %H:%M:%S"), draft_id),
                )
                sent += 1
            else:
                cursor.execute(
                    "UPDATE email_drafts SET status = 'failed' WHERE id = ?",
                    (draft_id,),
                )
                failed += 1
                logger.warning(f"Failed to send to {draft['recipient_email']}: {msg}")

            conn.commit()

            if progress_callback:
                progress_callback(i + 1, len(draft_ids), draft["recipient_name"], success)

            if i < len(draft_ids) - 1 and success:
                time.sleep(2)

    except KeyboardInterrupt:
        logger.warning("Send batch interrupted by user")
        if conn:
            try:
                conn.rollback()
            except Exception:
                pass
    except Exception as e:
        logger.error(f"Send batch error: {e}")
    finally:
        if conn:
            try:
                conn.close()
            except Exception:
                pass

    try:
        bs = _get_bs()
        bs.close_session()
    except Exception:
        pass

    return sent, failed, len(draft_ids) - sent - failed


def get_account_email():
    try:
        bs = _get_bs()
        ok, msg = bs.get_account_email()
        return msg if ok else None
    except Exception:
        return None


def send_scheduled(recipient_email, subject, body, send_at, attachments=None):
    ok, msg = send_email(recipient_email, subject, body, attachments)
    if ok:
        return True, msg
    return False, msg


def get_token_status():
    return False, "Token-based auth not available — using browser session"


def clear_token():
    return True


def disconnect():
    try:
        bs = _get_bs()
        bs.close_session()
    except Exception:
        pass
    base = os.path.join(os.path.dirname(__file__), "data")
    for name in ["chrome_profile", "chrome_profile_headless"]:
        d = os.path.join(base, name)
        if os.path.exists(d):
            import shutil
            try:
                shutil.rmtree(d, ignore_errors=True)
            except Exception:
                pass
    return True
