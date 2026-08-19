"""Tests for linkedin_scraper module."""

import pytest
from unittest.mock import patch, MagicMock
from linkedin_scraper import LinkedInScraper, TARGET_QUERIES


class TestLinkedInScraper:
    def test_scrape_all_disabled(self, mock_db):
        with patch("config._config", {"linkedin_enabled": False}):
            scraper = LinkedInScraper()
            result = scraper.scrape_all()
            assert result.get("skipped") is True

    def test_target_queries_not_empty(self):
        assert len(TARGET_QUERIES) > 0
        assert all(isinstance(q, str) for q in TARGET_QUERIES)

    def test_scrape_all_no_driver(self, mock_db):
        with patch("config._config", {"linkedin_enabled": True}):
            with patch("linkedin_scraper._get_linkedin_driver", return_value=None):
                scraper = LinkedInScraper()
                result = scraper.scrape_all()
                assert "error" in result
