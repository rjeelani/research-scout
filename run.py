#!/usr/bin/env python3
"""
research-scout — autonomous research email automation.

Usage:
    python run.py                  Run full pipeline once
    python run.py --daemon         Run continuously on a schedule
    python run.py --enrich         Just enrich PIs with publications
    python run.py --send           Just send pending drafts
    python run.py --followups      Just send due follow-ups
    python run.py --replies        Just check for replies
    python run.py --status         Show pipeline stats
    python run.py --test           Send one test email to your Gmail
    python run.py --config         Show current config
"""

import os
import sys
import json
import argparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich.text import Text
from rich.columns import Columns
from rich import box

console = Console()


def _header():
    console.print()
    console.print(
        Panel(
            "[bold cyan]Research Scout[/bold cyan] [dim]v1.0[/dim]\n"
            "[dim]Autonomous Research Email Automation[/dim]",
            border_style="cyan",
            padding=(0, 2),
        )
    )


def _success(msg):
    console.print(f"  [green]{msg}[/green]")


def _error(msg):
    console.print(f"  [red]{msg}[/red]")


def _info(msg):
    console.print(f"  [dim]{msg}[/dim]")


def _warn(msg):
    console.print(f"  [yellow]{msg}[/yellow]")


def cmd_enrich_burst(args):
    """Run PubMed burst enrichment for remaining PIs."""
    _header()
    from automation import setup_logging, run_enrichment_burst
    from config import LOG_FILE, LOG_LEVEL
    setup_logging(LOG_FILE, LOG_LEVEL)

    from database import init_db
    init_db()

    batch = args.batch or 200
    console.print(f"\n  [bold]Running PubMed burst enrichment ([cyan]{batch}[/cyan] PIs)...[/bold]\n")

    with console.status("[bold cyan]Running burst enrichment..."):
        results = run_enrichment_burst(batch_size=batch)

    table = Table(box=box.ROUNDED, border_style="cyan")
    table.add_column("Metric", style="bold")
    table.add_column("Count", justify="right")
    table.add_row("Total PIs", str(results.get("total", 0)))
    table.add_row("Enriched", f"[green]{results.get('enriched', 0)}[/green]")
    table.add_row("Publications", f"[cyan]{results.get('publications', 0)}[/cyan]")
    table.add_row("Failed", f"[red]{results.get('failed', 0)}[/red]")
    console.print(table)


def cmd_discover_emails(args):
    """Run email discovery for PIs with missing emails."""
    _header()
    from automation import setup_logging
    from config import LOG_FILE, LOG_LEVEL
    setup_logging(LOG_FILE, LOG_LEVEL)

    from database import init_db
    init_db()

    batch = args.batch or 100
    console.print(f"\n  [bold]Running email discovery ([cyan]{batch}[/cyan] PIs)...[/bold]\n")

    with console.status("[bold cyan]Discovering emails..."):
        from email_discovery import EmailDiscovery
        discovery = EmailDiscovery()
        results = discovery.run_batch(limit=batch)

    table = Table(box=box.ROUNDED, border_style="cyan")
    table.add_column("Metric", style="bold")
    table.add_column("Count", justify="right")
    table.add_row("Total PIs", str(results.get("total", 0)))
    table.add_row("Emails found", f"[green]{results.get('emails_found', 0)}[/green]")
    table.add_row("Skipped", str(results.get("skipped", 0)))
    table.add_row("Failed", f"[red]{results.get('failed', 0)}[/red]")
    console.print(table)


