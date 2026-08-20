"""Tests for followup scheduling and generation."""
import json
import pytest


def _create_investigator(conn):
    cursor = conn.cursor()
    cursor.execute("INSERT INTO institutions (name, type) VALUES (?, ?)", ("TestU", "test"))
    inst_id = cursor.lastrowid
    cursor.execute(
        """INSERT INTO investigators (name, title, email, department, institution_id, lab_status, score)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        ("Dr. FU", "Assistant Professor", "fu@test.com", "CS", inst_id, "accepting", 80.0),
    )
    inv_id = cursor.lastrowid
    cursor.execute(
        "INSERT INTO pipeline_status (investigator_id, status) VALUES (?, 'contacted')",
        (inv_id,),
    )
    conn.commit()
    return inv_id


def test_schedule_initial_followup(mock_db):
    from followup_scheduler import schedule_initial_followup, get_due_followups
    from datetime import date, timedelta
    inv_id = _create_investigator(mock_db)
    past = (date.today() - timedelta(days=10)).isoformat()
    schedule_initial_followup(inv_id, past)
    due = get_due_followups()
    assert len(due) >= 1


def test_get_due_followups(mock_db):
    from followup_scheduler import get_due_followups
    due = get_due_followups()
    assert isinstance(due, list)


def test_get_followup_status_none(mock_db):
    from followup_scheduler import get_followup_status
    inv_id = _create_investigator(mock_db)
    status = get_followup_status(inv_id)
    assert status in ("none", "scheduled")


def test_mark_replied(mock_db):
    from followup_scheduler import mark_replied, get_followup_status
    inv_id = _create_investigator(mock_db)
    mark_replied(inv_id)
    status = get_followup_status(inv_id)
    assert status == "replied"


def test_cancel_followups(mock_db):
    from followup_scheduler import cancel_followups, get_followup_status
    inv_id = _create_investigator(mock_db)
    cancel_followups(inv_id)
    status = get_followup_status(inv_id)
    assert status in ("none", "done")


def test_generate_followup_returns_tuple(mock_db):
    from followup_generator import generate_followup
    subject, body = generate_followup(
        pi_name="Dr. Smith",
        followup_number=1,
        original_email="Dear Dr. Smith...",
        date_contacted="2026-06-01",
        department="CS",
        student_profile={"skills": json.dumps(["Python"]), "top_courses": json.dumps([]), "research_interests": json.dumps([])},
        latest_paper=None,
    )
    assert isinstance(subject, str)
    assert isinstance(body, str)
    assert len(subject) > 0
    assert len(body) > 0


def test_generate_followup_mentions_professor(mock_db):
    from followup_generator import generate_followup
    _, body = generate_followup(
        pi_name="Dr. Smith",
        followup_number=1,
        original_email="Dear Dr. Smith...",
        date_contacted="2026-06-01",
        department="CS",
        student_profile={"skills": json.dumps(["Python"]), "top_courses": json.dumps([]), "research_interests": json.dumps([])},
        latest_paper=None,
    )
    assert "Smith" in body


def test_generate_followup_has_signature(mock_db):
    from followup_generator import generate_followup
    from config import CONTACT_NAME
    _, body = generate_followup(
        pi_name="Dr. Test",
        followup_number=1,
        original_email="Dear Dr. Test...",
        date_contacted="2026-06-01",
        department="CS",
        student_profile={"skills": json.dumps(["Python"]), "top_courses": json.dumps([]), "research_interests": json.dumps([])},
        latest_paper=None,
    )
    assert CONTACT_NAME in body


def test_schedule_next_followup_ends_at_max(mock_db):
    """Regression: after the max follow-up count is reached, the schedule
    must be NULLed (off-by-one previously scheduled one extra)."""
    from followup_scheduler import schedule_initial_followup, schedule_next_followup
    from database import increment_followup_count
    inv_id = _create_investigator(mock_db)
    schedule_initial_followup(inv_id, "2026-08-10", interval_days=7, max_followups=1)
    increment_followup_count(inv_id)  # first follow-up sent -> count = 1
    schedule_next_followup(inv_id, interval_days=7, max_followups=1)
    cursor = mock_db.cursor()
    cursor.execute("SELECT next_followup_date FROM pipeline_status WHERE investigator_id = ?", (inv_id,))
    assert cursor.fetchone()[0] is None


def test_schedule_next_followup_advances_within_limit(mock_db):
    from followup_scheduler import schedule_initial_followup, schedule_next_followup
    from database import increment_followup_count
    inv_id = _create_investigator(mock_db)
    schedule_initial_followup(inv_id, "2026-08-10", interval_days=7, max_followups=3)
    increment_followup_count(inv_id)  # count = 1, under max -> still scheduled
    schedule_next_followup(inv_id, interval_days=7, max_followups=3)
    cursor = mock_db.cursor()
    cursor.execute("SELECT next_followup_date FROM pipeline_status WHERE investigator_id = ?", (inv_id,))
    assert cursor.fetchone()[0] is not None


def test_get_due_followups_claim_excludes_claimed(mock_db):
    """Regression: get_due_followups(claim=True) flags rows so a concurrent
    caller cannot claim the same follow-ups twice."""
    from followup_scheduler import schedule_initial_followup, get_due_followups, clear_followup_sending
    from datetime import date, timedelta
    inv_id = _create_investigator(mock_db)
    schedule_initial_followup(inv_id, (date.today() - timedelta(days=10)).isoformat())
    due = get_due_followups(claim=True)
    assert any(r["id"] == inv_id for r in due)
    due_again = get_due_followups(claim=True)
    assert not any(r["id"] == inv_id for r in due_again)
    clear_followup_sending(inv_id)
    due_released = get_due_followups(claim=True)
    assert any(r["id"] == inv_id for r in due_released)
