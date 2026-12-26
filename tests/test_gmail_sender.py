"""Tests for gmail_sender module."""

import sys
import json
from pathlib import Path
from unittest.mock import patch, MagicMock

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
            gmail_sender._creds = mock_creds
            assert gmail_sender.is_available() is True


class TestDeliver:
    def _service(self, monkeypatch, outcome):
        import gmail_sender
        service = MagicMock()
        service.users().messages().send().execute.side_effect = outcome
        monkeypatch.setattr(gmail_sender, "_get_service", lambda: service)
        return gmail_sender

    def _http_error(self, status):
        from googleapiclient.errors import HttpError
        return HttpError(MagicMock(status=status, reason="x"), b"{}")

    def test_not_connected(self):
        import gmail_sender
        assert gmail_sender.deliver("a@utoronto.ca", "Hi", "Hello").status == "failed"

    def test_success_returns_ids(self, monkeypatch):
        result = self._service(monkeypatch, [{"id": "m1", "threadId": "t1"}]).deliver("a@utoronto.ca", "Hi", "Hello")
        assert (result.status, result.message_id, result.thread_id) == ("sent", "m1", "t1")

    def test_rejection_is_a_plain_failure(self, monkeypatch):
        assert self._service(monkeypatch, self._http_error(400)).deliver("a@utoronto.ca", "Hi", "x").status == "failed"

    @pytest.mark.parametrize("status", [500, 503])
    def test_server_error_is_uncertain(self, monkeypatch, status):
        from delivery import UncertainSend
        with pytest.raises(UncertainSend):
            self._service(monkeypatch, self._http_error(status)).deliver("a@utoronto.ca", "Hi", "x")

    def test_dropped_connection_is_uncertain(self, monkeypatch):
        from delivery import UncertainSend
        with pytest.raises(UncertainSend):
            self._service(monkeypatch, ConnectionError("gone")).deliver("a@utoronto.ca", "Hi", "x")

    def test_message_has_recipient_and_attachment(self, tmp_path):
        import base64
        import email
        import gmail_sender
        pdf = tmp_path / "Resume.pdf"
        pdf.write_bytes(b"%PDF")
        raw = gmail_sender._build_message("a@utoronto.ca", "Line one\nBcc: x@evil.com", "Hello", [str(pdf)])
        msg = email.message_from_bytes(base64.urlsafe_b64decode(raw))
        assert msg["To"] == "a@utoronto.ca" and msg["Bcc"] is None
        assert msg.get_payload()[1].get_filename() == "Resume.pdf"


def test_every_message_is_listed_in_a_busy_inbox(monkeypatch):
    import gmail_sender
    asked = []

    class Pages:
        def users(self): return self
        def messages(self): return self

        def list(self, q, pageToken=None, **_):
            asked.append(q)
            self.start = int(pageToken or 0)
            return self

        def execute(self):
            page = {"messages": [{"id": str(i), "threadId": "t"} for i in range(self.start, min(self.start + 500, 1200))]}
            return {**page, "nextPageToken": str(self.start + 500)} if self.start + 500 < 1200 else page
    monkeypatch.setattr(gmail_sender, "_get_service", Pages)
    assert len(gmail_sender.list_recent_message_ids(days=4)) == 1200
    assert "newer_than:4d" in asked[0] and "in:inbox" not in asked[0]
