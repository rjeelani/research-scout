import os
import logging
import base64
import html
from email.utils import formataddr, parseaddr
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.mime.base import MIMEBase
from email import encoders

from google.auth.exceptions import RefreshError
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from delivery import Delivery, UncertainSend

logger = logging.getLogger(__name__)

SCOPES = [
    "https://www.googleapis.com/auth/gmail.send",
    "https://www.googleapis.com/auth/gmail.readonly",
]

_creds = None
_service = None
_refused_token = None  # modified time of a saved sign-in that Google no longer accepts


def _get_paths():
    import config
    return config.GMAIL_CREDENTIALS_PATH, config.GMAIL_TOKEN_PATH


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
        os.makedirs(os.path.dirname(token_path), exist_ok=True)
        with open(token_path, "w") as f:
            f.write(_creds.to_json())
        logger.info(f"Gmail token saved to {token_path}")


def _token_time():
    try:
        return os.path.getmtime(_get_paths()[1])
    except OSError:
        return None


def sign_in_expired():
    """Whether you signed in before but Google now wants you to do it again. Being offline does not count."""
    if _token_time() is None:
        return False
    return not is_available() and _refused_token == _token_time()


def _refresh_if_needed():
    global _creds, _refused_token
    if _creds and _creds.expired and _creds.refresh_token:
        try:
            _creds.refresh(Request())
            _save_token()
            logger.info("Gmail token refreshed successfully")
        except RefreshError as e:
            logger.error(f"Gmail sign-in is no longer accepted: {e}")
            _creds = None
            if not getattr(e, "retryable", False):
                _refused_token = _token_time()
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
    if not os.path.exists(token_path) or _refused_token == _token_time():
        return False
    _load_token()
    if not _creds:
        return False
    if _creds.expired:
        _refresh_if_needed()
    return _creds is not None and _creds.valid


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


def _build_message(to, subject, body, attachments=None, reply_to_id=None):
    import config
    msg = MIMEMultipart()
    msg["To"] = to
    if config.SENDER_EMAIL:
        msg["From"] = formataddr((config.CONTACT_NAME, config.SENDER_EMAIL))
    msg["Subject"] = " ".join(subject.split())
    if reply_to_id:
        msg["In-Reply-To"] = reply_to_id
        msg["References"] = reply_to_id
    msg.attach(MIMEText(body, "plain", "utf-8"))
    for filepath in (attachments or []):
        with open(filepath, "rb") as f:
            data = f.read()
        part = MIMEBase("application", "pdf" if filepath.lower().endswith(".pdf") else "octet-stream")
        part.set_payload(data)
        encoders.encode_base64(part)
        part.add_header("Content-Disposition", "attachment", filename=os.path.basename(filepath))
        msg.attach(part)
    return base64.urlsafe_b64encode(msg.as_bytes()).decode("ascii")


def _thread_message_id(service, thread_id):
    """The Message-ID header of the first email in a thread, so a follow-up lands under it."""
    try:
        thread = service.users().threads().get(
            userId="me", id=thread_id, format="metadata", metadataHeaders=["Message-ID"]).execute()
        for header in thread["messages"][0]["payload"]["headers"]:
            if header["name"].lower() == "message-id":
                return header["value"]
    except Exception as e:
        logger.debug("Could not read thread %s: %s", thread_id, e)
    return None


def deliver(to, subject, body, attachments=None, thread_id=None):
    """Send one email. Raises UncertainSend when Gmail may have accepted it."""
    service = _get_service()
    if not service:
        return Delivery("failed", "Gmail is not connected. Run: python run.py --setup-gmail")
    payload = {}
    reply_to_id = _thread_message_id(service, thread_id) if thread_id else None
    if reply_to_id:
        payload["threadId"] = thread_id
    payload["raw"] = _build_message(to, subject, body, attachments, reply_to_id)
    try:
        result = service.users().messages().send(userId="me", body=payload).execute()
    except HttpError as e:
        if 400 <= int(e.resp.status) < 500:
            return Delivery("failed", f"Gmail rejected the email: {e}")
        raise UncertainSend(f"Gmail server error: {e}") from e
    except Exception as e:
        raise UncertainSend(f"Connection problem while sending: {e}") from e
    message_id = result.get("id", "")
    logger.info("Gmail sent message %s", message_id)
    return Delivery("sent", f"Sent (id={message_id})", message_id, result.get("threadId", ""))


MAX_LISTED = 5000


def list_recent_message_ids(days=30, max_results=MAX_LISTED):
    """IDs of messages received lately, newest first. Archived ones count, spam and trash do not."""
    service = _get_service()
    if not service:
        return []
    ids, token = [], None
    while len(ids) < max_results:
        page = service.users().messages().list(
            userId="me", q=f"-from:me -in:drafts newer_than:{days}d", maxResults=500, pageToken=token).execute()
        ids += [(m["id"], m.get("threadId", "")) for m in page.get("messages", [])]
        token = page.get("nextPageToken")
        if not token:
            break
    return ids[:max_results]


def get_message_headers(message_id):
    msg = _get_service().users().messages().get(
        userId="me", id=message_id, format="metadata", metadataHeaders=["From", "Subject", "Auto-Submitted", "X-Failed-Recipients"]).execute()
    headers = {h["name"].lower(): h["value"] for h in msg.get("payload", {}).get("headers", [])}
    name, address = parseaddr(headers.get("from", ""))
    return {
        "message_id": message_id, "thread_id": msg.get("threadId", ""),
        "sender_name": name, "sender_email": address.lower(),
        "subject": headers.get("subject", ""), "failed_recipients": headers.get("x-failed-recipients", ""),
        "auto_submitted": headers.get("auto-submitted", "no").lower() not in ("", "no"),
    }


def get_message_text(message_id):
    """The plain-text body of a message, or its snippet."""
    msg = _get_service().users().messages().get(userId="me", id=message_id, format="full").execute()

    def find(part):
        if part.get("mimeType") == "text/plain" and part.get("body", {}).get("data"):
            data = part["body"]["data"]
            return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)).decode("utf-8", "replace")
        for child in part.get("parts", []) or []:
            text = find(child)
            if text:
                return text
        return ""

    return find(msg.get("payload", {})) or html.unescape(msg.get("snippet", ""))
