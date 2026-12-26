"""Every dashboard page opens, empty and with data, and its buttons use the safe send path."""
import glob
import os

import pytest
from streamlit.testing.v1 import AppTest

import config
from database import get_email_draft, save_draft, update_pipeline_status

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGES = ["app.py"] + sorted(os.path.relpath(p, ROOT) for p in glob.glob(os.path.join(ROOT, "views", "*.py")))


def _open(page):
    at = AppTest.from_file(os.path.join(ROOT, page), default_timeout=30).run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def _button(at, label):
    return next(b for b in at.button if b.label == label)


@pytest.mark.parametrize("page", PAGES)
def test_page_opens(page, make_pi):
    _open(page)
    first, second = make_pi(), make_pi("Bob Jones", "bob.jones@utoronto.ca")
    make_pi("Ann Lee", "ann.lee@utoronto.ca")
    update_pipeline_status(first["id"], "approved")
    save_draft(first, "Subject", "Hello", 0.8)
    update_pipeline_status(second["id"], "contacted", date_contacted="2026-01-01")
    _open(page)


def test_send_button(outbox, make_pi):
    draft = save_draft(make_pi(), "Subject", "Hello", 0.8)
    at = _open("views/03_Generate.py")
    next(t for t in at.text_area if t.label == "Email").set_value("My own words").run()
    _button(at, "Send").click().run()
    assert not at.exception
    assert [m["body"] for m in outbox] == ["My own words"]
    assert get_email_draft(draft)["status"] == "sent"


def test_send_button_is_off_in_dry_run(make_pi):
    save_draft(make_pi(), "Subject", "Hello", 0.8)
    assert _button(_open("views/03_Generate.py"), "Send").disabled


def test_eml_file_does_not_count_as_sent(make_pi, monkeypatch, tmp_path):
    import outlook_send
    monkeypatch.setattr(outlook_send, "EML_DIR", str(tmp_path / "eml"))
    draft = save_draft(make_pi(), "Subject", "Hello", 0.8)
    at = _open("views/03_Generate.py")
    _button(at, "Save as an email file (.eml)").click().run()
    assert not at.exception and len(os.listdir(tmp_path / "eml")) == 1
    assert get_email_draft(draft)["status"] == "draft"


def test_profile_page_saves():
    from database import get_latest_student_profile
    at = _open("views/00_Profile.py")
    at.text_area(key="skills_text").set_value("python, r")
    at.text_area(key="interests_text").set_value("genomics")
    _button(at, "Save profile").click().run()
    assert not at.exception
    assert "genomics" in get_latest_student_profile()["research_interests"]


def test_settings_apply_at_once_and_keep_the_rest_of_the_file(make_pi):
    import json
    from email_generator import draft_for_investigator
    with open(config.CONFIG_PATH, "w") as f:
        json.dump({"scoring_weights": {"research_fit": 50}, "dry_run": True}, f)
    at = _open("views/08_Settings.py")
    fields = {t.label: t for t in at.text_input}
    fields["Full name"].set_value("Sam Rivera")
    fields["Major"].set_value("ecology")
    next(t for t in at.text_area if "own words" in t.label).set_value("I keep bees.")
    _button(at, "Save details").click().run()
    assert not at.exception
    stored = json.load(open(config.CONFIG_PATH))
    assert stored["scoring_weights"] == {"research_fit": 50} and stored["dry_run"] is True
    text = get_email_draft(draft_for_investigator(make_pi(), use_ollama=False))["draft_text"]
    assert "studying ecology" in text and "I keep bees." in text and "Sam Rivera" in text


def test_turning_sending_on_needs_confirmation():
    at = _open("views/08_Settings.py")
    at.radio[1].set_value("live").run()
    assert _button(at, "Change sending mode").disabled
    at.checkbox[-1].check().run()
    _button(at, "Change sending mode").click().run()
    assert not at.exception and config.DRY_RUN is False


