import os
import json
import time
import logging
import base64
from datetime import datetime, timezone, timedelta
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

logger = logging.getLogger(__name__)

TOKEN_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "owa_token.json")
OWA_API_BASE = "https://outlook.office.com/api/v2.0"


def _get_token_from_browser():
    from _browser_send import _get_driver, _is_logged_in, OWA_URL

    driver = None

    try:
        driver = _get_driver(headless=True)
        driver.get(OWA_URL)
        time.sleep(5)

        if not _is_logged_in(driver):
            driver.quit()
            return None, None

        js_extract = """
        var captured = null;
        var origFetch = window.fetch;
        window.fetch = function() {
            var url = typeof arguments[0] === 'string' ? arguments[0] : (arguments[0] && arguments[0].url ? arguments[0].url : '');
            var headers = (arguments[1] && arguments[1].headers) ? arguments[1].headers : {};
            var auth = headers['Authorization'] || headers['authorization'] || '';
            if (auth.indexOf('Bearer ') === 0 && url.indexOf('api/v2.0') !== -1) {
                captured = auth.replace('Bearer ', '');
            }
            return origFetch.apply(this, arguments);
        };

        var origOpen = XMLHttpRequest.prototype.open;
        var origSetReqHeader = XMLHttpRequest.prototype.setRequestHeader;
        XMLHttpRequest.prototype.open = function(method, url) {
            this._interceptUrl = url;
            return origOpen.apply(this, arguments);
        };
        XMLHttpRequest.prototype.setRequestHeader = function(name, value) {
            if (name === 'Authorization' && value.indexOf('Bearer ') === 0 && this._interceptUrl && this._interceptUrl.indexOf('api/v2.0') !== -1) {
                captured = value.replace('Bearer ', '');
            }
            return origSetReqHeader.apply(this, arguments);
        };

        return captured;
        """
        result = driver.execute_script(js_extract)

        if not result:
            time.sleep(6)
            result = driver.execute_script("return captured;")

        email = None
        if result:
            try:
                email_js = """
                try {
                    var el = document.querySelector('[data-automationid="masthead-account-button"]');
                    return el ? (el.getAttribute('aria-label') || el.textContent || '') : '';
                } catch(e) { return ''; }
                """
                email = driver.execute_script(email_js)
                email = email.strip() if email else None
            except Exception:
                pass

        driver.quit()
        return result, email

    except Exception as e:
        logger.error(f"Failed to get token from browser: {e}")
        if driver:
            try:
                driver.quit()
            except Exception:
                pass
        return None, None


def _get_token_from_network_intercept():
    from _browser_send import _get_driver, OWA_URL
    import json as _json

    driver = None

    try:
        driver = _get_driver(headless=True)
        driver.execute_cdp_cmd("Network.enable", {})

        token_container = {"token": None}

        def on_request_will_be_sent(params):
            url = params.get("request", {}).get("url", "")
            headers = params.get("request", {}).get("headers", {})
            auth = headers.get("Authorization", "")
            if auth.startswith("Bearer ") and "api/v2.0" in url:
                token_container["token"] = auth.replace("Bearer ", "")

        driver.add_cdp_listener("Network.requestWillBeSent", on_request_will_be_sent)

        driver.get(OWA_URL)
        time.sleep(8)

        token = token_container["token"]
        driver.quit()
        return token, None

    except Exception as e:
        logger.error(f"Network intercept failed: {e}")
        if driver:
            try:
                driver.quit()
            except Exception:
                pass
        return None, None


def get_cached_token():
    """Check cached token file only — never launches Chrome."""
    if os.path.isfile(TOKEN_FILE):
        try:
            with open(TOKEN_FILE, "r") as f:
                data = json.load(f)
            token = data.get("token")
            saved_at = data.get("saved_at")
            if token and saved_at:
                elapsed = (datetime.now() - datetime.fromisoformat(saved_at)).total_seconds()
                if elapsed < 3500:
                    return token, data.get("email")
        except Exception:
            pass
    return None, None


def get_token():
    os.makedirs(os.path.dirname(TOKEN_FILE), exist_ok=True)

    token, email = get_cached_token()
    if token:
        return token, email

    token, email = _get_token_from_browser()

    if not token:
        token, email = _get_token_from_network_intercept()

    if token:
        try:
            with open(TOKEN_FILE, "w") as f:
                json.dump({
                    "token": token,
                    "email": email,
                    "saved_at": datetime.now().isoformat(),
                }, f)
        except Exception:
            pass

    return token, email


def clear_token():
    if os.path.isfile(TOKEN_FILE):
        os.remove(TOKEN_FILE)