def cmd_linkedin(args):
    """Run LinkedIn scraping for industry contacts."""
    _header()
    from automation import setup_logging
    from config import LOG_FILE, LOG_LEVEL
    setup_logging(LOG_FILE, LOG_LEVEL)

    from database import init_db
    init_db()

    console.print(f"\n  [bold]Running LinkedIn scraping...[/bold]\n")

    with console.status("[bold cyan]Scraping LinkedIn..."):
        from linkedin_scraper import LinkedInScraper
        scraper = LinkedInScraper()
        results = scraper.scrape_all()

    if results.get("skipped"):
        _warn(f"LinkedIn scraping skipped: {results['reason']}")
        return

    table = Table(box=box.ROUNDED, border_style="cyan")
    table.add_column("Metric", style="bold")
    table.add_column("Count", justify="right")
    table.add_row("Queries", str(results.get("queries", 0)))
    table.add_row("Profiles", str(results.get("profiles", 0)))
    table.add_row("Emails found", f"[green]{results.get('emails_found', 0)}[/green]")
    console.print(table)


def cmd_hospital_programs(args):
    """Scrape hospital program coordinators."""
    _header()
    from automation import setup_logging
    from config import LOG_FILE, LOG_LEVEL
    setup_logging(LOG_FILE, LOG_LEVEL)

    from database import init_db
    init_db()

    console.print(f"\n  [bold]Scraping hospital programs...[/bold]\n")

    with console.status("[bold cyan]Scraping hospital programs..."):
        from scraper.hospital_programs_full import HospitalProgramsScraper
        scraper = HospitalProgramsScraper()
        results = scraper.scrape_all()

    table = Table(box=box.ROUNDED, border_style="cyan")
    table.add_column("Metric", style="bold")
    table.add_column("Count", justify="right")
    table.add_row("Programs scraped", str(results.get("scraped", 0)))
    table.add_row("Found", f"[green]{results.get('found', 0)}[/green]")
    table.add_row("Emails", f"[cyan]{results.get('emails', 0)}[/cyan]")
    console.print(table)


def cmd_report(args):
    """Generate and send daily report."""
    _header()
    from automation import setup_logging
    from config import LOG_FILE, LOG_LEVEL
    setup_logging(LOG_FILE, LOG_LEVEL)

    from database import init_db
    init_db()

    console.print(f"\n  [bold]Generating daily report...[/bold]\n")

    from reporter import DailyReporter
    reporter = DailyReporter()
    report = reporter.generate_report()

    console.print(Panel(report, border_style="cyan", title="Daily Report"))

    if not args.dry_run:
        with console.status("[bold cyan]Sending report..."):
            reporter.send_report(report)
        _success("Report sent")


def cmd_decision_log(args):
    """Show recent decisions."""
    _header()
    from database import init_db
    init_db()

    from decision_log import get_recent_decisions

    decisions = get_recent_decisions(limit=args.limit)

    if not decisions:
        _info("No recent decisions found.")
        return

    table = Table(box=box.ROUNDED, border_style="cyan", title=f"Last {len(decisions)} Decisions")
    table.add_column("Time", style="dim")
    table.add_column("Action", style="bold")
    table.add_column("PI")
    table.add_column("Score")
    table.add_column("Reason")

    action_colors = {
        "sent": "green",
        "skipped": "yellow",
        "drafted": "cyan",
        "failed": "red",
        "reply_classified": "blue",
    }

    for d in decisions:
        color = action_colors.get(d["action"], "white")
        table.add_row(
            d["created_at"][:16] if d["created_at"] else "",
            f"[{color}]{d['action']}[/{color}]",
            d["investigator_name"] or "",
            str(d["score"]) if d["score"] else "",
            (d["reason"][:50] + "...") if d["reason"] and len(d["reason"]) > 50 else (d["reason"] or ""),
        )

    console.print(table)


def cmd_auth_check(args):
    """Check Outlook session health."""
    _header()
    from database import init_db
    init_db()

    from auth_manager import AuthManager
    auth = AuthManager()
    status = auth.get_auth_status()

    table = Table(box=box.ROUNDED, border_style="cyan", title="Auth Status")
    table.add_column("Metric", style="bold")
    table.add_column("Value")

    color = "green" if status["session_valid"] else "red"
    table.add_row("Session valid", f"[{color}]{status['session_valid']}[/{color}]")
    table.add_row("Reauth pending", f"[yellow]{status['reauth_pending']}[/yellow]")
    table.add_row("Last check", status["last_check"] or "Never")
    table.add_row("Token age", f"{status.get('token_age_hours', 'N/A')}h" if status.get('token_age_hours') else "N/A")

    console.print(table)


