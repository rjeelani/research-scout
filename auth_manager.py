import os
import time
import logging
from datetime import datetime, timedelta
from pathlib import Path

logger = logging.getLogger(__name__)

FLAGS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "flags")
REAUTH_FLAG = os.path.join(FLAGS_DIR, "reauth_needed.txt")


class AuthManager:
    def __init__(self):
        os.makedirs(FLAGS_DIR, exist_ok=True)

    def check_session_health(self) -> bool:
        try:
            from outlook_api import get_cached_token
            token, _ = get_cached_token()
            if token:
                return True
        except Exception:
            pass

        try:
            return self._test_owa_session_directly()
        except Exception as e:
            logger.debug(f"Session health check failed: {e}")
            return False

    def _test_owa_session_directly(self) -> bool:
        try:
            from _browser_send import _get_or_create_driver, _is_logged_in, close_session
            driver = _get_or_create_driver(headless=True)
            driver.get("https://outlook.office365.com/mail/")
            time.sleep(4)
            logged_in = _is_logged_in(driver)
            if not logged_in:
                close_session()
            return logged_in
        except Exception as e:
            logger.debug(f"Direct OWA test failed: {e}")
            return False

    def attempt_silent_refresh(self) -> bool:
        return self._test_owa_session_directly()

    def notify_reauth_needed(self):
        from config import REAUTH_NOTIFICATION_INTERVAL_HOURS, TEST_EMAIL, CONTACT_NAME

        if self._was_recently_notified(REAUTH_NOTIFICATION_INTERVAL_HOURS):
            logger.info("Reauth notification already sent recently, skipping")
            return

        try:
            os.makedirs(FLAGS_DIR, exist_ok=True)
            with open(REAUTH_FLAG, "w") as f:
                f.write(f"Reauth needed at {datetime.now().isoformat()}\n")
        except Exception as e:
            logger.error(f"Failed to write reauth flag: {e}")

        try:
            from email_sender import send_email
            subject = "Outreach Bot Needs Re-Login"
            body = (
                f"Hi {CONTACT_NAME.split()[0]},\n\n"
                f"Your OWA session has expired. The automation system cannot send emails until you re-login.\n\n"
                f"To fix this:\n"
                f"1. Open Chrome and log into outlook.office365.com\n"
                f"2. The system will automatically resume on the next cycle\n\n"
                f"Or delete data/flags/reauth_needed.txt to clear this alert.\n\n"
                f"— Research Scout"
            )
            send_email(CONTACT_NAME, TEST_EMAIL, subject, body)
            logger.info(f"Reauth notification sent to {TEST_EMAIL}")
        except Exception as e:
            logger.warning(f"Failed to send reauth notification: {e}")

        try:
            from database import log_email_event
            log_email_event(0, "auth_failure", metadata={
                "message": "OWA session expired, reauth needed",
                "timestamp": datetime.now().isoformat(),
            })
        except Exception:
            pass

    def is_reauth_pending(self) -> bool:
        return os.path.isfile(REAUTH_FLAG)

    def clear_reauth_flag(self):
        try:
            if os.path.isfile(REAUTH_FLAG):
                os.remove(REAUTH_FLAG)
                logger.info("Reauth flag cleared")
        except Exception as e:
            logger.error(f"Failed to clear reauth flag: {e}")

    def get_auth_status(self) -> dict:
        return {
            "session_valid": self.check_session_health(),
            "reauth_pending": self.is_reauth_pending(),
            "last_check": datetime.now().isoformat(),
        }

    def _was_recently_notified(self, hours=6) -> bool:
        if not os.path.isfile(REAUTH_FLAG):
            return False
        try:
            mtime = os.path.getmtime(REAUTH_FLAG)
            age = time.time() - mtime
            return age < hours * 3600
        except Exception:
            return False
