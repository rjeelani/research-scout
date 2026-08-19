"""Tests for database.py — CRUD operations."""

import json
import pytest


def _create_institution(conn):
    cursor = conn.cursor()
    cursor.execute("INSERT INTO institutions (name, type) VALUES (?, ?)", ("TestU", "test"))
    conn.commit()
    return cursor.lastrowid


def test_insert_and_get_investigator(mock_db):
    from database import insert_investigator, get_investigator
    inst_id = _create_institution(mock_db)
    inv_id = insert_investigator({
        "name": "Dr. Test",
        "title": "Professor",
        "email": "test@utoronto.ca",
        "department": "Biology",
        "institution_id": inst_id,
    })
    assert inv_id > 0
    result = get_investigator(inv_id)
    assert result is not None
    assert result["name"] == "Dr. Test"


def test_insert_investigator_returns_id(mock_db):
    from database import insert_investigator
    inst_id = _create_institution(mock_db)
    id1 = insert_investigator({"name": "PI One", "department": "CS", "institution_id": inst_id})
    id2 = insert_investigator({"name": "PI Two", "department": "Biology", "institution_id": inst_id})
    assert id1 > 0
    assert id2 > 0
    assert id1 != id2


def test_update_investigator(mock_db):
    from database import insert_investigator, update_investigator, get_investigator
    inst_id = _create_institution(mock_db)
    inv_id = insert_investigator({"name": "Old Name", "department": "CS", "institution_id": inst_id})
    update_investigator(inv_id, name="New Name")
    result = get_investigator(inv_id)
    assert result["name"] == "New Name"


def test_insert_publications(mock_db):
    from database import insert_investigator, insert_publications, get_publications
    inst_id = _create_institution(mock_db)
    inv_id = insert_investigator({"name": "Dr. Pub", "department": "Biology", "institution_id": inst_id})
    pubs = [
        {"title": "Paper 1", "year": 2024, "journal": "Nature"},
        {"title": "Paper 2", "year": 2023, "journal": "Science"},
        {"title": "Paper 3", "year": 2022},
    ]
    insert_publications(inv_id, pubs)
    result = get_publications(inv_id)
    assert len(result) == 3


def test_insert_email_draft(mock_db):
    from database import insert_email_draft, get_email_drafts
    draft_id = insert_email_draft({
        "recipient_type": "investigator",
        "recipient_name": "Dr. Smith",
        "recipient_email": "smith@utoronto.ca",
        "subject": "Research inquiry",
        "draft_text": "Dear Dr. Smith...",
        "status": "draft",
    })
    assert draft_id > 0
    drafts = get_email_drafts(status="draft")
    assert len(drafts) >= 1


def test_update_email_draft_status(mock_db):
    from database import insert_email_draft, update_email_draft, get_email_drafts
    draft_id = insert_email_draft({
        "recipient_type": "investigator",
        "recipient_name": "Dr. X",
        "recipient_email": "x@utoronto.ca",
        "subject": "Hello",
        "draft_text": "Body",
        "status": "draft",
    })
    update_email_draft(draft_id, "sent")
    drafts = get_email_drafts(status="sent")
    assert any(d["id"] == draft_id for d in drafts)


def test_insert_student_profile(mock_db):
    from database import insert_student_profile, get_student_profile
    profile_id = insert_student_profile({
        "name": "Test Student",
        "skills": json.dumps(["Python"]),
    })
    assert profile_id > 0
    profile = get_student_profile(profile_id)
    assert profile is not None
    assert profile["name"] == "Test Student"


def test_log_email_event(mock_db):
    from database import insert_investigator, log_email_event, get_email_events
    inst_id = _create_institution(mock_db)
    inv_id = insert_investigator({"name": "Dr. E", "department": "CS", "institution_id": inst_id})
    event_id = log_email_event(inv_id, "sent", metadata={"subject": "Test"})
    assert event_id > 0
    events = get_email_events(inv_id, "sent")
    assert len(events) >= 1


def test_get_investigators_filter(mock_db):
    from database import insert_investigator, get_investigators
    inst_id = _create_institution(mock_db)
    insert_investigator({"name": "A", "department": "CS", "institution_id": inst_id})
    insert_investigator({"name": "B", "department": "Biology", "institution_id": inst_id})
    insert_investigator({"name": "C", "department": "CS", "institution_id": inst_id})
    all_inv = get_investigators()
    assert len(all_inv) >= 3


def test_pipeline_status_default(mock_db):
    from database import insert_investigator, init_pipeline_status, get_connection
    inst_id = _create_institution(mock_db)
    inv_id = insert_investigator({"name": "Dr. P", "department": "CS", "institution_id": inst_id})
    init_pipeline_status(inv_id)
    conn = get_connection()
    row = conn.execute("SELECT status FROM pipeline_status WHERE investigator_id = ?", (inv_id,)).fetchone()
    conn.close()
    assert row["status"] == "pending"
