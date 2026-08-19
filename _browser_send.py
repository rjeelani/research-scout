import os
import sys
import time
import json
import shutil
import logging
import threading
import html as html_mod
from datetime import datetime

logger = logging.getLogger(__name__)

OWA_URL = "https://outlook.office365.com/mail/"
PROFILE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "chrome_profile")
HEADLESS_PROFILE = os.path.join(os.environ.get("TEMP", os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")), "research_scout_headless")
DEBUG_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "debug")

_cached_driver = None
_driver_lock = threading.Lock()
_headless_prepared = False


def _screenshot(driver, label):
    try:
        os.makedirs(DEBUG_DIR, exist_ok=True)
        ts = datetime.now().strftime("%H%M%S%f")
        driver.save_screenshot(os.path.join(DEBUG_DIR, f"{label}_{ts}.png"))
    except Exception:
        pass


def _kill_chrome(kill_browser=False):
    import subprocess as _sp
    procs = ["chromedriver.exe"]
    if kill_browser:
        procs.append("chrome.exe")
    for proc_name in procs:
        for attempt in range(3):
            try:
                _sp.run(["taskkill", "/F", "/T", "/IM", proc_name], capture_output=True, timeout=5)
            except Exception:
                pass
            time.sleep(0.5)


def _clean_locks(profile_dir):
    for root, dirs, files in os.walk(profile_dir):
        for f in files:
            if f in ("LOCK", "LOCK-journal"):
                try:
                    os.remove(os.path.join(root, f))
                except Exception:
                    pass
        for f in ("SingletonLock", "SingletonSocket", "SingletonCookie"):
            p = os.path.join(root, f)
            if os.path.exists(p):
                try:
                    os.remove(p)
                except Exception:
                    pass


def _reset_crash_state(profile_dir):
    prefs_path = os.path.join(profile_dir, "Default", "Preferences")
    if not os.path.exists(prefs_path):
        return
    try:
        with open(prefs_path, "r", encoding="utf-8") as f:
            prefs = json.load(f)
        changed = False
        if prefs.get("profile", {}).get("exit_type") == "Crashed":
            prefs["profile"]["exit_type"] = "Normal"
            changed = True
        if prefs.get("profile", {}).get("exited_cleanly") is False:
            prefs["profile"]["exited_cleanly"] = True
            changed = True
        if changed:
            with open(prefs_path, "w", encoding="utf-8") as f:
                json.dump(prefs, f)
    except Exception:
        pass


def _prepare_headless_profile():
    os.makedirs(HEADLESS_PROFILE, exist_ok=True)

    src_default = os.path.join(PROFILE_DIR, "Default")
    dst_default = os.path.join(HEADLESS_PROFILE, "Default")
    os.makedirs(dst_default, exist_ok=True)

    for fname in ["Preferences"]:
        src = os.path.join(src_default, fname)
        dst = os.path.join(dst_default, fname)
        if os.path.exists(src):
            try:
                shutil.copy2(src, dst)
            except Exception:
                pass

    cookies_src = os.path.join(src_default, "Cookies")
    cookies_dst = os.path.join(dst_default, "Cookies")
    if os.path.exists(cookies_src):
        try:
            import sqlite3
            src_conn = sqlite3.connect(f"file:{cookies_src}?mode=ro", uri=True)
            dst_conn = sqlite3.connect(cookies_dst)
            src_conn.backup(dst_conn)
            dst_conn.close()
            src_conn.close()
        except Exception:
            try:
                shutil.copy2(cookies_src, cookies_dst)
            except Exception:
                pass

    for sub_dir in ["Local Storage"]:
        src_sub = os.path.join(src_default, sub_dir)
        dst_sub = os.path.join(dst_default, sub_dir)
        if os.path.exists(src_sub):
            os.makedirs(dst_sub, exist_ok=True)
            for fname in os.listdir(src_sub):
                if fname.endswith("-journal") or fname.endswith(".lock"):
                    continue
                src_f = os.path.join(src_sub, fname)
                dst_f = os.path.join(dst_sub, fname)
                try:
                    shutil.copy2(src_f, dst_f)
                except Exception:
                    pass

    src_ls = os.path.join(src_default, "Local Storage", "leveldb")
    dst_ls = os.path.join(dst_default, "Local Storage", "leveldb")
    if os.path.exists(src_ls):
        os.makedirs(dst_ls, exist_ok=True)
        for fname in os.listdir(src_ls):
            if fname.endswith("-journal") or fname.endswith(".lock"):
                continue
            try:
                shutil.copy2(os.path.join(src_ls, fname), os.path.join(dst_ls, fname))
            except Exception:
                pass

    src_ls_root = os.path.join(PROFILE_DIR, "Local State")
    dst_ls_root = os.path.join(HEADLESS_PROFILE, "Local State")
    if os.path.exists(src_ls_root):
        try:
            shutil.copy2(src_ls_root, dst_ls_root)
        except Exception:
            if not os.path.exists(dst_ls_root):
                minimal_state = {"browser": {"check_default_browser": False}, "profile": {"info_cache": {}}}
                try:
                    with open(dst_ls_root, "w") as f:
                        json.dump(minimal_state, f)
                except Exception:
                    pass

    _reset_crash_state(HEADLESS_PROFILE)
    _clean_locks(HEADLESS_PROFILE)


def _get_driver(headless=False):
    _kill_chrome(kill_browser=False)

    if headless:
        _prepare_headless_profile()
        profile_dir = HEADLESS_PROFILE
    else:
        _clean_locks(PROFILE_DIR)
        _reset_crash_state(PROFILE_DIR)
        profile_dir = PROFILE_DIR

    from selenium import webdriver
    from selenium.webdriver.chrome.service import Service
    from selenium.webdriver.chrome.options import Options

    cache_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", ".chromedriver_path")
    cd_path = None
    if os.path.isfile(cache_path):
        try:
            with open(cache_path, "r") as f:
                cd_path = f.read().strip()
            if cd_path and os.path.isfile(cd_path):
                pass
            else:
                cd_path = None
        except Exception:
            cd_path = None

    if not cd_path:
        from webdriver_manager.chrome import ChromeDriverManager
        cd_path = ChromeDriverManager().install()
        try:
            os.makedirs(os.path.dirname(cache_path), exist_ok=True)
            with open(cache_path, "w") as f:
                f.write(cd_path)
        except Exception:
            pass

    options = Options()
    options.add_argument(f"--user-data-dir={profile_dir}")
    options.add_argument("--no-first-run")
    options.add_argument("--disable-default-apps")
    options.add_argument("--no-default-browser-check")
    options.add_argument("--disable-extensions")
    options.add_argument("--disable-background-networking")
    options.add_argument("--disable-sync")
    options.add_argument("--disable-popup-blocking")
    if headless:
        options.add_argument("--headless=new")
        options.add_argument("--disable-gpu")
        options.add_argument("--disable-dev-shm-usage")
        options.add_argument("--no-sandbox")

    service = Service(cd_path)
    driver = webdriver.Chrome(service=service, options=options)
    return driver


def _get_or_create_driver(headless=True):
    global _cached_driver, _headless_prepared
    with _driver_lock:
        if _cached_driver is not None:
            try:
                _ = _cached_driver.title
                return _cached_driver
            except Exception:
                try:
                    _cached_driver.quit()
                except Exception:
                    pass
                _cached_driver = None

        if headless and not _headless_prepared:
            _prepare_headless_profile()
            _headless_prepared = True

        _cached_driver = _get_driver(headless=headless)
        return _cached_driver


def close_session():
    global _cached_driver
    with _driver_lock:
        if _cached_driver:
            try:
                _cached_driver.quit()
            except Exception:
                pass
            _cached_driver = None


def _is_logged_in(driver):
    try:
        url = driver.current_url
        if "login.microsoftonline.com" in url:
            return False
        if "login.live.com" in url:
            return False
        from selenium.webdriver.common.by import By
        elements = driver.find_elements(By.CSS_SELECTOR, '[data-automationid="compose-new-mail-button"]')
        if elements:
            return True
        elements = driver.find_elements(By.CSS_SELECTOR, '[aria-label*="Inbox"]')
        if elements:
            return True
        elements = driver.find_elements(By.CSS_SELECTOR, '[aria-label*="New mail"]')
        if elements:
            return True
        elements = driver.find_elements(By.CSS_SELECTOR, '[aria-label*="New message"]')
        return len(elements) > 0
    except Exception:
        return False


def _wait_for_login(driver, max_wait=30):
    for _ in range(max_wait // 5):
        time.sleep(5)
        url = driver.current_url
        if "login" in url.lower():
            return False
        if _is_logged_in(driver):
            return True
    return False


def _discard_compose(driver):
    try:
        from selenium.webdriver.common.by import By

        discard_btns = driver.find_elements(By.CSS_SELECTOR,
            '[aria-label*="discard" i], [aria-label*="Discard"], [data-automationid*="discard" i]'
        )
        for btn in discard_btns:
            try:
                aria = (btn.get_attribute("aria-label") or "").lower()
                if "discard" in aria and btn.is_displayed():
                    btn.click()
                    time.sleep(1)

                    try:
                        confirm_btn = driver.find_element(By.CSS_SELECTOR,
                            '[data-automationid="confirmButton"]'
                        )
                        if confirm_btn.is_displayed():
                            confirm_btn.click()
                            time.sleep(0.5)
                    except Exception:
                        pass

                    return
            except Exception:
                pass

        close_btns = driver.find_elements(By.CSS_SELECTOR,
            'button[aria-label="Close"]'
        )
        for btn in close_btns:
            try:
                aria = (btn.get_attribute("aria-label") or "")
                if aria == "Close" and btn.is_displayed():
                    btn.click()
                    time.sleep(1)

                    try:
                        discard_in_dialog = driver.find_elements(By.CSS_SELECTOR,
                            '[data-automationid="confirmButton"], button[data-automationid="discard"]'
                        )
                        for dbtn in discard_in_dialog:
                            if dbtn.is_displayed():
                                dbtn.click()
                                time.sleep(0.5)
                                return
                    except Exception:
                        pass

                    return
            except Exception:
                pass

    except Exception:
        _screenshot(driver, "discard_failed")


def _compose_and_send(driver, recipient, subject, body, attachments=None):
    from selenium.webdriver.common.by import By
    from selenium.webdriver.support.ui import WebDriverWait
    from selenium.webdriver.support import expected_conditions as EC

    wait = WebDriverWait(driver, 15)

    try:
        btn = wait.until(EC.element_to_be_clickable((By.CSS_SELECTOR, '[data-automationid="compose-new-mail-button"]')))
        btn.click()
    except Exception:
        btn = driver.find_element(By.CSS_SELECTOR, '[aria-label*="New mail"]')
        btn.click()
    time.sleep(1)

    try:
        to_input = wait.until(EC.element_to_be_clickable((By.CSS_SELECTOR, '[data-automationid="compose-to-input"]')))
    except Exception:
        to_input = driver.find_element(By.CSS_SELECTOR, '[aria-label="To"]')
    to_input.clear()
    to_input.send_keys(recipient)
    time.sleep(0.5)
    to_input.send_keys("\n")
    time.sleep(0.3)

    try:
        subj = driver.find_element(By.CSS_SELECTOR, '[data-automationid="subject-input"]')
    except Exception:
        subj = driver.find_element(By.CSS_SELECTOR, '[aria-label*="Subject"]')
    subj.clear()
    subj.send_keys(subject)
    time.sleep(0.3)

    try:
        body_el = driver.find_element(By.CSS_SELECTOR, '[role="textbox"][contenteditable="true"]')
    except Exception:
        body_el = driver.find_element(By.CSS_SELECTOR, 'div[contenteditable="true"]')
    safe_body = html_mod.escape(body).replace('&lt;br&gt;', '<br>').replace('\n', '<br>')
    driver.execute_script("arguments[0].innerHTML = arguments[1]", body_el, safe_body)
    time.sleep(0.3)

    if attachments:
        valid_attachments = [os.path.abspath(p) for p in attachments if os.path.isfile(p)]
        if valid_attachments:
            try:
                insert_tab = driver.find_element(By.XPATH, "//button[contains(@name,'Insert') or @aria-label='Insert']")
                insert_tab.click()
                time.sleep(0.5)
            except Exception:
                pass

            attach_found = False
            for selector in [
                "button[aria-label*='Attach']",
                "button[aria-label*='attach']",
                "button[data-automationid*='attach']",
                "button[data-automationid*='Attach']",
                "button[title*='Attach']",
                "button[title*='attach']",
                "button[name*='Attach']",
                "button[name*='attach']",
                "button[aria-label*='paperclip']",
                "button[aria-label*='file']",
                "button[aria-label*='File']",
            ]:
                try:
                    attach_btn = driver.find_element(By.CSS_SELECTOR, selector)
                    driver.execute_script("arguments[0].click();", attach_btn)
                    attach_found = True
                    time.sleep(1)
                    break
                except Exception:
                    pass

            if not attach_found:
                try:
                    attach_btn = driver.find_element(By.XPATH,
                        "//*[contains(@aria-label,'ttach') or contains(@title,'ttach') or contains(@name,'ttach')]"
                    )
                    driver.execute_script("arguments[0].click();", attach_btn)
                    attach_found = True
                    time.sleep(1)
                except Exception:
                    pass

            if not attach_found:
                try:
                    overflow_btn = driver.find_element(By.CSS_SELECTOR, "button[aria-label='More options']")
                    overflow_btn.click()
                    time.sleep(0.5)
                    attach_btn = driver.find_element(By.XPATH,
                        "//*[contains(@aria-label,'ttach') or contains(@name,'ttach') or contains(@data-automationid,'ttach')]"
                    )
                    driver.execute_script("arguments[0].click();", attach_btn)
                    attach_found = True
                    time.sleep(1)
                except Exception:
                    _screenshot(driver, "attach_btn_not_found")

            try:
                file_input = wait.until(EC.presence_of_element_located(
                    (By.CSS_SELECTOR, "input[type='file'][accept*='.pdf'], input[type='file']:not([accept*='image'])")
                ))
            except Exception:
                try:
                    file_inputs = driver.find_elements(By.CSS_SELECTOR, "input[type='file']")
                    file_input = None
                    for fi in file_inputs:
                        accept = fi.get_attribute("accept") or ""
                        if "image" not in accept.lower():
                            file_input = fi
                            break
                    if not file_input and file_inputs:
                        file_input = file_inputs[-1]
                except Exception:
                    file_input = None

            if file_input:
                file_input.send_keys("\n".join(valid_attachments))
                time.sleep(2)
                _screenshot(driver, "after_upload")
            else:
                _screenshot(driver, "upload_failed")

    try:
        send = wait.until(EC.element_to_be_clickable((By.CSS_SELECTOR, '[data-automationid="compose-send-button"]')))
        send.click()
    except Exception:
        send_btns = driver.find_elements(By.CSS_SELECTOR, 'button[aria-label*="Send"]')
        for btn in send_btns:
            try:
                aria = btn.get_attribute("aria-label") or ""
                if aria.lower().startswith("send") and btn.is_displayed():
                    btn.click()
                    break
            except Exception:
                pass
        else:
            raise Exception("No valid send button found")
    time.sleep(2)

    compose_still_open = False
    try:
        compose_elements = driver.find_elements(By.CSS_SELECTOR, '[data-automationid="compose-send-button"]')
        if compose_elements:
            for el in compose_elements:
                if el.is_displayed():
                    compose_still_open = True
                    break
    except Exception:
        pass

    if compose_still_open:
        try:
            error_elements = driver.find_elements(By.CSS_SELECTOR, '[role="alert"], .ms-MessageBar--error')
            if error_elements:
                error_text = error_elements[0].text
                _screenshot(driver, "send_error")
                _discard_compose(driver)
                raise Exception(f"Send failed with error: {error_text}")
        except Exception as e:
            if "Send failed" in str(e):
                raise

        _screenshot(driver, "compose_still_open")
        _discard_compose(driver)
        raise Exception("Send button clicked but compose window still open - email may not have sent")


def check_login():
    try:
        driver = _get_or_create_driver(headless=True)
        driver.get(OWA_URL)
        time.sleep(3)
        logged_in = _is_logged_in(driver)
        if not logged_in:
            close_session()
        return logged_in, "OK" if logged_in else "Not logged in"
    except Exception as e:
        close_session()
        return False, str(e)


def get_account_email():
    try:
        driver = _get_or_create_driver(headless=True)
        driver.get(OWA_URL)
        time.sleep(3)
        account = ""
        if _is_logged_in(driver):
            try:
                from selenium.webdriver.common.by import By
                el = driver.find_element(By.CSS_SELECTOR, '[data-automationid="masthead-account-button"]')
                account = el.get_attribute("aria-label") or el.text or ""
            except Exception:
                pass
        return True, account.strip() if account else "Connected"
    except Exception as e:
        close_session()
        return False, str(e)


def send_email_in_process(recipient, subject, body, attachments=None):
    driver = None
    try:
        driver = _get_or_create_driver(headless=True)
        driver.get(OWA_URL)

        if not _wait_for_login(driver, max_wait=15):
            close_session()
            logger.info("Headless login failed, trying non-headless mode")
            driver = _get_or_create_driver(headless=False)
            driver.get(OWA_URL)

            if not _wait_for_login(driver, max_wait=30):
                _screenshot(driver, "not_logged_in")
                close_session()
                return False, "Not logged in to Outlook"

        _compose_and_send(driver, recipient, subject, body, attachments)
        return True, "Sent"
    except Exception as e:
        logger.error(f"send_email_in_process failed: {e}")
        _screenshot(driver, "send_crash") if driver else None
        close_session()
        return False, str(e)


def cmd_open():
    try:
        import subprocess
        chrome_path = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
        os.makedirs(PROFILE_DIR, exist_ok=True)
        proc = subprocess.Popen([
            chrome_path,
            f"--user-data-dir={PROFILE_DIR}",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-features=TranslateUI",
            OWA_URL,
        ])
        proc.wait()
        return 0
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: _browser_send.py <check|open|send|email> [payload]", file=sys.stderr)
        sys.exit(1)

    cmd = sys.argv[1]

    if cmd == "open":
        sys.exit(cmd_open())
    elif cmd == "check":
        ok, msg = check_login()
        if ok:
            print("OK")
        sys.exit(0 if ok else 1)
    elif cmd == "email":
        ok, msg = get_account_email()
        if ok:
            print(msg)
        sys.exit(0)
    elif cmd == "send":
        payload = json.loads(sys.argv[2])
        ok, msg = send_email_in_process(
            payload["to"], payload["subject"], payload["body"],
            payload.get("attachments", [])
        )
        if not ok:
            print(msg, file=sys.stderr)
        sys.exit(0 if ok else 1)
    else:
        print(f"Unknown command: {cmd}", file=sys.stderr)
        sys.exit(1)
