"""Tests for rate_limiter.py — email rate limiting."""

def test_check_rate_limit_returns_tuple(mock_db):
    from rate_limiter import check_rate_limit
    ok, msg = check_rate_limit()
    assert isinstance(ok, bool)
    assert isinstance(msg, str)

def test_daily_send_count_starts_zero(mock_db):
    from rate_limiter import get_daily_send_count
    count = get_daily_send_count()
    assert count == 0

def test_hourly_send_count_starts_zero(mock_db):
    from rate_limiter import get_hourly_send_count
    count = get_hourly_send_count()
    assert count == 0

def test_logged_send_counts_today(mock_db):
    """Regression: log_email_event stores a full ISO timestamp so today's
    sends are actually counted by the daily/hourly checks (rate limits were
    previously never enforced due to a date-only vs datetime mismatch)."""
    from database import log_email_event
    from rate_limiter import get_daily_send_count, get_hourly_send_count
    inv_id = _seed_investigator(mock_db)
    log_email_event(inv_id, "sent")
    assert get_daily_send_count() == 1
    assert get_hourly_send_count() == 1

def test_check_rate_limit_enforced_when_limit_hit(mock_db):
    """Regression: once the daily ceiling is reached, sends must be blocked."""
    from database import log_email_event
    from unittest.mock import patch
    inv_id = _seed_investigator(mock_db)
    log_email_event(inv_id, "sent")
    with patch("config.MAX_EMAILS_PER_DAY", 1):
        from rate_limiter import check_rate_limit
        ok, msg = check_rate_limit()
    assert ok is False
    assert "Daily limit" in msg


def _seed_investigator(mock_db):
    cursor = mock_db.cursor()
    cursor.execute("INSERT INTO institutions (name, type) VALUES (?, ?)", ("TestU", "test"))
    inst_id = cursor.lastrowid
    cursor.execute(
        """INSERT INTO investigators (name, title, email, department, institution_id, lab_status, score)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        ("Dr. Rate", "Professor", "rate@test.com", "CS", inst_id, "accepting", 80.0),
    )
    inv_id = cursor.lastrowid
    mock_db.commit()
    return inv_id


def test_sending_pauses_after_too_many_bounces(make_pi):
    from database import log_email_event
    from rate_limiter import check_rate_limit
    pi = make_pi()
    log_email_event(pi["id"], "sent")
    for _ in range(3):
        log_email_event(pi["id"], "bounced")
    ok, message = check_rate_limit()
    assert not ok and "Bounce rate" in message
