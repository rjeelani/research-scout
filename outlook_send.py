"""Save an email as an .eml file to open in Outlook. This never sends anything."""
import os
import logging
import time
import mimetypes
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.mime.base import MIMEBase
from email import encoders
import config

logger = logging.getLogger(__name__)

EML_DIR = os.path.join(os.path.dirname(__file__), "data", "emails_to_send")


def _ensure_dir():
    os.makedirs(EML_DIR, exist_ok=True)


def _save_eml(recipient_email, subject, body, filename, attachments=None):
    _ensure_dir()
    msg = MIMEMultipart()
    msg["To"] = recipient_email
    msg["Subject"] = subject
    msg["From"] = f"{config.CONTACT_NAME} <{config.CONTACT_EMAIL}>"
    msg.attach(MIMEText(body, "plain", "utf-8"))

    for filepath in (attachments or []):
        if os.path.isfile(filepath):
            with open(filepath, "rb") as f:
                file_data = f.read()
            mime_type, _ = mimetypes.guess_type(filepath)
            if mime_type:
                main_type, sub_type = mime_type.split("/", 1)
            else:
                main_type, sub_type = "application", "octet-stream"
            part = MIMEBase(main_type, sub_type)
            part.set_payload(file_data)
            encoders.encode_base64(part)
            part.add_header(
                "Content-Disposition",
                f'attachment; filename="{os.path.basename(filepath)}"',
            )
            msg.attach(part)

    path = os.path.join(EML_DIR, filename)
    with open(path, "wb") as f:
        f.write(msg.as_bytes())
    return path


def save_email(recipient_name, recipient_email, subject, body, attachments=None):
    try:
        safe_name = "".join(c if c.isalnum() or c in " _-." else "_" for c in recipient_name)
        filename = f"{safe_name}_{int(time.time())}.eml"
        _save_eml(recipient_email, subject, body, filename, attachments)
        return True, f"Saved: {filename}"
    except Exception as e:
        return False, str(e)