def _make_mime_message(to, subject, body, attachments=None):
    msg = MIMEMultipart()
    msg["To"] = to
    msg["Subject"] = subject
    msg.attach(MIMEText(body, "plain"))

    if attachments:
        for filepath in attachments:
            if os.path.isfile(filepath):
                filename = os.path.basename(filepath)
                with open(filepath, "rb") as f:
                    content = f.read()
                mime_type = "application/pdf" if filepath.lower().endswith(".pdf") else "application/octet-stream"
                part = MIMEBase("application", "octet-stream")
                part.set_payload(content)
                encoders.encode_base64(part)
                part.add_header("Content-Disposition", f"attachment; filename={filename}")
                part.add_header("Content-Type", mime_type)
                msg.attach(part)

    return base64.b64encode(msg.as_bytes()).decode("utf-8")


def send_immediately(to, subject, body, attachments=None):
    import requests

    token, _ = get_token()
    if not token:
        return False, "Not logged in"

    mime_b64 = _make_mime_message(to, subject, body, attachments)

    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }

    payload = {
        "Message": {
            "Subject": {"ContentType": "Text", "Content": subject},
            "Body": {"ContentType": "Text", "Content": body},
            "ToRecipients": [{"EmailAddress": {"Address": to}}],
        },
        "SaveToSentItems": "true",
    }

    if attachments:
        file_attachments = []
        for filepath in attachments:
            if os.path.isfile(filepath):
                with open(filepath, "rb") as f:
                    content_bytes = base64.b64encode(f.read()).decode("utf-8")
                file_attachments.append({
                    "@odata.type": "#microsoft.graph.fileAttachment",
                    "Name": os.path.basename(filepath),
                    "ContentType": "application/pdf",
                    "ContentBytes": content_bytes,
                })
        payload["Message"]["Attachments"] = file_attachments

    try:
        resp = requests.post(
            f"{OWA_API_BASE}/me/sendMail",
            headers=headers,
            json=payload,
            timeout=30,
        )
        if resp.status_code in (200, 202):
            return True, "Sent"
        elif resp.status_code == 401:
            clear_token()
            return False, "Token expired"
        else:
            return False, f"HTTP {resp.status_code}: {resp.text[:200]}"
    except Exception as e:
        return False, str(e)


def send_scheduled(to, subject, body, send_at, attachments=None):
    import requests

    token, _ = get_token()
    if not token:
        return False, "Not logged in"

    if isinstance(send_at, str):
        send_at = datetime.fromisoformat(send_at)

    send_at_utc = send_at.astimezone(timezone.utc)
    deferred_time = send_at_utc.strftime("%Y-%m-%dT%H:%M:%SZ")

    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }

    payload = {
        "Message": {
            "Subject": {"ContentType": "Text", "Content": subject},
            "Body": {"ContentType": "Text", "Content": body},
            "ToRecipients": [{"EmailAddress": {"Address": to}}],
            "SingleValueExtendedProperties": [
                {
                    "PropertyId": "SystemTime 0x3FEF",
                    "Value": deferred_time,
                }
            ],
        },
        "SaveToSentItems": "true",
    }

    if attachments:
        file_attachments = []
        for filepath in attachments:
            if os.path.isfile(filepath):
                with open(filepath, "rb") as f:
                    content_bytes = base64.b64encode(f.read()).decode("utf-8")
                file_attachments.append({
                    "@odata.type": "#microsoft.graph.fileAttachment",
                    "Name": os.path.basename(filepath),
                    "ContentType": "application/pdf",
                    "ContentBytes": content_bytes,
                })
        payload["Message"]["Attachments"] = file_attachments

    try:
        resp = requests.post(
            f"{OWA_API_BASE}/me/sendMail",
            headers=headers,
            json=payload,
            timeout=30,
        )
        if resp.status_code in (200, 202):
            return True, f"Scheduled for {send_at.strftime('%Y-%m-%d %H:%M')}"
        elif resp.status_code == 401:
            clear_token()
            return False, "Token expired"
        else:
            return False, f"HTTP {resp.status_code}: {resp.text[:200]}"
    except Exception as e:
        return False, str(e)


def send_batch_scheduled(recipients, subject, body, send_at, attachments=None):
    results = []
    for to in recipients:
        ok, msg = send_scheduled(to, subject, body, send_at, attachments)
        results.append({"to": to, "ok": ok, "msg": msg})
        if ok:
            time.sleep(1)
    sent = sum(1 for r in results if r["ok"])
    failed = sum(1 for r in results if not r["ok"])
    return sent, failed, results
