"""Outlook on the web, driven through a dedicated Chrome profile."""
import os

import _browser_send


def is_available():
    """Whether the user has signed in with the dedicated profile before. Opens nothing."""
    return os.path.isdir(os.path.join(_browser_send.PROFILE_DIR, "Default"))


def open_browser():
    """Open Outlook so the user can sign in."""
    if _browser_send.cmd_open() == 0:
        return True, "Browser opened"
    return False, "Could not start Chrome"


def deliver(recipient_email, subject, body, attachments=None, thread_id=None):
    return _browser_send.deliver(recipient_email, subject, body, attachments)
