# ResearchScout

Autonomous research-opportunity pipeline: discovers principal investigators (PIs) at Canadian universities and hospitals, matches them to your research background, drafts personalized cold emails, and sends/manages outreach with follow-ups — all from one CLI or Streamlit dashboard.

Built to solve a real problem: cold-emailing dozens of labs by hand is slow and error-prone. This automates the whole funnel (discover → score → draft → send → follow up) while keeping human approval gates and safety limits in place.

## Highlights

- **Discovery** — Playwright/Puppeteer scrapers for faculty directories at UTSC, UTM, St. George, and hospital research programs; PubMed enrichment of publications; email discovery with institutional-address verification.
- **Matching & scoring** — Matches PIs to your research profile using configurable scoring weights (research fit, publications, availability, lab size, email confidence).
- **Drafting** — Academic email drafts generated with Ollama (local LLM) with template quality gates and confidence scores.
- **Delivery** — Gmail (OAuth) and Outlook sending, rate limiting, send windows, follow-up scheduling, reply detection, idempotency, and a kill-switch for safety.
- **Dashboard** — Streamlit UI (`app.py`) with pages for Discover, Review, Generate, Tracker, Import, Follow-Ups, and Analytics.
- **Tested** — 23 pytest test files covering scoring, matching, rate limiting, email generation, automation orchestration, and more.

## Prerequisites

- **Python 3.10+**
- **SQLite** (bundled with Python)
- **Ollama** (optional, for LLM-powered email generation) — [Install Ollama](https://ollama.ai)
- **Playwright** (for browser-based scraping and email sending)

## Quick Start

```bash
# Clone the repository
git clone https://github.com/your-username/research-scout.git
cd research-scout

# Install dependencies
pip install -r requirements.txt
playwright install chromium
```

Set up configuration:

```bash
# 1. Copy example configs and fill in your details
cp .env.example .env                    # your name, student number, contact email
cp config.json.example config.json      # your email settings, thresholds, scoring weights

# 2. One-time Gmail OAuth (creates data/gmail_token.json)
python run.py --setup-gmail
```

Run the full pipeline:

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
orchestrator.py        High-level pipeline orchestration
automation.py          Daemon loop, scheduling, watchdog
scraper/               Faculty-directory scrapers (Playwright + requests)
  __init__.py          Discovery pipeline orchestrator
  base.py              HTTP utilities, rate limiting, text cleaning
  playwright_base.py   Playwright browser management
  utsc.py              UTSC department scraper
  utm.py               UTM department scraper
  stgeorge.py          St. George department scraper
  hospitals.py         Hospital research program scraper
  pubmed.py            PubMed publication enrichment
  profiles.py          Profile page enrichment
  email_verifier.py    Email verification
  lab_checker.py       Lab website availability detection
  usra.py              USRA supervisor import
email_discovery.py     Institutional email discovery & verification
matching.py            Score PIs against your research profile
scoring.py             PI relevance scoring engine
email_generator.py     Draft generation (Ollama LLM + templates)
gmail_sender.py        Gmail OAuth sending
outlook_*.py           Outlook Graph API sending/import
browser_email.py       Browser-based email sending
followup_*.py          Follow-up generation & scheduling
rate_limiter.py        Per-day/hour rate limits
database.py            SQLite persistence with migrations
decision_log.py        Log of every skip/send/draft decision
tests/                 pytest suite
```

## Configuration

All behavior is controlled by `config.json` + `.env`. Nothing sensitive is hardcoded in source — all credentials and personal data are loaded from environment variables or config files that are gitignored.

### Environment Variables (`.env`)

```bash
NAME=Your Full Name
STUDENT_NUMBER=
PHONE=
EMAIL=you@institution.ca
SENDER_EMAIL=you@gmail.com
STUDENT_YEAR=undergraduate
STUDENT_MAJOR=
STUDENT_PROGRAM=University of Toronto
STUDENT_SKILLS=Python, R, data analysis
```

### Key Settings (`config.json`)

- `dry_run` — `true` writes drafts without sending
- `auto_approve_threshold` — auto-approve drafts scoring at/above this (0-100)
- `human_approval_required_first_n` — first N messages always require human review
- `safe_mode` / kill switch — fail-closed safety rails
- `scoring_weights` — tune how candidate PIs are ranked
- `use_ollama` — toggle between LLM and template email generation
- `max_emails_per_day` / `max_emails_per_hour` — rate limits

## Safety Design

ResearchScout implements multiple safety layers to prevent accidental or harmful email sending:

1. **Rate limiting** — Never sends more than `max_emails_per_day` / `max_emails_per_hour`
2. **Kill switch** — Creating `data/kill_switch` halts the daemon immediately
3. **Human approval gate** — First N messages always require manual review
4. **Safe mode** — When enabled, only generates drafts without auto-sending
5. **Idempotency keys** — Prevents duplicate sends via database constraints
6. **Decision log** — Every skip/send/draft decision is logged for audit
7. **Bounce rate monitoring** — Pauses sending if bounce rate exceeds 5%
8. **Institutional email validation** — Only sends to verified institutional addresses

## Architecture

```
┌─────────────┐     ┌──────────────┐     ┌─────────────┐
│  Scrapers   │────▶│   Matching   │────▶│  Email Gen  │
│  (Playwright│     │   Engine     │     │  (Ollama)   │
│   + BS4)    │     │              │     │             │
└─────────────┘     └──────────────┘     └─────────────┘
       │                   │                    │
       ▼                   ▼                    ▼
┌─────────────────────────────────────────────────────┐
│                    SQLite Database                   │
│  institutions │ investigators │ publications │ ...   │
└─────────────────────────────────────────────────────┘
       │                   │                    │
       ▼                   ▼                    ▼
┌─────────────┐     ┌──────────────┐     ┌─────────────┐
│  Streamlit  │     │  Orchestrator│     │   Senders   │
│  Dashboard  │     │  (Pipeline)  │     │ (Gmail/Outlook│
└─────────────┘     └──────────────┘     └─────────────┘
```

## Tests

```bash
pytest -q                    # run all tests
pytest tests/test_scoring.py # run specific test file
pytest --cov=.               # run with coverage
```

## Disclaimer

This tool automates personal research-lab outreach. Use it responsibly, follow recipient opt-out requests, and respect each institution's communication policies.

## License

MIT License - see [LICENSE](LICENSE) for details.
