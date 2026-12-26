# ResearchScout

[![tests](https://github.com/rjeelani/research-scout/actions/workflows/tests.yml/badge.svg)](https://github.com/rjeelani/research-scout/actions/workflows/tests.yml)

Finds Toronto researchers who work on what you care about, and helps you write each of them an email about their actual work.

Undergraduates usually find lab positions by emailing professors. Doing that well means reading hundreds of faculty pages, finding a relevant paper for each person, and keeping track of who you have written to. I built ResearchScout to do the searching and record-keeping for my own applications, and an earlier version helped me get a volunteer position at SickKids.

![People ranked by how well their papers match your interests](docs/matches.png)

![A draft that names the researcher's own paper, with the abstract one click away](docs/draft.png)

*Screenshots are from the demo. Everyone in them is made up.*

## Try the demo

It needs Python 3.10 or newer, and no accounts or setup. The people are invented, and it cannot send email.

```bash
git clone https://github.com/rjeelani/research-scout.git
cd research-scout
python -m venv .venv
.venv\Scripts\activate            # Windows. On Mac or Linux: source .venv/bin/activate
pip install -r requirements.txt
python demo.py
```

## How it works

```mermaid
flowchart LR
    A[University and hospital<br>directories] --> C[(SQLite)]
    B[PubMed papers on<br>your interests] --> C
    P[Your resume<br>and interests] --> M[Rank by fit]
    C --> M --> D[Draft about<br>a real paper] --> R{You read it<br>and approve}
    R --> S[One send path<br>with safety checks]
    S --> G[Gmail or Outlook]
    G --> F[Replies and<br>follow-ups]
```

A few decisions that shaped it:

- **Fit comes first.** An early version ranked people highly for having a verified address and many papers, so an environmental chemist topped the list for a cancer student. Now a poor research match limits the whole score.
- **Drafts only use facts in the database.** They name a real paper, use its authors' own keywords, claim only the interests you listed, and say so when the person only co-authored it.
- **One path for every email.** Buttons, commands and the scheduler all call the same function, so no route can skip a safety check.
- **A failed send is not retried blindly.** If the connection drops midway, nobody knows whether the email left. It is marked for you to check, because a missed email is better than a duplicate.
- **Practice mode is the default.** Nothing can be sent until you turn sending on.

## What it does

- **Finds PIs** in the public directories of UTSC, UTM Biology, U of T St. George (Computer Science, Cell & Systems Biology, EEB, Molecular Genetics, Biochemistry, Public Health), SickKids, UHN and Sunnybrook.
- **Fills in the details**: profile pages, recent PubMed papers, and whether a lab site says it takes students.
- **Matches** them to your interests: it searches PubMed for recent Toronto papers on each one and links them to the people it found.
- **Drafts emails** from facts in the database: a real paper on your interest, the authors' own keywords, your real skills. It says when someone only co-authored the paper. Uses a local Ollama model when one is running, and a plain template otherwise.
- **Sends** through Gmail or Outlook on the web, once per person, within limits you set.
- **Tracks** replies and bounces (Gmail only) and drafts follow-ups.

## Use it for real

Install it as for the demo, then:

```bash
streamlit run app.py                         # or double-click launch.bat on Windows
```

Scraping uses Edge or Chrome if you have either. Otherwise run `python -m playwright install chromium`.

The Home page walks you through the rest, and nothing can be sent until you turn sending on:

1. **Settings**: your name, email, year and major, plus one sentence about you in your own words.
2. **Profile**: upload your resume, then check your skills and interests. Interests decide who you are matched with.
3. **Discover**: search everything. It takes about 20 minutes and keeps going if you leave the page.
4. **Already emailed**: paste the names or addresses of everyone you have written to. The tool only knows about emails it sent or that you told it about.
5. **Emails**: write drafts, read the paper behind each one, and add a sentence of your own.
6. **Settings**: connect your email account, send yourself a test, then change the sending mode.

### Connect Gmail

1. In the [Google Cloud console](https://console.cloud.google.com/), create a project and turn on the Gmail API.
2. In Google Auth Platform, choose "External" and add your own address as a test user.
3. Create a client of type "Desktop app", download its JSON file, and add it on the Settings page.
4. Sign in under **Emails > Email account**.

While the Google project is in "Testing", [Google ends the sign-in after 7 days](https://support.google.com/cloud/answer/15549945). The app tells you when that happens and holds your emails until you sign in again. Publishing the project under "Audience" avoids it.

The app asks for permission to send mail and to read mail. It reads the headers of messages you received since your first email, and opens only replies from people you contacted and delivery-failure notices.

### Or use Outlook

Choose Outlook on the Settings page, then use **Emails > Email account > Sign in to Outlook**. Replies are not detected with Outlook, so mark them yourself on the Follow-Ups page.

## Command line

```bash
python run.py --setup-profile     # read your resume, transcript and .env
python run.py --discover          # find PIs
python run.py                     # replies, follow-ups, enrichment, new drafts
python run.py --enrich            # fill in more details for more PIs
python run.py --send --dry-run    # show what would be sent
python run.py --send              # show it, ask, then send
python run.py --followups         # same, for follow-ups
python run.py --daemon            # repeat the full run on a schedule
python run.py --help              # everything else
```

## Project layout

```
app.py, home.py        Dashboard entry point, navigation and checklist
demo.py                The demo and its made-up people
views/                 The other dashboard pages
jobs.py                Runs long searches in the background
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
research_terms.py      Recognises an interest in a paper or profile
scoring.py             General score, used until you have added interests
email_generator.py     Draft generation (Ollama LLM + templates)
sending.py             The one path every email takes, with all safety rules
student_analyzer.py    Builds your profile from your resume and transcript
gmail_sender.py        Gmail OAuth sending
outlook_import.py      Marks PIs you already emailed, from an Outlook export
browser_email.py       Outlook on the web
followup_*.py          Follow-up generation & scheduling
rate_limiter.py        Per-day/hour rate limits
database.py            SQLite persistence with migrations
decision_log.py        Log of every skip/send/draft decision
tests/                 pytest suite
```

## Settings

The Settings page writes the common ones to `config.json`. That file wins over `.env`, which wins over the defaults. Neither is committed.

| Setting | Meaning |
|---|---|
| `dry_run` | On: nothing is ever sent. This is the default, and also what happens if `config.json` cannot be read |
| `test_mode`, `test_email` | Every email goes to you instead of the professor |
| `safe_mode`, `human_approval_required_first_n` | You send the first N yourself before anything is automatic |
| `auto_approve_threshold` | Lowest match score (0 to 100) that may be sent automatically |
| `max_emails_per_day`, `max_emails_per_hour` | Limits for everything, including follow-ups |
| `send_window_enabled`, `_hours`, `_days` | When automatic sending is allowed |
| `scoring_weights` | How matches are ranked |
| `student_about` | One sentence in your own words, added to every email as written |
| `attach_transcript` | Attach your transcript as well as your resume. Off by default, because it shows your grades |
| `use_ollama` | Use a local model for drafts when it is running |

How often to follow up, and whether the daemon may send follow-ups by itself, is set on the Follow-Ups page.

## How it avoids embarrassing you

Every email, from any button or command, goes through `sending.send_draft()`:

1. Nothing is sent while dry-run is on or `data/kill_switch` exists.
2. A draft is claimed before sending, so two clicks or two processes cannot send it twice.
3. The same address is never sent a second first email, and nobody who replied gets a follow-up.
4. If the connection drops mid-send, the draft is marked "check whether sent" and is never retried by itself.
5. Only known university and research-hospital addresses are allowed. Guessed addresses need a person to press Send.
6. Sending pauses if too many emails bounce. A bounced address is never used again, but you can enter another one.
7. A paper is only used if its author's full name matches. If the author's printed workplace does not fit, you are asked to check first.

## Limits

- It only knows Toronto universities and hospitals, and not every department.
- Papers come from PubMed, so it suits life and health sciences best.
- Directory websites change, and a scraper can stop finding people when they do.
- Reply detection works with Gmail only.

It can still be wrong: two people in Toronto can share a name, and web pages go out of date. Read each draft before you send it.

## Tests

```bash
pip install -r requirements-dev.txt
pytest -q
ruff check .
```

GitHub runs these on Windows and Linux for every push. Tests use a temporary database and cannot reach the network, your mailbox or a browser.

## Disclaimer

This tool automates personal research-lab outreach. Use it responsibly, follow recipient opt-out requests, and respect each institution's communication policies.

## License

MIT License - see [LICENSE](LICENSE) for details.
