"""Tests for config loading."""

import sys
import os
from pathlib import Path

# Ensure project root is on path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config import get_config, SEND_WINDOW_ENABLED


def test_config_loads():
    """get_config() returns a dict."""
    cfg = get_config()
    assert isinstance(cfg, dict)


def test_config_has_required_keys():
    """config dict contains required keys."""
    cfg = get_config()
    assert "contact_name" in cfg
    assert "auto_approve_threshold" in cfg
    assert "use_ollama" in cfg


def test_config_send_window_enabled():
    """SEND_WINDOW_ENABLED defaults to False."""
    assert SEND_WINDOW_ENABLED is False


def test_example_values_do_not_count_as_yours(monkeypatch):
    import config
    monkeypatch.setenv("SENDER_EMAIL", "you@gmail.com")
    assert config._setting("sender_email", "SENDER_EMAIL", "") == ""


def test_emptied_setting_stays_empty(monkeypatch):
    import config
    monkeypatch.setenv("STUDENT_MAJOR", "biology")
    config.save_settings(student_major="")
    assert config.STUDENT_MAJOR == "" and config._setting("student_major", "STUDENT_MAJOR", "") == ""
    config.save_settings(student_major="physics")
    assert config._setting("student_major", "STUDENT_MAJOR", "") == "physics"


def test_running_automation_notices_practice_mode():
    import json
    import config
    config.save_settings(dry_run=False)
    assert config.DRY_RUN is False
    with open(config.CONFIG_PATH, "w") as f:  # another process switches it back
        json.dump({"dry_run": True}, f)
    os.utime(config.CONFIG_PATH, ns=(1, 1))
    config.refresh()
    assert config.DRY_RUN is True
    config.save_settings(dry_run=False)
    with open(config.CONFIG_PATH, "w") as f:
        f.write("{ broken")
    os.utime(config.CONFIG_PATH, ns=(2, 2))
    config.refresh()
    assert config.DRY_RUN is True


def test_transcript_is_only_attached_when_turned_on():
    import config
    for path in (config.RESUME_PATH, config.TRANSCRIPT_PATH):
        with open(path, "wb") as f:
            f.write(b"%PDF")
    assert config.get_attachments() == [config.RESUME_PATH]
    config.save_settings(attach_transcript=True)
    assert config.get_attachments() == [config.RESUME_PATH, config.TRANSCRIPT_PATH]
