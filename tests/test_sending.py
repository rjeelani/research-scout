"""The safety rules every email goes through."""
import threading

import pytest

import config
from database import get_connection, get_email_draft, init_db, save_draft, update_investigator, update_pipeline_status
from delivery import Delivery
from sending import record_manual_send, send_draft, send_many


def _draft(pi, confidence=0.9, **kwargs):
    return save_draft(pi, "Subject", "Hello there", confidence, **kwargs)


def _pipeline(pi):
    conn = get_connection()
    row = dict(conn.execute("SELECT * FROM pipeline_status WHERE investigator_id = ?", (pi["id"],)).fetchone())
    conn.close()
    return row


def test_a_send_updates_everything(outbox, make_pi):
    pi = make_pi()
    draft = _draft(pi)
    assert send_draft(draft).status == "sent"
    assert [m["to"] for m in outbox] == ["jane.smith@utoronto.ca"]
    assert get_email_draft(draft)["status"] == "sent"
    row = _pipeline(pi)
    assert row["status"] == "contacted" and row["next_followup_date"]


@pytest.mark.parametrize("setting,value", [("DRY_RUN", True), ("CONFIG_ERROR", "config.json is broken"),
                                           ("CONTACT_NAME", "Your Name")])
def test_global_blocks(outbox, make_pi, monkeypatch, setting, value):
    monkeypatch.setattr(config, setting, value)
    draft = _draft(make_pi())
    assert send_draft(draft, force=True).status == "blocked"
    assert not outbox and get_email_draft(draft)["status"] == "draft"


def test_kill_switch(outbox, make_pi):
    open(config.KILL_SWITCH_PATH, "w").close()
    assert send_draft(_draft(make_pi()), force=True).status == "blocked"
    assert not outbox


def test_hourly_limit_stops_a_batch(outbox, make_pi):
    drafts = [_draft(make_pi(f"Jane Smith{chr(97 + i)}", f"jane{i}@utoronto.ca")) for i in range(8)]
    results = send_many(drafts)
    assert len(outbox) == 5
    assert [r.status for r in results.values()].count("blocked") == 3


