"""Is the configured email account ready to send?"""
import logging
import os
from datetime import datetime

logger = logging.getLogger(__name__)

FLAGS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "flags")
REAUTH_FLAG = os.path.join(FLAGS_DIR, "reauth_needed.txt")


class AuthManager:
    def check_session_health(self) -> bool:
        """Checks Gmail's token or that an Outlook profile exists. Never opens a browser."""
        import email_sender
        return email_sender.is_available()

    def notify_reauth_needed(self):
        """Leave a flag the dashboard and --auth-check can show. An account that
        cannot send email cannot email you about it."""
        if self.is_reauth_pending():
            return
        os.makedirs(FLAGS_DIR, exist_ok=True)
        with open(REAUTH_FLAG, "w", encoding="utf-8") as f:
            f.write(f"Reauth needed at {datetime.now().isoformat()}\n")

    def is_reauth_pending(self) -> bool:
        return os.path.isfile(REAUTH_FLAG)

    def clear_reauth_flag(self):
        if os.path.isfile(REAUTH_FLAG):
            os.remove(REAUTH_FLAG)

    def get_auth_status(self) -> dict:
        return {
            "session_valid": self.check_session_health(),
            "reauth_pending": self.is_reauth_pending(),
            "last_check": datetime.now().isoformat(),
        }