def cmd_setup_gmail(args):
    """One-time Gmail OAuth consent flow."""
    _header()

    import gmail_sender

    creds_path, token_path = gmail_sender._get_paths()
    console.print(f"\n  [bold]Gmail OAuth Setup[/bold]\n")
    console.print(f"  Credentials: {creds_path}")
    console.print(f"  Token:       {token_path}")

    if not os.path.isfile(creds_path):
        _error(f"Credentials file not found: {creds_path}")
        console.print("  Download it from Google Cloud Console > APIs & Services > Credentials")
        console.print("  and place it at the path above.")
        return

    if os.path.isfile(token_path):
        console.print(f"\n  [yellow]Token already exists at {token_path}[/yellow]")
        console.print("  If you want to re-authenticate, delete that file first.\n")
        return

    console.print("\n  A browser window will open for Google OAuth consent.")
    console.print("  Sign in with your Gmail account and grant access.\n")

    ok, msg = gmail_sender.setup_oauth()
    if ok:
        _success(msg)
        console.print(f"  Token saved to: {token_path}")
        console.print("  The token will auto-refresh on subsequent runs.\n")
    else:
        _error(msg)


def cmd_import_sent(args):
    """Import sent emails CSV to mark PIs as contacted."""
    _header()
    from database import init_db
    init_db()

    csv_path = args.import_sent
    if not os.path.isfile(csv_path):
        _error(f"File not found: {csv_path}")
        return

    with open(csv_path, "r", encoding="utf-8-sig") as f:
        content = f.read()

    from outlook_import import import_outlook_csv
    matched, total = import_outlook_csv(content)

    if matched > 0:
        _success(f"Matched and marked {matched} PIs as contacted (out of {total} email entries)")
    else:
        _warn(f"No matches found among {total} email entries")


def cmd_watchdog(args):
    """Start watchdog to monitor daemon."""
    _header()
    from config import DATA_DIR

    pid_file = os.path.join(DATA_DIR, "daemon.pid")
    if not os.path.exists(pid_file):
        _error("No daemon PID file found. Start daemon first with: python run.py --daemon")
        return

    with open(pid_file) as f:
        pid = f.read().strip()

    console.print(f"\n  [bold]Monitoring daemon PID [cyan]{pid}[/cyan]...[/bold]\n")
    console.print("  [dim]Press Ctrl+C to stop[/dim]\n")

    import subprocess
    try:
        subprocess.run(["powershell", "-ExecutionPolicy", "Bypass", "-File", "watchdog.ps1", str(pid)])
    except KeyboardInterrupt:
        _info("Watchdog stopped")


def cmd_run(args):
    """Run full pipeline once."""
    _header()
    from automation import run_once, setup_logging
    from config import LOG_FILE, LOG_LEVEL
    setup_logging(LOG_FILE, LOG_LEVEL)

    with console.status("[bold cyan]Running automation cycle..."):
        results = run_once()

    _print_results(results)


def cmd_daemon(args):
    """Run automation loop continuously."""
    _header()
    from config import DAEMON_INTERVAL_MINUTES
    interval = args.interval or DAEMON_INTERVAL_MINUTES

    console.print(
        Panel(
            f"[bold]Starting daemon[/bold]\n\n"
            f"  Interval:  [cyan]{interval} minutes[/cyan]\n"
            f"  Log file:  [dim]data/automation.log[/dim]\n\n"
            f"  [dim]Press Ctrl+C to stop gracefully[/dim]",
            border_style="green",
            padding=(0, 2),
        )
    )

    from automation import run_daemon
    run_daemon(interval_minutes=interval)


