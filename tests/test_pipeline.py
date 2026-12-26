"""Discovery data, enrichment, drafting and replies working together."""
import json

import pytest

import config
from database import get_connection, get_email_drafts, get_investigator, insert_publications, insert_student_profile
from sending import send_draft


@pytest.fixture
def student():
    return insert_student_profile({"name": "Test Student", "skills": json.dumps(["python"]),
                                   "research_interests": json.dumps([{"topic": "genomics", "confidence": 0.9}])})


def test_pipeline_drafts_then_moves_down_the_list(student, make_pi, outbox):
    from orchestrator import auto_generate_and_send
    for i in range(5):
        make_pi(f"Jane Smith{chr(97 + i)}", f"jane{i}@utoronto.ca")
    for expected in (2, 2, 1, 0):
        assert auto_generate_and_send(max_emails=2, use_ollama=False)["generated"] == expected
    assert not outbox  # safe mode: a person approves the first ones
    assert len(get_email_drafts("draft")) == 5


def test_pipeline_sends_strong_matches_once_allowed(student, make_pi, outbox, monkeypatch):
    from orchestrator import auto_generate_and_send
    monkeypatch.setattr(config, "SAFE_MODE", False)
    pi = make_pi()
    insert_publications(pi["id"], [{"title": "Genomics of yeast", "year": 2025, "authors": ["Jane Smith"], "abstract": "x"}])
    result = auto_generate_and_send(use_ollama=False, auto_approve_threshold=0)
    assert result["sent"] == 1 and "Genomics of yeast" in outbox[0]["body"]


def test_pipeline_explains_what_is_missing():
    from orchestrator import auto_generate_and_send
    assert "profile" in auto_generate_and_send()["error"].lower()


def _message(monkeypatch, **fields):
    import gmail_sender
    message = {"message_id": "x1", "thread_id": "other", "sender_email": "jane.smith@utoronto.ca", "sender_name": "",
               "subject": "Re: Subject", "auto_submitted": False, "text": "Happy to meet. Please send your transcript.",
               **fields}
    monkeypatch.setattr(gmail_sender, "is_available", lambda: True)
    monkeypatch.setattr(gmail_sender, "list_recent_message_ids", lambda **_: [(message["message_id"], message["thread_id"])])
    monkeypatch.setattr(gmail_sender, "get_message_headers", lambda _: message)
    monkeypatch.setattr(gmail_sender, "get_message_text", lambda _: message["text"])


@pytest.mark.parametrize("fields,classification,replied", [
    ({}, "positive", 1),
    ({"sender_email": "assistant@utoronto.ca", "thread_id": "t1"}, "positive", 1),
    ({"sender_email": "someone.else@utoronto.ca"}, None, 0),
    ({"text": "I am out of office until Monday."}, "auto_reply", 0),
    ({"sender_email": "mailer-daemon@googlemail.com", "thread_id": "t1"}, "bounced", 0),
    ({"text": "No thanks.\n\nOn Mon, Jan 5, 2026 at 9:00 AM Test wrote:\n> happy to meet, please send"}, "neutral", 1),
])
def test_replies(make_pi, outbox, monkeypatch, fields, classification, replied):
    from database import save_draft
    from reply_detector import check_and_process_replies
    pi = make_pi()
    send_draft(save_draft(pi, "Subject", "Hello"))
    _message(monkeypatch, **fields)
    found = check_and_process_replies()
    assert [r["classification"] for r in found] == ([classification] if classification else [])
    conn = get_connection()
    row = conn.execute("SELECT replied, next_followup_date FROM pipeline_status").fetchone()
    conn.close()
    assert row["replied"] == replied
    if replied or classification == "bounced":
        assert row["next_followup_date"] is None
    assert check_and_process_replies() == []  # each message counts once


def test_contracted_refusal_is_not_a_yes():
    from reply_detector import classify_reply
    assert "negative" in classify_reply("Sorry, I'm afraid the lab isn't taking students.")


@pytest.mark.parametrize("text,expected", [
    ("We are not accepting undergraduate students this year.", "full"),
    ("The lab is currently full.", "full"),
    ("Dr. Smith isn't taking new students.", "full"),
    ("We are recruiting motivated undergraduate students!", "accepting"),
    ("Funded by CIHR and NSERC grants.", "unknown"),
    ("Dr. Smith trained many students.", "unknown"),
])
def test_availability(text, expected):
    from scraper.availability import classify_availability
    assert classify_availability(text) == expected


@pytest.mark.parametrize("raw,clean", [
    ("Abbey, Susan E", "Susan E Abbey"), ("Email Khosrow Adeli", "Khosrow Adeli"), ("Alain Dabdoub, PhD", "Alain Dabdoub"),
    (",,", ""), ("SickKids Paediatric Update Conference 2026", ""), ("Mohammad Imran\xa0Zia", "Mohammad Imran Zia"),
    ("Alán Aspuru-Guzik", "Alán Aspuru-Guzik"), ("'Everything seems brighter': How a gift", ""),
])
def test_scraped_names(raw, clean):
    from scraper.base import normalize_name
    assert normalize_name(raw) == clean


