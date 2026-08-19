import os
import json
import logging
import base64
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.mime.base import MIMEBase
from email import encoders

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

logger = logging.getLogger(__name__)

SCOPES = [
    "https://www.googleapis.com/auth/gmail.send",
    "https://www.googleapis.com/auth/gmail.readonly",
]

_creds = None
_service = None


def _get_paths():
    from config import _config, DATA_DIR
    creds_path = _config.get("gmail_credentials_path", os.path.join(DATA_DIR, "gmail_credentials.json"))
    token_path = _config.get("gmail_token_path", os.path.join(DATA_DIR, "gmail_token.json"))
    return creds_path, token_path


def _load_token():
    global _creds
    _, token_path = _get_paths()
    if os.path.exists(token_path):
        try:
            _creds = Credentials.from_authorized_user_file(token_path, SCOPES)
        except Exception as e:
            logger.warning(f"Failed to load Gmail token: {e}")
            _creds = None


def _save_token():
    _, token_path = _get_paths()
    if _creds and _creds.token:
        with open(token_path, "w") as f:
            f.write(_creds.to_json())
        logger.info(f"Gmail token saved to {token_path}")


def _refresh_if_needed():
    global _creds
    if _creds and _creds.expired and _creds.refresh_token:
        try:
            _creds.refresh(Request())
            _save_token()
            logger.info("Gmail token refreshed successfully")
        except Exception as e:
            logger.error(f"Gmail token refresh failed: {e}")
            _creds = None


def _get_service():
    global _service, _creds
    if _service and _creds and _creds.valid:
        return _service
    if not _creds:
        _load_token()
    if _creds and _creds.expired:
        _refresh_if_needed()
    if not _creds or not _creds.valid:
        return None
    try:
        _service = build("gmail", "v1", credentials=_creds)
        return _service
    except Exception as e:
        logger.error(f"Failed to build Gmail service: {e}")
        return None


def is_available():
    creds_path, token_path = _get_paths()
    if not os.path.exists(creds_path):
        return False
    if not os.path.exists(token_path):
        return False
    _load_token()
    if not _creds:
        return False
    if _creds.expired:
        _refresh_if_needed()
    return _creds is not None and _creds.valid


def get_account_email():
    from config import _config
    return _config.get("sender_email", "")


def setup_oauth():
    creds_path, token_path = _get_paths()
    if not os.path.exists(creds_path):
        return False, f"Credentials file not found: {creds_path}"
    flow = InstalledAppFlow.from_client_secrets_file(creds_path, SCOPES)
    creds = flow.run_local_server(port=0)
    global _creds, _service
    _creds = creds
    _service = None
    _save_token()
    return True, "Gmail OAuth setup complete"


def send_email(to, subject, body, attachments=None):
    service = _get_service()
    if not service:
        return False, "Gmail service not available (run --setup-gmail first)"

    from config import _config, CONTACT_NAME
    sender_email = _config.get("sender_email", "")

    msg = MIMEMultipart()
    msg["to"] = to
    msg["from"] = f"{CONTACT_NAME} <{sender_email}>"
    msg["subject"] = subject
    msg.attach(MIMEText(body, "plain", "utf-8"))

    for filepath in (attachments or []):
        if os.path.isfile(filepath):
            with open(filepath, "rb") as f:
                file_data = f.read()
            mime_type = "application/octet-stream"
            if filepath.lower().endswith(".pdf"):
                mime_type = "application/pdf"
            part = MIMEBase("application", "octet-stream")
            part.set_payload(file_data)
            encoders.encode_base64(part)
            part.add_header("Content-Disposition", f'attachment; filename="{os.path.basename(filepath)}"')
            msg.attach(part)

    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode("ascii")

    try:
        result = service.users().messages().send(
            userId="me",
            body={"raw": raw},
        ).execute()
        msg_id = result.get("id", "")
        logger.info(f"Gmail sent to {to}: message_id={msg_id}")
        return True, f"Sent (id={msg_id})"
    except Exception as e:
        logger.error(f"Gmail send failed to {to}: {e}")
        return False, str(e)


def get_unread_messages(max_results=20):
    service = _get_service()
    if not service:
        return []

    try:
        results = service.users().messages().list(
            userId="me",
            q="is:unread",
            maxResults=max_results,
        ).execute()
        messages = results.get("messages", [])
    except Exception as e:
        logger.error(f"Gmail list failed: {e}")
        return []

    unread = []
    for msg_ref in messages:
        try:
            msg = service.users().messages().get(
                userId="me",
                id=msg_ref["id"],
                format="metadata",
                metadataHeaders=["From", "Subject"],
            ).execute()

            headers = {h["name"]: h["value"] for h in msg.get("payload", {}).get("headers", [])}
            sender = headers.get("From", "")
            subject = headers.get("Subject", "")
            snippet = msg.get("snippet", "")

            sender_email = sender
            if "<" in sender and ">" in sender:
                sender_email = sender.split("<")[-1].rstrip(">")

            unread.append({
                "message_id": msg_ref["id"],
                "sender_email": sender_email,
                "sender_name": sender.split("<")[0].strip() if "<" in sender else sender,
                "subject": subject,
                "body": snippet,
                "thread_id": msg_ref.get("threadId"),
            })
        except Exception as e:
            logger.debug(f"Failed to fetch message {msg_ref['id']}: {e}")

    return unread


def mark_as_read(message_id):
    service = _get_service()
    if not service:
        return False
    try:
        service.users().messages().modify(
            userId="me",
            id=message_id,
            body={"removeLabelIds": ["UNREAD"]},
        ).execute()
        return True
    except Exception as e:
        logger.debug(f"Failed to mark message as read: {e}")
        return False