def cmd_enrich(args):
    """Enrich PIs with publications, profiles, availability."""
    _header()
    from automation import setup_logging
    from config import LOG_FILE, LOG_LEVEL, ENRICHMENT_BATCH_SIZE
    setup_logging(LOG_FILE, LOG_LEVEL)

    from database import init_db
    init_db()

    batch = args.batch or ENRICHMENT_BATCH_SIZE

    console.print(f"\n  [bold]Enriching [cyan]{batch}[/cyan] PIs...[/bold]\n")

    from orchestrator import enrich_pis

    with console.status("[bold cyan]Running enrichment..."):
        results = enrich_pis(batch_size=batch)

    table = Table(box=box.ROUNDED, border_style="cyan")
    table.add_column("Source", style="bold")
    table.add_column("Enriched", justify="right", style="green")
    table.add_row("PubMed", str(results["pubmed"]))
    table.add_row("Profiles", str(results["profiles"]))
    table.add_row("Availability", str(results["availability"]))
    table.add_row("Total", str(sum(results.values())), style="bold")
    console.print(table)


def cmd_send(args):
    """Send pending draft emails — delegates to orchestrator safety path."""
    _header()
    from automation import setup_logging
    from config import LOG_FILE, LOG_LEVEL
    setup_logging(LOG_FILE, LOG_LEVEL)

    from database import init_db
    init_db()

    from orchestrator import _auto_send_draft, _is_kill_switch_active, _is_in_human_approval_queue, _check_session_before_send
    from rate_limiter import check_rate_limit
    from database import get_connection, get_investigator

    if _is_kill_switch_active():
        _error("Kill-switch active. Remove data/kill_switch to resume.")
        return

    if _is_in_human_approval_queue():
        _warn("In human-approval queue — proceeding with manual send")

    if not _check_session_before_send():
        from config import SAFE_MODE
        if SAFE_MODE:
            _warn("Session check failed — will attempt send via browser (you may need to log in)")
        else:
            _error("Session invalid — reauth needed.")
            return

    conn = get_connection()
    c = conn.cursor()

    if args.draft_id:
        c.execute(
            """SELECT ed.id, ed.recipient_name, ed.recipient_email, ed.subject,
                      ed.draft_text, ed.email_source, ed.confidence_score,
                      p.investigator_id
               FROM email_drafts ed
               LEFT JOIN pipeline_status p ON ed.recipient_id = p.investigator_id
               WHERE ed.id = ? AND ed.status = 'draft'""",
            (args.draft_id,),
        )
    else:
        c.execute(
            """SELECT ed.id, ed.recipient_name, ed.recipient_email, ed.subject,
                      ed.draft_text, ed.email_source, ed.confidence_score,
                      p.investigator_id
               FROM email_drafts ed
               LEFT JOIN pipeline_status p ON ed.recipient_id = p.investigator_id
               WHERE ed.status = 'draft' LIMIT ?""",
            (args.limit,),
        )
    drafts = c.fetchall()
    conn.close()

    if not drafts:
        _warn("No pending drafts.")
        return

    console.print(f"\n  [bold]Sending [cyan]{len(drafts)}[/cyan] drafts (via safe path)...[/bold]\n")

    table = Table(box=box.ROUNDED, border_style="cyan")
    table.add_column("#", style="dim", width=3)
    table.add_column("Recipient", style="bold")
    table.add_column("Email")
    table.add_column("Source", style="dim")
    table.add_column("Status", justify="center")

    sent = 0
    for i, draft in enumerate(drafts, 1):
        rate_ok, rate_msg = check_rate_limit()
        if not rate_ok:
            _warn(f"Rate limit reached: {rate_msg}")
            break

        email_source = draft["email_source"] or ""
        if not args.force and email_source in ("institutional_pattern", "personal_or_non_academic"):
            table.add_row(str(i), draft["recipient_name"], draft["recipient_email"],
                         f"[dim]{email_source}[/dim]", "[yellow]Skipped (unverified)[/yellow]")
            continue

        from email_discovery import _is_institutional_email
        if not args.force and not _is_institutional_email(draft["recipient_email"]):
            table.add_row(str(i), draft["recipient_name"], draft["recipient_email"],
                         f"[dim]{email_source}[/dim]", "[yellow]Skipped (non-institutional)[/yellow]")
            continue

        draft_confidence = draft["confidence_score"] or 0
        if not args.force and draft_confidence < 0.55:
            table.add_row(str(i), draft["recipient_name"], draft["recipient_email"],
                         f"[dim]{email_source}[/dim]", f"[yellow]Skipped (confidence {draft_confidence:.2f} < 0.55)[/yellow]")
            continue

        from database import claim_draft_for_sending, mark_draft_sent, mark_draft_failed
        claimed = claim_draft_for_sending(draft["id"], sent_by="cmd_send")
        if not claimed:
            table.add_row(str(i), draft["recipient_name"], draft["recipient_email"],
                         f"[dim]{email_source}[/dim]", "[yellow]Already claimed[/yellow]")
            continue

        from email_sender import send_email
        from config import RESUME_PATH, TRANSCRIPT_PATH
        attachments = [p for p in [RESUME_PATH, TRANSCRIPT_PATH] if os.path.isfile(p)]

        ok, msg = send_email(draft["recipient_name"], draft["recipient_email"], draft["subject"], draft["draft_text"], attachments=attachments)

        inv_id = draft["investigator_id"]

        if ok:
            mark_draft_sent(draft["id"])

            if inv_id:
                from database import update_pipeline_status, log_email_event, init_pipeline_status
                from datetime import date
                init_pipeline_status(inv_id)
                update_pipeline_status(inv_id, "contacted", date_contacted=date.today().isoformat())
                log_email_event(inv_id, "sent", metadata={"draft_id": draft["id"], "subject": draft["subject"], "sent_by": "cmd_send"})

                from followup_scheduler import schedule_initial_followup
                from config import FOLLOWUP_INTERVAL_DAYS, FOLLOWUP_MAX
                schedule_initial_followup(inv_id, date.today().isoformat(), FOLLOWUP_INTERVAL_DAYS, FOLLOWUP_MAX)

            table.add_row(str(i), draft["recipient_name"], draft["recipient_email"],
                         f"[dim]{email_source}[/dim]", "[green]Sent[/green]")
            sent += 1
        else:
            mark_draft_failed(draft["id"])

            if inv_id:
                from database import log_email_event, init_pipeline_status
                init_pipeline_status(inv_id)
                log_email_event(inv_id, "send_failed", metadata={"draft_id": draft["id"], "subject": draft["subject"], "error": msg, "sent_by": "cmd_send"})

            table.add_row(str(i), draft["recipient_name"], draft["recipient_email"],
                         f"[dim]{email_source}[/dim]", f"[red]Failed: {msg[:30]}[/red]")

    console.print(table)
    console.print(f"\n  [bold]Result: [green]{sent}[/green] sent / [red]{len(drafts) - sent}[/red] skipped/failed[/bold]\n")


