"""Tests for reporter module."""

import pytest
from unittest.mock import patch, MagicMock
from reporter import DailyReporter


class TestDailyReporter:
    def test_generate_report_returns_string(self, mock_db):
        reporter = DailyReporter()
        report = reporter.generate_report()
        assert isinstance(report, str)
        assert len(report) > 0

    def test_generate_report_contains_stats(self, mock_db):
        reporter = DailyReporter()
        report = reporter.generate_report()
        assert "Total" in report or "DATABASE" in report

    def test_send_report_returns_tuple(self, mock_db):
        reporter = DailyReporter()
        with patch("email_sender.send_email", return_value=(True, "OK")):
            ok, msg = reporter.send_report()
            assert ok is True

    def test_send_report_returns_false_on_failure(self, mock_db):
        reporter = DailyReporter()
        with patch("email_sender.send_email", return_value=(False, "Failed")):
            ok, msg = reporter.send_report()
            assert ok is False
