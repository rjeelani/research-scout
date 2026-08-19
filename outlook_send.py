import os
import logging
import time
import subprocess
import mimetypes
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.mime.base import MIMEBase
from email import encoders
from config import CONTACT_EMAIL, CONTACT_NAME

logger = logging.getLogger(__name__)

EML_DIR = os.path.join(os.path.dirname(__file__), "data", "emails_to_send")
SEND_DELAY_SECONDS = 0


def is_available():
    return False


def get_account_email():
    return None


def test_connection():
    return False, ".eml mode is not a send method"


def _ensure_dir():
    os.makedirs(EML_DIR, exist_ok=True)


def _save_eml(recipient_email, subject, body, filename, attachments=None):
    _ensure_dir()
    msg = MIMEMultipart()
    msg["To"] = recipient_email
    msg["Subject"] = subject
    msg["From"] = f"{CONTACT_NAME} <{CONTACT_EMAIL}>"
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


def send_email(recipient_name, recipient_email, subject, body, attachments=None):
    try:
        safe_name = "".join(c if c.isalnum() or c in " _-." else "_" for c in recipient_name)
        filename = f"{safe_name}_{int(time.time())}.eml"
        path = _save_eml(recipient_email, subject, body, filename, attachments)
        return True, f"Saved: {filename}"
    except Exception as e:
        return False, str(e)


def open_eml_folder():
    _ensure_dir()
    os.startfile(EML_DIR)


def send_batch(draft_ids, progress_callback=None, attachments=None):
    from database import get_connection

    conn = get_connection()
    cursor = conn.cursor()
    sent = 0
    failed = 0
    saved_files = []

    for i, draft_id in enumerate(draft_ids):
        cursor.execute("SELECT * FROM email_drafts WHERE id = ? AND status = 'draft'", (draft_id,))
        draft = cursor.fetchone()
        if not draft:
            continue

        subject = draft["subject"] if draft["subject"] else "Research opportunity inquiry"
        success, msg = send_email(
            draft["recipient_name"], draft["recipient_email"],
            subject,
            draft["draft_text"],
            attachments,
        )

        if success:
            cursor.execute(
                "UPDATE email_drafts SET status = 'sent', sent_date = ? WHERE id = ?",
                (time.strftime("%Y-%m-%d %H:%M:%S"), draft_id),
            )
            sent += 1
            saved_files.append(msg.replace("Saved: ", ""))
        else:
            cursor.execute(
                "UPDATE email_drafts SET status = 'failed' WHERE id = ?",
                (draft_id,),
            )
            failed += 1

        conn.commit()

        if progress_callback:
            progress_callback(i + 1, len(draft_ids), draft["recipient_name"], success)

    conn.close()
    _ensure_dir()
    return sent, failed, len(draft_ids) - sent - failed