def cmd_followups(args):
    """Send due follow-up emails."""
    _header()
    from automation import setup_logging
    from config import LOG_FILE, LOG_LEVEL
    setup_logging(LOG_FILE, LOG_LEVEL)

    from database import init_db
    init_db()

    from orchestrator import process_followups

    with console.status("[bold cyan]Processing follow-ups..."):
        results = process_followups()

    table = Table(box=box.ROUNDED, border_style="cyan")
    table.add_column("Metric", style="bold")
    table.add_column("Count", justify="right")
    table.add_row("Due", str(results["total_due"]))
    table.add_row("Sent", f"[green]{results['sent']}[/green]")
    table.add_row("Skipped", f"[yellow]{results['skipped']}[/yellow]")
    table.add_row("Failed", f"[red]{results['failed']}[/red]")
    console.print(table)


def cmd_replies(args):
    """Check for replies."""
    _header()
    from automation import setup_logging
    from config import LOG_FILE, LOG_LEVEL
    setup_logging(LOG_FILE, LOG_LEVEL)

    from database import init_db
    init_db()

    from orchestrator import check_replies

    with console.status("[bold cyan]Checking for replies..."):
        replies = check_replies()

    if not replies:
        _info("No new replies found.")
        return

    table = Table(box=box.ROUNDED, border_style="cyan", title=f"[bold]{len(replies)}[/bold] replies found")
    table.add_column("Professor", style="bold")
    table.add_column("Subject")
    table.add_column("Classification", justify="center")

    class_colors = {
        "positive": "green",
        "likely_positive": "green",
        "negative": "red",
        "likely_negative": "red",
        "neutral": "yellow",
        "auto_reply": "dim",
    }

    for r in replies:
        cls = r["classification"]
        color = class_colors.get(cls, "white")
        table.add_row(r["investigator_name"], r["subject"], f"[{color}]{cls}[/{color}]")

    console.print(table)


