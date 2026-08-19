"""Tests for automation.py — daemon and pipeline."""
import os
import json
import pytest

def test_setup_logging(tmp_path):
    from automation import setup_logging
    log_file = str(tmp_path / "test.log")
    setup_logging(log_file, "INFO")
    assert os.path.isfile(log_file)

def test_load_state_default(tmp_path):
    from automation import _load_state
    state = _load_state(str(tmp_path / "nonexistent.json"))
    assert isinstance(state, dict)
    assert "cycles_completed" in state

def test_save_and_load_state(tmp_path):
    from automation import _load_state, _save_state
    state_path = str(tmp_path / "state.json")
    state = {"cycles_completed": 5, "total_sent": 10}
    _save_state(state_path, state)
    loaded = _load_state(state_path)
    assert loaded["cycles_completed"] == 5
    assert loaded["total_sent"] == 10

def test_get_status_returns_string(mock_db):
    from automation import get_status
    status = get_status()
    assert isinstance(status, str)
    assert "Pipeline Status" in status
