"""Tests for rate_limiter.py — email rate limiting."""
import pytest

def test_check_rate_limit_returns_tuple(mock_db):
    from rate_limiter import check_rate_limit
    ok, msg = check_rate_limit()
    assert isinstance(ok, bool)
    assert isinstance(msg, str)

def test_check_followup_limit_returns_tuple(mock_db):
    from rate_limiter import check_followup_limit
    ok, msg = check_followup_limit(1)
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

def test_bounce_rate_zero(mock_db):
    from rate_limiter import get_bounce_rate
    rate = get_bounce_rate()
    assert rate == 0.0