def test_discover_starts_one_background_search(monkeypatch):
    import subprocess
    started = []
    monkeypatch.setattr(subprocess, "Popen", lambda command, **k: started.append(command))
    at = _open("views/01_Discover.py")
    _button(at, "Search everything").click().run()
    assert not at.exception and len(started) == 1 and started[0][-1] == "--discover"
    assert _button(at, "Search everything").disabled


def test_already_emailed_page_matches_names_and_addresses(make_pi):
    from database import get_investigator, update_investigator
    known, no_address = make_pi(), make_pi("Bob Jones", "x@utoronto.ca")
    update_investigator(no_address["id"], email="")
    other = make_pi("Ann Lee", "ann.lee@utoronto.ca")
    at = _open("views/05_Import.py")
    at.text_area[0].set_value("Dr. Jane Smith\nbob.jones@sickkids.ca, later.found@sickkids.ca").run()
    _button(at, "Mark as already emailed").click().run()
    assert not at.exception and "later.found@sickkids.ca" in at.info[0].value
    assert [get_investigator(p["id"])["status"] for p in (known, no_address, other)] == ["contacted", "contacted", "pending"]
    # Found by a later search: marked then, even though the stored address is another one.
    from outlook_import import apply_already_emailed
    late = make_pi("Later Found", "later.found@utoronto.ca")
    apply_already_emailed()
    assert get_investigator(late["id"])["status"] == "contacted"


def test_home_only_ticks_off_a_full_search(make_pi):
    import jobs
    make_pi()
    with jobs.Search("enrich"):
        pass
    assert "no full search has finished yet" in " ".join(m.value for m in _open("app.py").markdown)
    with jobs.Search("discover"):
        pass
    with jobs.Search("enrich"):
        pass
    assert "no full search" not in " ".join(m.value for m in _open("app.py").markdown)


def test_outbox_shows_the_paper_the_draft_names(make_pi):
    from database import insert_publications
    pi = make_pi()
    insert_publications(pi["id"], [
        {"title": "Older paper", "year": 2020, "pmid": "1", "authors": ["Jane Smith"], "abstract": "The older abstract."},
        {"title": "Newer paper", "year": 2026, "pmid": "2", "authors": ["Jane Smith"], "abstract": "The newer abstract."}])
    save_draft(pi, "Subject", 'About your 2020 paper "Older paper".', 0.8)
    shown = " ".join(m.value for m in _open("views/03_Generate.py").markdown)
    assert "The older abstract." in shown and "The newer abstract." not in shown


def test_bounced_email_gets_a_new_draft_from_the_outbox(make_pi, outbox):
    from reply_detector import process_bounce
    from sending import send_draft
    pi = make_pi()
    bounced = save_draft(pi, "Subject", "Hello", 0.8)
    send_draft(bounced)
    process_bounce(pi["id"])
    page = _open("views/03_Generate.py")
    assert any("Bounced emails: 1" in w.value for w in page.warning)
    page.selectbox(key="outbox_filter").select("bounced").run()
    page.text_input(key=f"address_{bounced}").input("j.smith@sickkids.ca").run()
    page.button(key=f"redraft_{bounced}").click().run()
    assert not page.exception
    from database import get_email_drafts
    assert [d["recipient_email"] for d in get_email_drafts("draft")] == ["j.smith@sickkids.ca"]


def test_a_no_counts_as_a_reply_on_the_tracker(make_pi):
    from database import get_connection
    pi = make_pi()
    conn = get_connection()
    conn.execute("UPDATE pipeline_status SET status='rejected', replied=1, date_contacted='2026-01-05' WHERE investigator_id=?",
                 (pi["id"],))
    conn.commit()
    conn.close()
    at = _open("views/04_Tracker.py")
    assert {m.label: m.value for m in at.metric}["Replied"] == "1"
    assert list(at.dataframe[0].value["Status"]) == ["Said no"]
