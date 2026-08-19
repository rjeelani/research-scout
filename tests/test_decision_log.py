"""Tests for decision_log module."""

import json
import pytest
from datetime import date
from database import get_connection
from decision_log import (
    log_decision, log_skipped, log_sent, log_draft, log_followup,
    log_reply_classified, get_recent_decisions, get_decision_summary,
    get_decision_count,
)


class TestLogDecision:
    def test_log_basic_decision(self, mock_db, sample_investigator):
        log_decision(
            investigator_id=sample_investigator,
            action="sent",
            reason="Score above threshold",
            score=85.0,
            email_subject="Research opportunity",
            investigator_name="Jane Smith",
        )
        decisions = get_recent_decisions(limit=1)
        assert len(decisions) == 1
        assert decisions[0]["action"] == "sent"
        assert decisions[0]["score"] == 85.0

    def test_log_with_metadata(self, mock_db, sample_investigator):
        meta = {"draft_id": 42, "subject": "Test"}
        log_decision(
            investigator_id=sample_investigator,
            action="drafted",
            reason="Score below threshold",
            score=45.0,
            metadata=meta,
        )
        decisions = get_recent_decisions(limit=1)
        assert decisions[0]["metadata"] is not None
        parsed = json.loads(decisions[0]["metadata"])
        assert parsed["draft_id"] == 42


class TestLogHelpers:
    def test_log_skipped(self, mock_db, sample_investigator):
        log_skipped(sample_investigator, "No email found", 0)
        assert get_decision_count() == 1
        summary = get_decision_summary()
        assert summary.get("skip", 0) == 1

    def test_log_sent(self, mock_db, sample_investigator):
        log_sent(sample_investigator, "Auto-send", 80.0)
        summary = get_decision_summary()
        assert summary.get("send", 0) == 1

    def test_log_draft(self, mock_db, sample_investigator):
        log_draft(sample_investigator, "Below threshold", 50.0)
        assert get_decision_count() == 1

    def test_log_followup(self, mock_db, sample_investigator):
        log_followup(sample_investigator, "Follow-up sent")
        assert get_decision_count() == 1

    def test_log_reply_classified(self, mock_db, sample_investigator):
        log_reply_classified(sample_investigator, "Interested response")
        assert get_decision_count() == 1


class TestGetRecentDecisions:
    def test_returns_empty_when_none(self, mock_db):
        decisions = get_recent_decisions(limit=10)
        assert decisions == []

    def test_respects_limit(self, mock_db, sample_investigator):
        for i in range(5):
            log_skipped(sample_investigator, f"Reason {i}", 0)
        decisions = get_recent_decisions(limit=3)
        assert len(decisions) == 3


class TestGetDecisionSummary:
    def test_empty_summary(self, mock_db):
        summary = get_decision_summary()
        assert len(summary) == 0

    def test_summary_with_decisions(self, mock_db, sample_investigator):
        log_sent(sample_investigator, "test", 80.0)
        log_skipped(sample_investigator, "test", 0)
        summary = get_decision_summary()
        assert summary.get("send", 0) == 1
        assert summary.get("skip", 0) == 1


class TestGetDecisionCount:
    def test_count_empty(self, mock_db):
        assert get_decision_count() == 0

    def test_count_with_data(self, mock_db, sample_investigator):
        log_sent(sample_investigator, "test", 80.0)
        assert get_decision_count() == 1