def cmd_status(args):
    """Show pipeline status."""
    _header()
    from database import init_db
    init_db()

    from automation import get_status
    from orchestrator import get_orchestrator_status
    from rate_limiter import get_daily_send_count, get_hourly_send_count

    status = get_orchestrator_status()

    # Main metrics
    metrics = Table(box=box.SIMPLE, padding=(0, 2))
    metrics.add_column("Metric", style="bold")
    metrics.add_column("Value", justify="right")
    metrics.add_row("[cyan]Total PIs[/cyan]", str(status["total_investigators"]))
    metrics.add_row("[cyan]PIs with emails[/cyan]", str(status["total_emails"]))
    metrics.add_row("[cyan]Publications[/cyan]", str(status["total_publications"]))
    metrics.add_row("", "")
    metrics.add_row("[green]Contacted[/green]", str(status["contacted"]))
    metrics.add_row("[green]Replied[/green]", str(status["replied"]))
    metrics.add_row("[yellow]Pending drafts[/yellow]", str(status["pending_drafts"]))
    metrics.add_row("[red]Failed[/red]", str(status["failed_emails"]))
    metrics.add_row("", "")
    metrics.add_row("[bold]Conversion rate[/bold]", f"[bold]{status['conversion_rate']}%[/bold]")

    console.print(metrics)

    # Rate limits
    daily = get_daily_send_count()
    hourly = get_hourly_send_count()

    from config import MAX_EMAILS_PER_DAY, MAX_EMAILS_PER_HOUR
    rate_table = Table(box=box.SIMPLE, padding=(0, 2))
    rate_table.add_column("Rate Limit", style="bold")
    rate_table.add_column("Used", justify="right")
    rate_table.add_column("Max", justify="right")
    rate_table.add_row("Daily sends", f"[{'red' if daily >= MAX_EMAILS_PER_DAY else 'green'}]{daily}[/]", str(MAX_EMAILS_PER_DAY))
    rate_table.add_row("Hourly sends", f"[{'red' if hourly >= MAX_EMAILS_PER_HOUR else 'green'}]{hourly}[/]", str(MAX_EMAILS_PER_HOUR))

    console.print(rate_table)

    # Daemon state
    from automation import _load_state
    from config import DATA_DIR
    state = _load_state(os.path.join(DATA_DIR, "automation_state.json"))
    if state.get("last_cycle"):
        daemon_table = Table(box=box.SIMPLE, padding=(0, 2))
        daemon_table.add_column("Daemon", style="bold")
        daemon_table.add_column("Value", justify="right")
        daemon_table.add_row("Cycles completed", str(state["cycles_completed"]))
        daemon_table.add_row("Last cycle", str(state["last_cycle"]))
        daemon_table.add_row("Total auto-sent", str(state["total_sent"]))
        daemon_table.add_row("Total replies", str(state["total_replies"]))
        console.print(daemon_table)

    console.print()


