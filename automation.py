import os
import sys
import time
import json
import logging
import signal
from datetime import datetime, timedelta

logger = logging.getLogger("automation")

_running = True


def _signal_handler(sig, frame):
    global _running
    logger.info("Shutdown signal received, stopping after current cycle...")
    _running = False


def setup_logging(log_file=None, log_level="INFO"):
    """Log to the console and a file. Safe to call more than once."""
    fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s", datefmt="%Y-%m-%d %H:%M:%S")
    root = logging.getLogger()
    root.setLevel(getattr(logging, log_level.upper(), logging.INFO))
    if not any(getattr(h, "_scout_console", False) for h in root.handlers):
        console = logging.StreamHandler(sys.stdout)
        console.setFormatter(fmt)
        console._scout_console = True
        root.addHandler(console)
    if log_file:
        path = os.path.abspath(log_file)
        if not any(getattr(h, "baseFilename", None) == path for h in root.handlers):
            os.makedirs(os.path.dirname(path), exist_ok=True)
            handler = logging.FileHandler(path, encoding="utf-8")
            handler.setFormatter(fmt)
            root.addHandler(handler)


def _hold_daemon_lock(data_dir, name="daemon.lock"):
    """Hold a lock file for as long as this process lives, so only one daemon runs.
    Returns the open file, or None if another daemon has it."""
    os.makedirs(data_dir, exist_ok=True)
    handle = open(os.path.join(data_dir, name), "a+")
    try:
        if os.name == "nt":
            import msvcrt
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        handle.close()
        return None
    return handle


def _load_state(state_path):
    if os.path.isfile(state_path):
        try:
            with open(state_path, "r") as f:
                return json.load(f)
        except Exception:
            pass
    return {
        "last_enrichment": None,
        "last_reply_check": None,
        "last_followup_check": None,
        "last_generate_cycle": None,
        "cycles_completed": 0,
        "total_sent": 0,
        "total_replies": 0,
    }


def _save_state(state_path, state):
    try:
        os.makedirs(os.path.dirname(state_path), exist_ok=True)
        with open(state_path, "w") as f:
            json.dump(state, f, indent=2, default=str)
    except Exception:
        pass


def run_once():
    """Run one full cycle: replies, follow-ups, enrichment, then new drafts."""
    from database import get_connection, init_db
    init_db()

    import config
    config.refresh()  # the Settings page may have changed since this process started
    from auth_manager import AuthManager
    from orchestrator import auto_generate_and_send, check_replies, enrich_pis, process_followups

    results = {"timestamp": datetime.now().isoformat(), "auth_status": "ok"}
    logger.info("=== Starting automation cycle ===")

    auth = AuthManager()
    if auth.check_session_health():
        auth.clear_reauth_flag()
    else:
        logger.warning("Email account is not connected: drafting works, sending does not")
        results["auth_status"] = "not connected"
        if not config.DRY_RUN:
            auth.notify_reauth_needed()

    # Replies first, so nobody who just answered gets a follow-up.
    results["replies"], replies_checked = check_replies()
    results["followups"] = process_followups(replies_checked)

    conn = get_connection()
    empty = conn.execute("SELECT COUNT(*) FROM investigators").fetchone()[0] == 0
    conn.close()
    if empty:
        logger.info("No PIs yet, running discovery first (this takes several minutes)")
        from scraper import run_discovery
        results["discovered"] = run_discovery()
    results["enrichment"] = enrich_pis()
    results["generation"] = auto_generate_and_send()
    if "error" in results["generation"]:
        logger.warning("Drafting stopped: %s", results["generation"]["error"])

    if config._config.get("daily_report_enabled", True) and \
            datetime.now().hour == config._config.get("daily_report_hour", 23):
        _send_daily_report_once(config.DATA_DIR)
    logger.info("=== Cycle complete ===")
    return results


def _send_daily_report_once(data_dir):
    stamp = os.path.join(data_dir, "last_report.txt")
    today = datetime.now().date().isoformat()
    if os.path.isfile(stamp) and open(stamp, encoding="utf-8").read().strip() == today:
        return
    from reporter import DailyReporter
    ok, message = DailyReporter().send_report()
    if ok:
        with open(stamp, "w", encoding="utf-8") as f:
            f.write(today)
    else:
        logger.warning("Daily report failed: %s", message)


