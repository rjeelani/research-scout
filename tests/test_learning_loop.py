"""Tests for learning_loop.py — event tracking."""
import pytest


def _create_investigator(conn):
    cursor = conn.cursor()
    cursor.execute("INSERT INTO institutions (name, type) VALUES (?, ?)", ("TestU", "test"))
    inst_id = cursor.lastrowid
    cursor.execute(
        """INSERT INTO investigators (name, title, email, department, institution_id, lab_status, score)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        ("Dr. Learn", "Assistant Professor", "learn@test.com", "CS", inst_id, "accepting", 80.0),
    )
    inv_id = cursor.lastrowid
    conn.commit()
    return inv_id


def test_log_sent(mock_db):
    from learning_loop import log_sent
    inv_id = _create_investigator(mock_db)
    log_sent(inv_id, "A", {"subject": "Test"})


def test_log_replied(mock_db):
    from learning_loop import log_replied
    inv_id = _create_investigator(mock_db)
    log_replied(inv_id, {"subject": "Re: Test"})


def test_get_send_stats_returns_dict(mock_db):
    from learning_loop import get_send_stats
    stats = get_send_stats()
    assert isinstance(stats, dict)
    assert "total_sent" in stats


def test_get_response_rate_by_department(mock_db):
    from learning_loop import get_response_rate_by_department
    rates = get_response_rate_by_department()
    assert isinstance(rates, list)
