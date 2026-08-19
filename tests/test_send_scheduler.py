import pytest
from datetime import datetime
from send_scheduler import (
    get_next_send_time, calculate_stagger_delay, is_within_rate_limit,
)


def test_get_next_send_time_returns_datetime():
    result = get_next_send_time()
    assert isinstance(result, datetime)


def test_calculate_stagger_delay_range():
    for i in range(50):
        delay = calculate_stagger_delay(i)
        assert 9 <= delay <= 15


def test_is_within_rate_limit_ok():
    ok, msg = is_within_rate_limit(recent_send_count_24h=5, recent_send_count_1h=2)
    assert ok is True
    assert msg == "OK"


def test_is_within_rate_limit_blocked():
    ok, msg = is_within_rate_limit(recent_send_count_24h=20, recent_send_count_1h=1)
    assert ok is False
    assert "Daily" in msg

    ok, msg = is_within_rate_limit(recent_send_count_24h=5, recent_send_count_1h=5)
    assert ok is False
    assert "Hourly" in msg