def run_daemon(interval_minutes=None):
    """Run the automation loop continuously."""
    from config import DAEMON_INTERVAL_MINUTES, LOG_FILE, LOG_LEVEL, DATA_DIR

    if interval_minutes is None:
        interval_minutes = DAEMON_INTERVAL_MINUTES

    setup_logging(LOG_FILE, LOG_LEVEL)

    lock = _hold_daemon_lock(DATA_DIR)
    if lock is None:
        logger.error("Another daemon is already running")
        return False

    signal.signal(signal.SIGINT, _signal_handler)
    signal.signal(signal.SIGTERM, _signal_handler)

    state_path = os.path.join(DATA_DIR, "automation_state.json")
    state = _load_state(state_path)

    pid_path = os.path.join(DATA_DIR, "daemon.pid")
    try:
        os.makedirs(os.path.dirname(pid_path), exist_ok=True)
        with open(pid_path, "w") as f:
            f.write(str(os.getpid()))
    except Exception:
        pass

    logger.info(f"Starting daemon (interval: {interval_minutes} min)")
    logger.info(f"Log file: {LOG_FILE}")

    from database import init_db
    init_db()

    global _running
    while _running:
        try:
            results = run_once()

            state["cycles_completed"] += 1
            state["last_cycle"] = datetime.now().isoformat()

            gen = results.get("generation", {})
            state["total_sent"] += gen.get("sent", 0)
            state["total_replies"] += len(results.get("replies", []))

            _save_state(state_path, state)

        except Exception as e:
            logger.error(f"Cycle failed: {e}", exc_info=True)

        if not _running:
            break

        logger.info(f"Sleeping {interval_minutes} minutes until next cycle...")
        sleep_until = datetime.now() + timedelta(minutes=interval_minutes)
        while _running and datetime.now() < sleep_until:
            time.sleep(1)

    logger.info("Daemon stopped")
    _save_state(state_path, state)
    try:
        if os.path.isfile(pid_path):
            os.remove(pid_path)
    except Exception:
        pass
    lock.close()
    return True


def run_enrichment_burst(batch_size=200):
    """Look up papers for many PIs at once."""
    from database import get_connection
    from scraper.pubmed import enrich_with_pubmed

    def counts():
        conn = get_connection()
        row = conn.execute("SELECT COUNT(DISTINCT investigator_id), COUNT(*) FROM publications").fetchone()
        total = conn.execute("SELECT COUNT(*) FROM investigators").fetchone()[0]
        conn.close()
        return row[0], row[1], total

    _, papers_before, _ = counts()
    enriched = enrich_with_pubmed(batch_size=batch_size)
    with_papers, papers, total = counts()
    return {"total": total, "enriched": enriched, "publications": papers - papers_before,
            "without_papers": total - with_papers}


def get_status():
    """Get current pipeline status as a formatted string."""
    from orchestrator import get_orchestrator_status
    from database import get_connection

    status = get_orchestrator_status()

    conn = get_connection()
    c = conn.cursor()

    c.execute("SELECT COUNT(*) as cnt FROM email_events WHERE event_type = 'sent' AND event_date >= date('now', '-1 day')")
    sent_today = c.fetchone()["cnt"]

    c.execute("SELECT COUNT(*) as cnt FROM pipeline_status WHERE next_followup_date <= date('now') AND replied = 0 AND status = 'contacted'")
    due_followups = c.fetchone()["cnt"]

    c.execute("SELECT COUNT(*) as cnt FROM email_drafts WHERE status = 'draft'")
    pending_drafts = c.fetchone()["cnt"]

    conn.close()

    lines = [
        "Pipeline Status",
        "=" * 40,
        f"Total PIs:        {status['total_investigators']}",
        f"PIs with emails:  {status['total_emails']}",
        f"Publications:     {status['total_publications']}",
        "",
        f"Contacted:        {status['contacted']}",
        f"Replied:          {status['replied']}",
        f"Sent today:       {sent_today}/{status['sent_emails']} total sent",
        f"Pending drafts:   {pending_drafts}",
        f"Due follow-ups:   {due_followups}",
        f"Failed:           {status['failed_emails']}",
        "",
        f"Conversion rate:  {status['conversion_rate']}%",
    ]

    state_path = os.path.join(os.path.dirname(__file__), "data", "automation_state.json")
    state = _load_state(state_path)
    if state.get("last_cycle"):
        lines.extend([
            "",
            "Automation",
            "-" * 40,
            f"Cycles completed: {state['cycles_completed']}",
            f"Last cycle:       {state['last_cycle']}",
            f"Total auto-sent:  {state['total_sent']}",
            f"Total replies:    {state['total_replies']}",
        ])

    return "\n".join(lines)
