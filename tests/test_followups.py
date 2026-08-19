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