def test_email_picker_needs_the_right_person():
    from scraper.base import pick_email
    page = ["info@utoronto.ca", "bob.jones@utoronto.ca", "j.smith@utoronto.ca"]
    assert pick_email("Jane Smith", page) == ("j.smith@utoronto.ca", "initials")
    assert pick_email("Ann Lee", page) == ("", "")
    assert pick_email("Michele Anderson", page + ["manderso@sri.utoronto.ca"])[1] == "initials"
    assert pick_email("Ann Lee", ["info@utoronto.ca"]) == ("", "")


def test_pubmed_keeps_only_this_persons_toronto_papers():
    from scraper.pubmed import _filter_pubs_by_author
    papers = [
        {"title": "right", "authors": ["Jane A Smith"], "affiliations": {"Jane A Smith": "SickKids, Toronto"}},
        {"title": "initial", "authors": ["J Smith"]},
        {"title": "other first name", "authors": ["John Smith"]},
        {"title": "other last name", "authors": ["Jane Smithson"]},
        {"title": "namesake", "authors": ["Jane Smith"], "affiliations": {"Jane Smith": "Boston, USA"}},
        {"title": "no authors"},
    ]
    assert [p["title"] for p in _filter_pubs_by_author(papers, "Jane Smith")] == ["right", "initial"]


def test_profile_enrichment_keeps_known_values(make_pi, monkeypatch):
    import scraper.profiles as profiles
    pi = make_pi(profile_url="https://example.org/jane", title="")

    class Page:
        def content(self): return ("<body><nav>Cancer Immunology</nav><main>Title: Senior Scientist Emeritus<p>Contact office@utoronto.ca. "
                                  "Cell & Systems Biology. We study neuroscience.</p></main></body>")
        def inner_text(self, _): return "Contact office@utoronto.ca. We study neuroscience."
        def close(self): pass
        def goto(self, *a, **k): pass
        def route(self, *a): pass

    class Browser:
        def new_page(self): return Page()

    class Scraper:
        _browser = Browser()
        def __init__(self, *a, **k): pass
        def _rate_limit(self): pass
        def __enter__(self): return self
        def __exit__(self, *a): pass

    monkeypatch.setattr(profiles, "PlaywrightScraper", Scraper, raising=False)
    monkeypatch.setattr("scraper.playwright_base.PlaywrightScraper", Scraper)
    profiles.enrich_profiles(batch_size=5)
    after = get_investigator(pi["id"])
    assert after["email"] == "jane.smith@utoronto.ca" and after["profile_checked"]
    assert after["keywords"] == "neuroscience"  # not the menu, not the department name
    assert "Emeritus" in after["title"]


def test_retired_and_full_labs_are_not_matched(student, make_pi):
    from matching import match_student_to_professors
    make_pi("Ann Lee", "ann.lee@utoronto.ca", title="Senior Scientist Emeritus")
    make_pi("Bob Jones", "bob.jones@utoronto.ca", lab_status="full")
    make_pi()
    assert [m.name for m in match_student_to_professors(student)] == ["Jane Smith"]


def test_discovery_cleans_what_it_stores(monkeypatch):
    import scraper
    from database import get_investigators
    people = [{"name": "Abbey, Susan E", "department": "UHN", "profile_url": "https://x.ca/a"},
              {"name": "SickKids Paediatric Update Conference 2026"},
              {"name": "Ann Lee", "title": "Professor Emeritus"}]
    monkeypatch.setattr("scraper.hospitals.scrape_hospitals", lambda: [dict(p) for p in people])
    for module, name in (("utsc", "scrape_utsc"), ("utm", "scrape_utm"), ("stgeorge", "scrape_stgeorge")):
        monkeypatch.setattr(f"scraper.{module}.{name}", lambda: [])
    scraper._run_department_scrapers()
    people[0].update(email="assistant.person@uhn.ca", lab_status="accepting")
    scraper._run_department_scrapers()
    stored = get_investigators()
    assert [i["name"] for i in stored] == ["Susan E Abbey"]  # nobody twice
    assert (stored[0]["email"], stored[0]["lab_status"]) == ("assistant.person@uhn.ca", "accepting")
    from sending import is_unverified
    assert is_unverified(stored[0]["id"])  # so automation never sends it, and the page warns you


def test_only_one_daemon_can_run(tmp_path):
    import subprocess
    import sys
    from automation import _hold_daemon_lock
    code = "import sys; from automation import _hold_daemon_lock; sys.exit(3 if _hold_daemon_lock(sys.argv[1]) is None else 0)"
    def second():
        return subprocess.run([sys.executable, "-c", code, str(tmp_path)], timeout=60).returncode
    lock = _hold_daemon_lock(str(tmp_path))
    assert lock and second() == 3
    lock.close()
    assert second() == 0
