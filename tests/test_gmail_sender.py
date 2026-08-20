"""Tests for gmail_sender module."""

import sys
import os
import json
import tempfile
from pathlib import Path
from unittest.mock import patch, MagicMock, mock_open

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest


class TestGetPaths:
    def test_returns_tuple_of_strings(self):
        import gmail_sender
        creds, token = gmail_sender._get_paths()
        assert isinstance(creds, str)
        assert isinstance(token, str)

    def test_defaults_use_data_dir(self):
        import gmail_sender
        creds, token = gmail_sender._get_paths()
        assert "gmail_credentials.json" in creds
        assert "gmail_token.json" in token


class TestIsAvailable:
    def test_returns_false_when_no_credentials(self, tmp_path):
        import gmail_sender
        with patch.object(gmail_sender, "_get_paths", return_value=(str(tmp_path / "missing.json"), str(tmp_path / "missing_token.json"))):
            assert gmail_sender.is_available() is False

    def test_returns_false_when_no_token(self, tmp_path):
        import gmail_sender
        creds_file = tmp_path / "creds.json"
        creds_file.write_text("{}")
        with patch.object(gmail_sender, "_get_paths", return_value=(str(creds_file), str(tmp_path / "missing_token.json"))):
            assert gmail_sender.is_available() is False

    def test_returns_false_when_invalid_token(self, tmp_path):
        import gmail_sender
        creds_file = tmp_path / "creds.json"
        creds_file.write_text("{}")
        token_file = tmp_path / "token.json"
        token_file.write_text("invalid json")
        with patch.object(gmail_sender, "_get_paths", return_value=(str(creds_file), str(token_file))):
            assert gmail_sender.is_available() is False

    @patch("gmail_sender.Credentials")
    def test_returns_true_when_valid_token(self, mock_creds_cls, tmp_path):
        import gmail_sender
        creds_file = tmp_path / "creds.json"
        creds_file.write_text("{}")
        token_file = tmp_path / "token.json"
        token_file.write_text(json.dumps({
            "token": "fake_token",
            "refresh_token": "fake_refresh",
            "token_uri": "https://oauth2.googleapis.com/token",
            "client_id": "fake_client_id",
            "client_secret": "fake_secret",
            "scopes": ["https://www.googleapis.com/auth/gmail.send"],
        }))
        mock_creds = MagicMock()
        mock_creds.valid = True
        mock_creds.expired = False
        mock_creds_cls.from_authorized_user_file.return_value = mock_creds

        with patch.object(gmail_sender, "_get_paths", return_value=(str(creds_file), str(token_file))):
            gmail_sender._creds = None
            gmail_sender._service = None
            assert gmail_sender.is_available() is True


class TestGetAccountEmail:
    def test_returns_sender_email(self, monkeypatch):
        import gmail_sender
        import config
        monkeypatch.setitem(config._config, "sender_email", "student@example.com")
        email = gmail_sender.get_account_email()
        assert isinstance(email, str)
        assert "@" in email


class TestSendEmail:
    @patch("gmail_sender._load_token")
    def test_returns_error_when_no_service(self, mock_load):
        import gmail_sender
        gmail_sender._service = None
        gmail_sender._creds = None
        ok, msg = gmail_sender.send_email("test@example.com", "Test", "Hello")
        assert ok is False
        assert "not available" in msg.lower() or "setup" in msg.lower()

    @patch("gmail_sender.build")
    def test_returns_success_when_service_works(self, mock_build):
        import gmail_sender
        mock_service = MagicMock()
        mock_service.users().messages().send().execute.return_value = {"id": "msg123"}
        mock_build.return_value = mock_service

        gmail_sender._creds = MagicMock()
        gmail_sender._creds.valid = True
        gmail_sender._creds.expired = False
        gmail_sender._service = mock_service

        ok, msg = gmail_sender.send_email("test@example.com", "Test Subject", "Hello body")
        assert ok is True
        assert "msg123" in msg

    @patch("gmail_sender.build")
    def test_returns_error_when_send_fails(self, mock_build):
        import gmail_sender
        mock_service = MagicMock()
        mock_service.users().messages().send.side_effect = Exception("API error")
        mock_build.return_value = mock_service

        gmail_sender._creds = MagicMock()
        gmail_sender._creds.valid = True
        gmail_sender._creds.expired = False
        gmail_sender._service = mock_service

        ok, msg = gmail_sender.send_email("test@example.com", "Test", "Hello")
        assert ok is False
        assert "API error" in msg


class TestGetUnreadMessages:
    @patch("gmail_sender._load_token")
    def test_returns_empty_when_no_service(self, mock_load):
        import gmail_sender
        gmail_sender._service = None
        gmail_sender._creds = None
        result = gmail_sender.get_unread_messages()
        assert result == []

    @patch("gmail_sender.build")
    def test_returns_messages_when_available(self, mock_build):
        import gmail_sender
        mock_service = MagicMock()
        mock_service.users().messages().list().execute.return_value = {
            "messages": [{"id": "msg1", "threadId": "t1"}]
        }
        mock_service.users().messages().get().execute.return_value = {
            "id": "msg1",
            "snippet": "Thanks for your email",
            "payload": {
                "headers": [
                    {"name": "From", "value": "Prof Smith <smith@university.edu>"},
                    {"name": "Subject", "value": "Re: Research inquiry"},
                ]
            },
        }
        mock_build.return_value = mock_service

        gmail_sender._creds = MagicMock()
        gmail_sender._creds.valid = True
        gmail_sender._creds.expired = False
        gmail_sender._service = mock_service

        result = gmail_sender.get_unread_messages()
        assert len(result) == 1
        assert result[0]["sender_email"] == "smith@university.edu"
        assert result[0]["subject"] == "Re: Research inquiry"
        assert result[0]["message_id"] == "msg1"


class TestMarkAsRead:
    def test_returns_false_when_no_service(self):
        import gmail_sender
        gmail_sender._service = None
        gmail_sender._creds = None
        assert gmail_sender.mark_as_read("msg123") is False

    @patch("gmail_sender.build")
    def test_returns_true_when_successful(self, mock_build):
        import gmail_sender
        mock_service = MagicMock()
        mock_build.return_value = mock_service

        gmail_sender._creds = MagicMock()
        gmail_sender._creds.valid = True
        gmail_sender._creds.expired = False
        gmail_sender._service = mock_service

        assert gmail_sender.mark_as_read("msg123") is True
        mock_service.users().messages().modify.assert_called_once()
