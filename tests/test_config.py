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
