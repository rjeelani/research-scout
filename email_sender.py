"""Hands an email to the one configured transport.

This module only delivers. Anything addressed to a professor must go through
sending.send_draft(), which applies the safety checks and keeps the records.
"""
import logging

from delivery import Delivery, UncertainSend

logger = logging.getLogger(__name__)


def _transport():
    from config import EMAIL_TRANSPORT
    if EMAIL_TRANSPORT == "gmail":
        import gmail_sender
        return gmail_sender
    if EMAIL_TRANSPORT == "outlook_browser":
        import browser_email
        return browser_email
    raise ValueError(f"Unknown email_transport {EMAIL_TRANSPORT!r} (use 'gmail' or 'outlook_browser')")


def deliver(recipient_email, subject, body, attachments=None, thread_id=None):
    """Send once through the configured transport. There is no fallback, on purpose:
    retrying elsewhere after an unclear failure is how people get emailed twice."""
    try:
        return _transport().deliver(recipient_email, subject, body, attachments, thread_id)
    except UncertainSend as e:
        return Delivery("uncertain", str(e))
    except Exception as e:
        logger.exception("Email transport failed before sending")
        return Delivery("failed", str(e))


def send_email(recipient_name, recipient_email, subject, body, attachments=None):
    """Send a message to yourself (test email, daily report). Returns (ok, message)."""
    if not recipient_email:
        return False, "No recipient address. Add your test address on the Settings page."
    result = deliver(recipient_email, subject, body, attachments)
    return result.ok, result.message


def is_available():
    """Whether the transport is ready, without opening a browser."""
    try:
        return bool(_transport().is_available())
    except Exception as e:
        logger.debug("Transport check failed: %s", e)
        return False


SIGN_IN_AGAIN = "Google signed you out. Open Emails, then Email account, and sign in again."


def sign_in_expired():
    from config import EMAIL_TRANSPORT
    if EMAIL_TRANSPORT != "gmail":
        return False
    import gmail_sender
    return gmail_sender.sign_in_expired()


def describe_transport():
    from config import EMAIL_TRANSPORT, SENDER_EMAIL
    label = {"gmail": "Gmail", "outlook_browser": "Outlook (browser)"}.get(EMAIL_TRANSPORT, EMAIL_TRANSPORT)
    return f"{label}: {SENDER_EMAIL}" if SENDER_EMAIL and EMAIL_TRANSPORT == "gmail" else label