def test_two_clicks_send_once(outbox, make_pi):
    draft = _draft(make_pi())
    threads = [threading.Thread(target=send_draft, args=(draft,)) for _ in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len(outbox) == 1


def test_same_person_listed_twice_is_emailed_once(outbox, make_pi):
    first, second = make_pi("Jane Smith"), make_pi("Jane A Smith")
    assert send_draft(_draft(first)).ok
    assert send_draft(_draft(second)).status == "blocked"
    assert len(outbox) == 1


@pytest.mark.parametrize("status", ["contacted", "rejected", "replied"])
def test_pipeline_status_blocks_a_first_email(outbox, make_pi, status):
    pi = make_pi()
    draft = _draft(pi)
    update_pipeline_status(pi["id"], status)
    assert send_draft(draft, force=True).status == "blocked"
    assert not outbox


def test_failure_can_be_retried_but_uncertain_cannot(outbox, make_pi):
    failed, unsure = _draft(make_pi()), _draft(make_pi("Bob Jones", "bob.jones@utoronto.ca"))
    outbox.result = Delivery("failed", "bad address")
    assert send_draft(failed).status == "failed"
    outbox.result = Delivery("uncertain", "timeout")
    assert send_draft(unsure).status == "needs_review"
    outbox.result = None
    assert send_draft(unsure).status == "blocked"
    from database import retry_draft
    assert not retry_draft(unsure)
    assert retry_draft(failed) and send_draft(failed).ok


def test_crash_while_sending_is_never_resent(outbox, make_pi):
    draft = _draft(make_pi())
    conn = get_connection()
    conn.execute("UPDATE email_drafts SET status = 'sending', claimed_at = '2020-01-01T00:00:00'")
    conn.commit()
    conn.close()
    init_db()
    assert get_email_draft(draft)["status"] == "needs_review"
    assert send_draft(draft).status == "blocked"


def test_test_mode_goes_to_you_and_changes_nothing(outbox, make_pi, monkeypatch):
    monkeypatch.setattr(config, "TEST_MODE", True)
    monkeypatch.setattr(config, "TEST_EMAIL", "me@example.com")
    pi = make_pi()
    draft = _draft(pi)
    assert send_draft(draft).status == "test"
    assert outbox[0]["to"] == "me@example.com"
    assert get_email_draft(draft)["status"] == "draft" and _pipeline(pi)["status"] == "pending"


def test_automation_waits_for_a_person(outbox, make_pi, monkeypatch):
    pi = make_pi()
    draft = _draft(pi)
    assert "Safe mode" in send_draft(draft, automated=True).message
    monkeypatch.setattr(config, "SAFE_MODE", False)
    update_investigator(pi["id"], email_verified="unverified")
    assert "guess" in send_draft(draft, automated=True).message
    update_investigator(pi["id"], email_verified="exact")
    assert send_draft(draft, automated=True).ok


def test_sending_it_yourself_blocks_a_second_copy(outbox, make_pi):
    pi = make_pi()
    draft = _draft(pi)
    assert record_manual_send(draft)
    assert _pipeline(pi)["status"] == "contacted"
    assert send_draft(draft).status == "blocked" and not outbox


def test_followups(outbox, make_pi):
    from followup_scheduler import get_due_followups, mark_replied
    from followup_sender import prepare_followup, send_single_followup
    pi = make_pi()
    assert prepare_followup(pi["id"])[0] is None  # nothing to follow up on yet
    send_draft(_draft(pi))
    assert get_due_followups() == []
    conn = get_connection()
    conn.execute("UPDATE pipeline_status SET next_followup_date = '2020-01-01'")
    conn.commit()
    conn.close()
    assert [i["id"] for i in get_due_followups()] == [pi["id"]]
    assert send_single_followup(pi["id"]).ok
    assert outbox[1]["thread_id"] == "t1" and outbox[1]["attachments"] == []
    assert _pipeline(pi)["followup_count"] == 1
    assert send_single_followup(pi["id"]).ok
    assert _pipeline(pi)["next_followup_date"] is None
    assert send_single_followup(pi["id"]).status == "blocked"  # two is the maximum
    mark_replied(pi["id"])
    assert get_due_followups() == [] and len(outbox) == 3


def test_dry_run_leaves_followups_due(make_pi, outbox, monkeypatch):
    from followup_scheduler import get_due_followups
    from orchestrator import process_followups
    from followup_config import update_followup_config
    pi = make_pi()
    send_draft(_draft(pi))
    conn = get_connection()
    conn.execute("UPDATE pipeline_status SET next_followup_date = '2020-01-01'")
    conn.commit()
    conn.close()
    update_followup_config(auto_send=True)
    monkeypatch.setattr(config, "DRY_RUN", True)
    for _ in range(2):
        assert process_followups(replies_checked=True)["drafts"] == 1
    assert len(get_due_followups()) == 1 and len(outbox) == 1


def _two_listings(make_pi):
    from database import get_or_create_institution
    first = make_pi("Ashton Anderson", "ashton.anderson@utoronto.ca")
    second = make_pi("Anderson, Ashton", "ashton@cs.toronto.edu", institution_id=get_or_create_institution("St. George", "x"))
    return first, second


def test_one_professor_on_two_campuses(outbox, make_pi, monkeypatch):
    monkeypatch.setattr(config, "SAFE_MODE", False)
    first, second = _two_listings(make_pi)
    a, b = _draft(first), _draft(second)
    assert send_many([a, b])[b].status == "blocked"
    assert "already contacted" in send_draft(b, automated=True).message
    assert len(outbox) == 1
    assert send_draft(b).ok  # a person looked and decided it is someone else


def test_one_professor_is_drafted_once(make_pi):
    from database import insert_student_profile
    from orchestrator import auto_generate_and_send
    insert_student_profile({"name": "S", "skills": '["python"]', "research_interests": '[{"topic": "genomics"}]'})
    first, second = _two_listings(make_pi)
    assert auto_generate_and_send(use_ollama=False)["generated"] == 1


def test_guessed_addresses_are_never_sent_in_bulk(outbox, make_pi):
    pi = make_pi()
    update_investigator(pi["id"], email_source="institutional_pattern", email_verified="unverified")
    draft = _draft(pi)
    assert send_many([draft])[draft].status == "blocked" and not outbox
    assert send_draft(draft).ok


@pytest.mark.parametrize("checked,sent", [(True, 1), (False, 0)])
def test_followups_go_out_alone_only_after_a_reply_check(outbox, make_pi, monkeypatch, checked, sent):
    from followup_config import update_followup_config
    from orchestrator import process_followups
    monkeypatch.setattr(config, "SAFE_MODE", False)
    send_draft(_draft(make_pi()))
    conn = get_connection()
    conn.execute("UPDATE pipeline_status SET next_followup_date = '2020-01-01'")
    conn.commit()
    conn.close()
    update_followup_config(auto_send=True)
    assert process_followups(checked)["sent"] == sent


def test_reply_check_reports_when_it_did_not_work(outbox, make_pi, monkeypatch):
    import gmail_sender
    from orchestrator import check_replies
    send_draft(_draft(make_pi()))
    assert check_replies() == ([], False)  # not connected
    monkeypatch.setattr(gmail_sender, "is_available", lambda: True)
    monkeypatch.setattr(gmail_sender, "list_recent_message_ids", lambda **_: [("m", "t")])

    def broken(_):
        raise ConnectionError
    monkeypatch.setattr(gmail_sender, "get_message_headers", broken)
    assert check_replies() == ([], False)
    monkeypatch.setattr(gmail_sender, "list_recent_message_ids", lambda **_: [])
    assert check_replies() == ([], True)
    monkeypatch.setattr(config, "EMAIL_TRANSPORT", "outlook_browser")
    assert check_replies() == ([], False)
