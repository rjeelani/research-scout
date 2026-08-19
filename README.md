# Research Scout

Autonomous research-opportunity pipeline: discovers principal investigators (PIs) at Canadian universities and hospitals, matches them to your research background, drafts personalized cold emails, and sends/manages outreach with follow-ups — all from one CLI or Streamlit dashboard.

Built to solve a real problem: cold-emailing dozens of labs by hand is slow and error-prone. This automates the whole funnel (discover → score → draft → send → follow up) while keeping human approval gates and safety limits in place.

## Highlights

- **Discovery** — Playwright/Puppeteer scrapers for faculty directories at UTSC, UTM, St. George, and hospital research programs; PubMed enrichment of publications; email discovery with institutional-address verification.
- **Matching & scoring** — Matches PIs to your research profile using configurable scoring weights (research fit, publications, availability, lab size, email confidence).
- **Drafting** — Academic email drafts generated with Ollama (local LLM) with template quality gates and confidence scores.
- **Delivery** — Gmail (OAuth) and Outlook sending, rate limiting, send windows, follow-up scheduling, reply detection, idempotency, and a kill-switch for safety.
- **Dashboard** — Streamlit UI (`app.py`) with pages for Discover, Review, Generate, Tracker, Import, Follow-Ups, and Analytics.
- **Tested** — 23 pytest test files covering scoring, matching, rate limiting, email generation, automation orchestration, and more.

## Quick Start

```bash
pip install -r requirements.txt
playwright install chromium
```

Set up config and OAuth:

```bash
# 1. Copy example configs and fill them in
cp config.example.json config.json      # your emails, thresholds, scoring weights
cp .env.example .env                    # your name / student number / contact email

# 2. One-time Gmail OAuth (creates data/gmail_token.json)
python run.py --setup-gmail
```

Run the full pipeline once:

```bash
python run.py                   # discovers → scores → drafts (dry-run by default)
python run.py --enrich          # fetch publications for PIs
python run.py --send            # send approved drafts
python run.py --followups       # send due follow-ups
python run.py --replies         # check inbox for replies
```

Run continuously on a schedule:

```bash
python run.py --daemon          # automation loop with safe defaults
```

Or launch the dashboard:

```bash
streamlit run app.py
```

## Project Layout

```
app.py                 Streamlit dashboard entry point
run.py                 CLI entry point (see python run.py --help)
config.py              Central config (loads config.json + .env)
config.example.json    Template for your settings (gitignored real one)
orchestrator.py        High-level pipeline orchestration
automation.py          Daemon loop, scheduling, watchdog
scraper/               Faculty-directory scrapers (Playwright + requests)
email_discovery.py     Institutional email discovery & verification
matching.py            Score PIs against your research profile
email_generator.py     Draft generation (Ollama LLM + templates)
gmail_sender.py        Gmail OAuth sending
outlook_*.py           Outlook Graph API sending/import
followup_*.py          Follow-up generation & scheduling
rate_limiter.py        Per-day/hour rate limits
database.py            SQLite persistence
decision_log.py        Log of every skip/send/draft decision
tests/                 pytest suite
```

## Configuration

All behavior is controlled by `config.json` + `.env`. Anything environment-specific or personal lives there only — nothing sensitive is hardcoded in source. Key settings:

- `dry_run` — `true` writes drafts without sending
- `auto_approve_threshold` — auto-approve drafts scoring at/above this
- `human_approval_required_first_n` — first N messages always require human review
- `safe_mode` / kill switch — fail-closed safety rails
- `scoring_weights` — tune how candidate PIs are ranked

## Safety Design

- Never sends more than `max_emails_per_day` / `max_emails_per_hour`
- Kill-switch file (`data/kill_switch`) halts the daemon immediately
- Human approval gate on the first messages
- Idempotency keys and a decisions log so nothing is sent twice or silently

## Tests

```bash
pytest -q
```

## Disclaimer

This tool automates personal research-lab outreach. Use it responsibly, follow recipient opt-out requests, and respect each institution's communication policies.