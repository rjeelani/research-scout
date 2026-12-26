"""Tests for email_discovery module."""

import pytest
from unittest.mock import patch
from email_discovery import EmailDiscovery


class TestEmailDiscovery:
    def test_discover_email_returns_none_when_no_strategies_work(self, mock_db, sample_investigator):
        discovery = EmailDiscovery()
        inv = {"id": sample_investigator, "name": "Jane Smith", "profile_url": None, "institution_name": "UTSC"}
        with patch.object(discovery, "_try_strategy", return_value=None):
            result = discovery.discover_email(inv)
            assert result is None

    def test_validate_email_valid(self, mock_db):
        discovery = EmailDiscovery()
        assert discovery._validate_email("jane.smith@utoronto.ca", "UTSC") is True

    def test_validate_email_no_at(self, mock_db):
        discovery = EmailDiscovery()
        assert discovery._validate_email("invalid", "UTSC") is False

    def test_validate_email_junk_prefix(self, mock_db):
        discovery = EmailDiscovery()
        assert discovery._validate_email("noreply@utoronto.ca", "UTSC") is False

    def test_validate_email_long_prefix(self, mock_db):
        discovery = EmailDiscovery()
        long_prefix = "a" * 65
        assert discovery._validate_email(f"{long_prefix}@utoronto.ca", "UTSC") is False

    def test_validate_email_no_dot_in_domain(self, mock_db):
        discovery = EmailDiscovery()
        assert discovery._validate_email("user@localhost", "UTSC") is False

    def test_try_institutional_pattern(self, mock_db, sample_investigator):
        discovery = EmailDiscovery()
        inv = {"id": sample_investigator, "name": "Jane Smith", "institution_name": "UTSC"}
        result = discovery._try_institutional_pattern(inv)
        assert result is not None
        assert "@" in result

    def test_try_institutional_pattern_single_name(self, mock_db):
        discovery = EmailDiscovery()
        inv = {"id": 1, "name": "Madonna", "institution_name": "UTSC"}
        result = discovery._try_institutional_pattern(inv)
        assert result is None


class TestIsInstitutionalEmail:
    def test_accepts_utoronto(self):
        from email_discovery import _is_institutional_email
        assert _is_institutional_email("pingzhao.hu@utoronto.ca") is True

    def test_accepts_rrna(self):
        from email_discovery import _is_institutional_email
        assert _is_institutional_email("artem@rrna.ca") is True

    def test_rejects_telus(self):
        from email_discovery import _is_institutional_email
        assert _is_institutional_email("ericyoung@telus.net") is False

    def test_rejects_gmail(self):
        from email_discovery import _is_institutional_email
        assert _is_institutional_email("someone@gmail.com") is False

    def test_rejects_government(self):
        from email_discovery import _is_institutional_email
        assert _is_institutional_email("tom.wong@phac-aspc.gc.ca") is False

    def test_rejects_hotmail(self):
        from email_discovery import _is_institutional_email
        assert _is_institutional_email("test@hotmail.com") is False

    def test_rejects_yahoo(self):
        from email_discovery import _is_institutional_email
        assert _is_institutional_email("test@yahoo.com") is False

    def test_rejects_outlook(self):
        from email_discovery import _is_institutional_email
        assert _is_institutional_email("test@outlook.com") is False

    def test_rejects_rogers(self):
        from email_discovery import _is_institutional_email
        assert _is_institutional_email("test@rogers.com") is False

    def test_rejects_bell(self):
        from email_discovery import _is_institutional_email
        assert _is_institutional_email("test@bell.net") is False

    def test_rejects_shaw(self):
        from email_discovery import _is_institutional_email
        assert _is_institutional_email("test@shaw.ca") is False

    @pytest.mark.parametrize("domain", ["uhn.ca", "sickkids.ca", "camh.ca", "sunnybrook.ca", "sri.utoronto.ca",
                                        "lunenfeld.ca", "oicr.on.ca", "unityhealth.to"])
    def test_accepts_research_hospitals(self, domain):
        from email_discovery import _is_institutional_email
        assert _is_institutional_email(f"test@{domain}") is True

    @pytest.mark.parametrize("domain", ["sickkids.ca.evil.com", "notsickkids.ca", "evil-uhn.ca"])
    def test_rejects_lookalikes(self, domain):
        from email_discovery import _is_institutional_email
        assert _is_institutional_email(f"test@{domain}") is False

    def test_rejects_vha(self):
        from email_discovery import _is_institutional_email
        assert _is_institutional_email("test@vha.ca") is False

    def test_accepts_edu(self):
        from email_discovery import _is_institutional_email
        assert _is_institutional_email("test@mit.edu") is True

    def test_accepts_ac_uk(self):
        from email_discovery import _is_institutional_email
        assert _is_institutional_email("test@oxford.ac.uk") is True

    def test_rejects_random_ca(self):
        from email_discovery import _is_institutional_email
        assert _is_institutional_email("test@randomcompany.ca") is False

    def test_rejects_none(self):
        from email_discovery import _is_institutional_email
        assert _is_institutional_email(None) is False

    def test_rejects_empty(self):
        from email_discovery import _is_institutional_email
        assert _is_institutional_email("") is False

    def test_rejects_no_at(self):
        from email_discovery import _is_institutional_email
        assert _is_institutional_email("invalid") is False
