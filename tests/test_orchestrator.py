"""Tests for orchestrator functions."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from orchestrator import _classify_field


def test_classify_field_computational():
    assert _classify_field("Computer Science", ["machine learning"]) == "computational"


def test_classify_field_wet_lab():
    assert _classify_field("Biology", ["pcr", "cell culture"]) == "wet_lab"


def test_classify_field_clinical():
    assert _classify_field("Public Health", ["epidemiology"]) == "clinical"


def test_classify_field_statistics():
    assert _classify_field("Mathematics", ["regression"]) == "statistics"


def test_classify_field_general():
    assert _classify_field("History", ["archive research"]) == "general"
