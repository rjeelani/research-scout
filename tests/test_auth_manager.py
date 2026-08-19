"""Tests for auth_manager module."""

import os
import pytest
from unittest.mock import patch, MagicMock
from auth_manager import AuthManager


class TestAuthManager:
    def test_check_session_health_no_token(self, mock_db):
        auth = AuthManager()
        with patch("outlook_api.get_cached_token", return_value=None):
            with patch.object(auth, "attempt_silent_refresh", return_value=False):
                result = auth.check_session_health()
                assert result is False

    def test_check_session_health_with_token(self, mock_db):
        auth = AuthManager()
        with patch("outlook_api.get_cached_token", return_value=("abc", "refresh_token")):
            result = auth.check_session_health()
            assert result is True

    def test_is_reauth_pending_false(self, mock_db):
        auth = AuthManager()
        assert auth.is_reauth_pending() is False

    def test_clear_reauth_flag(self, mock_db, tmp_path):
        auth = AuthManager()
        # Manually set the flag path to tmp_path for testing
        import auth_manager
        old_flag = auth_manager.REAUTH_FLAG
        auth_manager.REAUTH_FLAG = str(tmp_path / "reauth_needed.txt")
        try:
            with open(auth_manager.REAUTH_FLAG, "w") as f:
                f.write("test")
            assert os.path.exists(auth_manager.REAUTH_FLAG)
            auth.clear_reauth_flag()
            assert not os.path.exists(auth_manager.REAUTH_FLAG)
        finally:
            auth_manager.REAUTH_FLAG = old_flag

    def test_get_auth_status_structure(self, mock_db):
        auth = AuthManager()
        with patch.object(auth, "check_session_health", return_value=True):
            with patch.object(auth, "is_reauth_pending", return_value=False):
                status = auth.get_auth_status()
                assert "session_valid" in status
                assert "reauth_pending" in status
                assert "last_check" in status
