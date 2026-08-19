"""Tests for email templates."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from email_templates import init_default_templates, get_template_for_field, get_all_active_templates


def test_init_default_templates():
    """init_default_templates seeds templates."""
    init_default_templates()
    templates = get_all_active_templates()
    assert isinstance(templates, list)
    assert len(templates) > 0


def test_get_template_for_field():
    """returns template for each field type."""
    init_default_templates()
    for field in ("computational", "wet_lab", "clinical", "statistics", "general"):
        tpl = get_template_for_field(field)
        assert tpl is not None, f"No template found for field: {field}"


def test_get_all_active_templates():
    """returns list of templates with expected keys."""
    init_default_templates()
    templates = get_all_active_templates()
    assert isinstance(templates, list)
    for t in templates:
        assert isinstance(t, dict)
        assert "subject_template" in t
        assert "body_template" in t