def cmd_test(args):
    """Send one test email to your Gmail."""
    _header()
    from automation import setup_logging
    from config import LOG_FILE, LOG_LEVEL, TEST_EMAIL, CONTACT_NAME
    setup_logging(LOG_FILE, LOG_LEVEL)

    from database import init_db
    init_db()

    console.print(f"\n  [bold]Sending test email to [cyan]{TEST_EMAIL}[/cyan]...[/bold]\n")

    from browser_email import send_email
    from config import RESUME_PATH, TRANSCRIPT_PATH

    attachments = [p for p in [RESUME_PATH, TRANSCRIPT_PATH] if os.path.isfile(p)]

    subject = "Research Scout - Test Email"
    body = (
        f"Hi {CONTACT_NAME.split()[0]},\n\n"
        f"This is a test email from Research Scout to verify that email sending is working correctly.\n\n"
        f"If you received this, the automation system is ready to go.\n\n"
        f"Best,\nResearch Scout"
    )

    with console.status("[bold cyan]Sending..."):
        ok, msg = send_email(TEST_EMAIL, subject, body, attachments=attachments)

    if ok:
        _success(f"Test email sent to {TEST_EMAIL}")
        _success(f"Attachments: {len(attachments)} files")
    else:
        _error(f"Failed: {msg}")

    console.print()


def cmd_config(args):
    """Show current configuration."""
    _header()
    from config import get_config
    config = get_config()

    table = Table(box=box.ROUNDED, border_style="cyan", title="Configuration")
    table.add_column("Setting", style="bold")
    table.add_column("Value")

    skip = {"data_dir", "resume_path", "transcript_path", "db_path", "contact_phone", "contact_student_number"}
    for key, value in sorted(config.items()):
        if key in skip:
            continue
        if isinstance(value, bool):
            color = "green" if value else "red"
            table.add_row(key, f"[{color}]{value}[/{color}]")
        elif isinstance(value, list):
            table.add_row(key, ", ".join(str(v) for v in value))
        else:
            table.add_row(key, str(value))

    console.print(table)
    console.print()


def _print_results(results):
    """Print automation cycle results with rich formatting."""
    console.print()
    console.print(
        Panel(
            f"[bold]Cycle Results[/bold] [dim]{results['timestamp']}[/dim]",
            border_style="cyan",
        )
    )

    # Replies
    replies = results.get("replies", [])
    if replies:
        table = Table(box=box.ROUNDED, border_style="green", title="Replies Processed")
        table.add_column("Professor", style="bold")
        table.add_column("Classification")
        for r in replies:
            cls = r["classification"]
            color = "green" if "positive" in cls else "red" if "negative" in cls else "yellow"
            table.add_row(r["investigator_name"], f"[{color}]{cls}[/{color}]")
        console.print(table)
    else:
        _info("No new replies")

    # Follow-ups
    followups = results.get("followups", {})
    if followups.get("total_due", 0) > 0:
        console.print(
            f"  [bold]Follow-ups:[/bold] [green]{followups['sent']}[/green] sent / {followups['total_due']} due"
        )
    else:
        _info("No follow-ups due")

    # Enrichment
    enrichment = results.get("enrichment", {})
    total = sum(enrichment.values())
    if total > 0:
        console.print(
            f"  [bold]Enrichment:[/bold] {enrichment['pubmed']} PubMed, {enrichment['profiles']} profiles, {enrichment['availability']} availability"
        )

    # Generation
    gen = results.get("generation", {})
    if gen:
        table = Table(box=box.ROUNDED, border_style="cyan", title="Email Generation")
        table.add_column("Metric", style="bold")
        table.add_column("Count", justify="right")
        table.add_row("Generated", str(gen.get("generated", 0)))
        table.add_row("Sent", f"[green]{gen.get('sent', 0)}[/green]")
        table.add_row("Drafts", f"[yellow]{gen.get('drafts', 0)}[/yellow]")
        table.add_row("Failed", f"[red]{gen.get('failed', 0)}[/red]")
        table.add_row("Skipped", str(gen.get("skipped", 0)))
        console.print(table)
    elif not replies and followups.get("total_due", 0) == 0 and total == 0:
        _info("Nothing to do this cycle")

    console.print()


