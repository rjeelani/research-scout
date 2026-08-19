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
    level = getattr(logging, log_level.upper(), logging.INFO)

    fmt = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    console = logging.StreamHandler(sys.stdout)
    console.setLevel(level)
    console.setFormatter(fmt)

    handlers = [console]

    if log_file:
        os.makedirs(os.path.dirname(log_file), exist_ok=True)
        file_handler = logging.FileHandler(log_file, encoding="utf-8")
        file_handler.setLevel(level)
        file_handler.setFormatter(fmt)
        handlers.append(file_handler)

    logging.basicConfig(level=level, handlers=handlers)


def _is_in_send_window():
    from config import SEND_WINDOW_ENABLED, SEND_WINDOW_HOURS, SEND_WINDOW_DAYS
    if not SEND_WINDOW_ENABLED:
        return True
    now = datetime.now()
    return now.weekday() in SEND_WINDOW_DAYS and now.hour in SEND_WINDOW_HOURS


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
    """Run one full automation cycle. Returns results dict."""
    from database import init_db
    init_db()

    from orchestrator import auto_generate_and_send, process_followups, check_replies, enrich_pis
    from config import DRY_RUN

    results = {
        "timestamp": datetime.now().isoformat(),
        "replies": [],
        "followups": {"sent": 0, "skipped": 0, "failed": 0, "total_due": 0},
        "enrichment": {"pubmed": 0, "profiles": 0, "availability": 0},
        "generation": {},
        "auth_status": "ok",
    }

    logger.info("=== Starting automation cycle ===")

    from auth_manager import AuthManager
    from config import SAFE_MODE
    auth = AuthManager()

    session_ok = auth.check_session_health()
    if not session_ok:
        if SAFE_MODE:
            logger.info("Headless session check failed (expected with UofT SSO) — safe_mode ON, continuing")
            session_ok = True
        else:
            logger.warning("OWA session expired — skipping email-sending stages")
            auth.notify_reauth_needed()
            results["auth_status"] = "expired"
    else:
        if auth.is_reauth_pending():
            auth.clear_reauth_flag()
            logger.info("Session restored — cleared reauth flag")

    logger.info("Checking for replies...")
    replies = check_replies()
    results["replies"] = replies
    if replies:
        logger.info(f"Processed {len(replies)} replies")
        for r in replies:
            logger.info(f"  {r['investigator_name']}: {r['classification']}")

    if session_ok:
        logger.info("Checking for due follow-ups...")
        followups = process_followups()
        results["followups"] = followups
        if followups["total_due"] > 0:
            logger.info(f"Follow-ups: {followups['sent']} sent, {followups['skipped']} skipped, {followups['failed']} failed")
    elif SAFE_MODE:
        logger.info("Session check skipped (safe_mode ON) — processing follow-ups")
        followups = process_followups()
        results["followups"] = followups
    else:
        logger.info("Skipping follow-ups (session expired)")

    logger.info("Enriching PIs...")
    enrichment = enrich_pis()
    results["enrichment"] = enrichment
    total_enriched = sum(enrichment.values())
    if total_enriched > 0:
        logger.info(f"Enriched: {enrichment['pubmed']} PubMed, {enrichment['profiles']} profiles, {enrichment['availability']} availability")

    from config import SAFE_MODE
    can_generate = session_ok and _is_in_send_window()
    if not can_generate and SAFE_MODE and not session_ok:
        logger.info("Session expired but safe_mode ON — generating drafts only (no sending)")
        can_generate = True

    if can_generate:
        logger.info("Generating emails...")
        generation = auto_generate_and_send(dry_run=DRY_RUN or not session_ok)
        results["generation"] = generation
        if "error" in generation:
            logger.warning(f"Generation error: {generation['error']}")
        else:
            logger.info(
                f"Generated: {generation['generated']}, "
                f"Sent: {generation['sent']}, "
                f"Drafts: {generation['drafts']}, "
                f"Failed: {generation['failed']}, "
                f"Skipped: {generation['skipped']}"
            )
    else:
        logger.info("Outside send window — skipping email generation")

    from config import _config
    daily_report_enabled = _config.get("daily_report_enabled", True)
    daily_report_hour = _config.get("daily_report_hour", 23)
    if daily_report_enabled and datetime.now().hour == daily_report_hour:
        try:
            from reporter import DailyReporter
            reporter = DailyReporter()
            reporter.send_report()
            logger.info("Daily report sent")
        except Exception as e:
            logger.warning(f"Daily report failed: {e}")

    logger.info("=== Cycle complete ===")
    return results


def run_daemon(interval_minutes=None):
    """Run the automation loop continuously."""
    from config import DAEMON_INTERVAL_MINUTES, LOG_FILE, LOG_LEVEL, DATA_DIR

    if interval_minutes is None:
        interval_minutes = DAEMON_INTERVAL_MINUTES

    setup_logging(LOG_FILE, LOG_LEVEL)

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


def run_enrichment_burst(batch_size=200, delay_seconds=1.5):
    """Large enrichment pass. Called automatically when enriched < 500 and last run > 2 hours ago."""
    from scraper.pubmed import enrich_with_pubmed, enrich_with_pubmed_burst
    from orchestrator import enrich_pis
    from database import get_connection

    logger.info(f"Starting enrichment burst (batch_size={batch_size})")

    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT COUNT(DISTINCT investigator_id) as cnt FROM publications")
    enriched_count = cursor.fetchone()["cnt"]
    cursor.execute("SELECT COUNT(*) as cnt FROM investigators")
    total_count = cursor.fetchone()["cnt"]
    conn.close()

    logger.info(f"Enrichment progress: {enriched_count}/{total_count} PIs enriched")

    if enriched_count < 500:
        logger.info("Running burst PubMed enrichment...")
        enriched = enrich_with_pubmed_burst(batch_size=batch_size, delay_seconds=delay_seconds)
        logger.info(f"Burst enriched {enriched} PIs")
        return {"pubmed_burst": enriched, "total_enriched": enriched_count + enriched}

    return {"pubmed_burst": 0, "total_enriched": enriched_count}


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
