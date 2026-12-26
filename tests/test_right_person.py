"""Papers belong to the right person, bounces can be fixed, and drafts say something specific."""
from datetime import date

import pytest

from database import get_connection, get_email_draft, get_investigator, get_publications, insert_publications, save_draft
from sending import needs_individual_review, recipient_block, redraft_to_new_address, send_draft


@pytest.mark.parametrize("author,person,same", [
    ("Hongbo Chen", "Hong Chen", False), ("Hong Chen", "Hong Chen", True),
    ("Jinghan Jenny Chen", "Jing Ming Chen", False), ("Jing M Chen", "Jing Ming Chen", True),
    ("Jin Kyu Kim", "Jin Hee Kim", False), ("Hai Ying Cheng", "Hai-Ying Mary Cheng", True), ("Hong-Bo Chen", "Hong Chen", False),
    ("Dan Lee", "Daniel Lee", True), ("Mike Jones", "Michael Jones", True), ("Joan Lee", "Joanna Lee", False),
    ("Jane A Smith", "Jane B. Smith", False), ("Jane A Smith", "Jane Smith", True), ("J Smith", "Jane Smith", True),
    ("John R de Almeida", "John de Almeida", True), ("Ibukun-Oluwa Omolade Abejirinde", "Ibukun Abejirinde", True),
    ("Peter St George-Hyslop", "Peter H St. George-Hyslop", True), ("Jane Smith", "Smith, Jane, PhD", True),
])
def test_same_person(author, person, same):
    from scraper.base import is_author
    assert is_author(author, person) is same


def test_papers_filed_under_a_namesake_are_dropped(make_pi):
    from database import remove_other_peoples_papers
    pi = make_pi("Hong Chen", "hong.chen@oahpp.ca")
    ahead = date.today().year + 1
    insert_publications(pi["id"], [{"title": "Theirs", "pmid": "1", "year": ahead, "authors": ["Hong Chen"]},
                                   {"title": "Not theirs", "pmid": "2", "year": 2025, "authors": ["Hongbo Chen", "Ann Lee"]}])
    assert remove_other_peoples_papers() == 1
    assert [(p["title"], p["year"]) for p in get_publications(pi["id"])] == [("Theirs", date.today().year)]


def test_a_paper_from_another_workplace_needs_a_look(make_pi, outbox):
    from email_generator import draft_for_investigator
    pi = make_pi(department="SickKids", email="jane.smith@sickkids.ca")
    paper = {"title": "Genomics of yeast", "pmid": "1", "year": 2025, "authors": ["Jane Smith"]}
    insert_publications(pi["id"], [{**paper, "affiliation": "Sunnybrook Research Institute, Toronto"}])
    draft = get_email_draft(draft_for_investigator(get_investigator(pi["id"]), {}, use_ollama=False))
    assert "Sunnybrook" in needs_individual_review(draft)
    insert_publications(pi["id"], [{**paper, "affiliation": "The Hospital for Sick Children, Toronto"}])
    assert needs_individual_review(draft) == ""


def test_bounced_person_can_be_emailed_at_another_address_only(make_pi, outbox):
    from followup_scheduler import get_scheduled_followups
    from reply_detector import process_bounce
    pi = make_pi()
    first = save_draft(pi, "Subject", "Hello")
    assert send_draft(first).ok
    assert process_bounce(pi["id"], thread_id="t1") == first
    assert process_bounce(pi["id"], thread_id="t1") is None  # a second notice changes nothing
    assert not get_scheduled_followups()
    assert "bounced" in recipient_block(get_email_draft(save_draft(get_investigator(pi["id"]), "S", "B")))
    assert redraft_to_new_address(first, " Jane.Smith@utoronto.ca ")[0] is None and redraft_to_new_address(first, "nope")[0] is None
    second, _ = redraft_to_new_address(first, "j.smith@sickkids.ca")
    assert send_draft(second).ok and outbox[-1]["to"] == "j.smith@sickkids.ca"
    assert get_email_draft(first)["status"] == "bounced"
    assert redraft_to_new_address(first, "jsmith@uhn.ca")[0] is None  # reached now, so never a third time


def test_a_bounced_followup_does_not_reopen_the_person(make_pi, outbox):
    from followup_sender import send_single_followup
    from reply_detector import process_bounce
    pi = make_pi()
    send_draft(save_draft(pi, "Subject", "Hello"))
    assert send_single_followup(pi["id"]).ok
    assert process_bounce(pi["id"]) is None
    assert get_investigator(pi["id"])["status"] == "contacted"


@pytest.mark.parametrize("subject,text,status", [
    ("Delivery Status Notification (Delay)", "Gmail will retry for 46 more hours.", "sent"),
    ("Delivery Status Notification (Failure)", "Address not found", "bounced"),
])
@pytest.mark.parametrize("thread,failed,ours", [("t1", "", True), ("its-own", "jane.smith@utoronto.ca", True),
                                                ("its-own", "someone.else@utoronto.ca", False)])
