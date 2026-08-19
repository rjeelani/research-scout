"""Tests for CLI commands."""

import sys
from pathlib import Path
from io import StringIO
from contextlib import redirect_stdout, redirect_stderr
from argparse import Namespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from run import cmd_config, cmd_status


def test_cmd_config():
    """cmd_config() runs without error."""
    buf = StringIO()
    args = Namespace()
    with redirect_stdout(buf), redirect_stderr(buf):
        cmd_config(args)


def test_cmd_status():
    """cmd_status() runs without error."""
    buf = StringIO()
    args = Namespace()
    with redirect_stdout(buf), redirect_stderr(buf):
        cmd_status(args)