def main():
    parser = argparse.ArgumentParser(
        description="[bold cyan]Research Scout[/bold cyan] - autonomous research email automation",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  python run.py                    Run full pipeline once\n"
            "  python run.py --daemon           Run continuously\n"
            "  python run.py --daemon --interval 15   Run every 15 minutes\n"
            "  python run.py --enrich --batch 100     Enrich 100 PIs\n"
            "  python run.py --send --limit 5         Send up to 5 drafts\n"
            "  python run.py --status                 Show pipeline stats\n"
            "  python run.py --test                   Send test email\n"
        ),
    )

    parser.add_argument("--daemon", action="store_true", help="Run automation loop continuously")
    parser.add_argument("--interval", type=int, default=None, help="Daemon interval in minutes")
    parser.add_argument("--enrich", action="store_true", help="Enrich PIs with publications")
    parser.add_argument("--batch", type=int, default=None, help="Batch size for enrichment")
    parser.add_argument("--send", action="store_true", help="Send pending draft emails")
    parser.add_argument("--force", action="store_true", help="Bypass institutional email and confidence gates (for testing)")
    parser.add_argument("--draft-id", type=int, default=None, help="Send a specific draft by ID")
    parser.add_argument("--limit", type=int, default=10, help="Max emails to send")
    parser.add_argument("--followups", action="store_true", help="Send due follow-ups")
    parser.add_argument("--replies", action="store_true", help="Check for replies")
    parser.add_argument("--status", action="store_true", help="Show pipeline status")
    parser.add_argument("--test", action="store_true", help="Send test email")
    parser.add_argument("--config", action="store_true", help="Show current config")
    parser.add_argument("--dry-run", action="store_true", help="Dry run mode")
    parser.add_argument("--enrich-burst", action="store_true", help="Run PubMed burst enrichment")
    parser.add_argument("--discover-emails", action="store_true", help="Discover emails for PIs")
    parser.add_argument("--linkedin", action="store_true", help="Scrape LinkedIn for industry contacts")
    parser.add_argument("--hospital-programs", action="store_true", help="Scrape hospital programs")
    parser.add_argument("--report", action="store_true", help="Generate and send daily report")
    parser.add_argument("--decision-log", action="store_true", help="Show recent decisions")
    parser.add_argument("--auth-check", action="store_true", help="Check Outlook session health")
    parser.add_argument("--setup-gmail", action="store_true", help="One-time Gmail OAuth setup")
    parser.add_argument("--import-sent", type=str, metavar="CSV_FILE", help="Import sent emails CSV to mark PIs as contacted")
    parser.add_argument("--watchdog", action="store_true", help="Start watchdog monitor")

    args = parser.parse_args()

    if args.daemon:
        cmd_daemon(args)
    elif args.enrich_burst:
        cmd_enrich_burst(args)
    elif args.discover_emails:
        cmd_discover_emails(args)
    elif args.linkedin:
        cmd_linkedin(args)
    elif args.hospital_programs:
        cmd_hospital_programs(args)
    elif args.report:
        cmd_report(args)
    elif args.decision_log:
        cmd_decision_log(args)
    elif args.auth_check:
        cmd_auth_check(args)
    elif args.setup_gmail:
        cmd_setup_gmail(args)
    elif args.import_sent:
        cmd_import_sent(args)
    elif args.watchdog:
        cmd_watchdog(args)
    elif args.enrich:
        cmd_enrich(args)
    elif args.send:
        cmd_send(args)
    elif args.followups:
        cmd_followups(args)
    elif args.replies:
        cmd_replies(args)
    elif args.status:
        cmd_status(args)
    elif args.test:
        cmd_test(args)
    elif args.config:
        cmd_config(args)
    else:
        cmd_run(args)


if __name__ == "__main__":
    main()