def test_delivery_notices(make_pi, outbox, monkeypatch, subject, text, status, thread, failed, ours):
    import gmail_sender
    from reply_detector import check_inbox
    draft = save_draft(make_pi(), "Subject", "Hello")
    send_draft(draft)
    message = {"message_id": "x1", "thread_id": thread, "failed_recipients": failed, "sender_email": "mailer-daemon@googlemail.com", "sender_name": "",
               "subject": subject, "auto_submitted": True}
    monkeypatch.setattr(gmail_sender, "is_available", lambda: True)
    monkeypatch.setattr(gmail_sender, "list_recent_message_ids", lambda **_: [("x1", "t1")])
    monkeypatch.setattr(gmail_sender, "get_message_headers", lambda _: message)
    monkeypatch.setattr(gmail_sender, "get_message_text", lambda _: text)
    check_inbox()
    assert get_email_draft(draft)["status"] == (status if ours else "sent")


@pytest.mark.parametrize("retryable,expired", [(False, True), (True, False)])
def test_ended_google_sign_in_holds_emails(make_pi, outbox, monkeypatch, tmp_path, retryable, expired):
    import config
    import gmail_sender
    from google.auth.exceptions import RefreshError
    token = tmp_path / "token.json"
    token.write_text("{}")
    (tmp_path / "gmail_credentials.json").write_text("{}")
    monkeypatch.setattr(config, "GMAIL_TOKEN_PATH", str(token))
    monkeypatch.setattr(gmail_sender, "_refused_token", None)

    class Saved:
        expired, valid, refresh_token = True, False, "r"

        def refresh(self, _):
            raise RefreshError("invalid_grant", retryable=retryable)
    monkeypatch.setattr(gmail_sender, "_load_token", lambda: setattr(gmail_sender, "_creds", Saved()))
    assert gmail_sender.sign_in_expired() is expired
    draft = save_draft(make_pi(), "Subject", "Hello")
    result = send_draft(draft)
    assert ("signed you out" in result.message) is expired
    if expired:
        assert get_email_draft(draft)["status"] == "draft" and not outbox  # still waiting, not failed


def test_drafts_have_no_filler_or_vague_topics():
    from email_generator import _is_specific, generate_email
    student = {"research_interests": '[{"topic": "genomics", "confidence": 0.9}]'}
    papers = [{"title": "Genomics of yeast", "year": date.today().year + 1, "authors": '["Jane Smith"]', "abstract": "Access matters.",
               "author_keywords": '["access"]'},
              {"title": "Bird genomics in cities", "year": 2025, "authors": '["Jane Smith", "Ann Lee"]'}]
    body = generate_email("Jane Smith", publications=papers, student_profile=student, use_ollama=False)[1]
    assert 'your recent paper "Genomics of yeast"' in body and "work on access" not in body and "line of work" not in body
    assert 'I also came across your 2025 paper "Bird genomics in cities"' in body
    assert "also came across" not in generate_email("Jane Smith", publications=papers[:1], student_profile=student, use_ollama=False)[1]
    assert [w for w in ("access", "cohort study", "disparities", "neurogenesis", "DNA damage", "e-cigarettes") if _is_specific(w)] == \
        ["neurogenesis", "DNA damage", "e-cigarettes"]


@pytest.mark.parametrize("address,known", [("a@oahpp.ca", True), ("a@ices.on.ca", True), ("a@iwh.on.ca", True),
                                           ("a@gmail.com", False), ("a@vha.ca", False), ("a@notices.on.ca", False)])
def test_research_institutes_are_known(address, known):
    from email_discovery import _is_institutional_email
    assert _is_institutional_email(address) is known


def test_older_databases_gain_the_new_column():
    conn = get_connection()
    try:
        assert "affiliation" in [c[1] for c in conn.execute("PRAGMA table_info(publications)")]
    finally:
        conn.close()


@pytest.mark.parametrize("address,department,email,fits", [
    ("SickKids, Toronto", "SickKids", "", True), ("The Hospital for Sick Children", "UHN", "a@uhn.ca", False),
    ("Princess Margaret Cancer Centre, Toronto", "Dalla Lana School of Public Health", "a@utoronto.ca", True),
    ("York University, Toronto", "Biology", "a@utoronto.ca", False), ("", "UHN", "", True),
    ("Sinai Health, Toronto", "Molecular Genetics", "a@lunenfeld.ca", True),
])
def test_workplaces(address, department, email, fits):
    from scraper.base import works_there
    assert works_there(address, department, email) is fits


def test_a_notice_that_quotes_your_own_address_still_finds_the_person(make_pi, outbox, monkeypatch):
    import config
    from reply_detector import _find_failed_recipient
    pi = make_pi()
    send_draft(save_draft(pi, "Hello", "Dear Dr. Smith", 0.9))
    assert _find_failed_recipient(f"From: {config.SENDER_EMAIL} To: {pi['email']}")["id"] == pi["id"]
    assert _find_failed_recipient(f"From: {config.SENDER_EMAIL}") is None
