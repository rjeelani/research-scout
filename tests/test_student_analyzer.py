"""Tests for student profile analysis."""

import pytest
import sys
from pathlib import Path
from unittest.mock import patch, MagicMock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from student_analyzer import (
    analyze_resume,
    analyze_transcript,
    generate_student_profile,
)

DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "attachments"
RESUME_PDF = DATA_DIR / "resume.pdf"
TRANSCRIPT_PDF = DATA_DIR / "transcript.pdf"


def test_analyze_resume_returns_dict():
    """analyze_resume returns dict with 'skills' key."""
    if RESUME_PDF.exists():
        result = analyze_resume(str(RESUME_PDF))
        assert isinstance(result, dict)
        assert "skills" in result
    else:
        pytest.skip("resume.pdf not found")


def test_analyze_transcript_returns_dict():
    """analyze_transcript returns dict with 'courses' key."""
    if TRANSCRIPT_PDF.exists():
        result = analyze_transcript(str(TRANSCRIPT_PDF))
        assert isinstance(result, dict)
        assert "courses" in result
    else:
        pytest.skip("transcript.pdf not found")


def test_generate_student_profile():
    """generate_student_profile returns dict with expected keys."""
    resume_data = {"skills": ["python", "ml"], "gpa": 3.8, "projects": [], "experience": []}
    transcript_data = {
        "courses": [{"course": "CS101", "grade": "A"}],
        "gpa": 3.8,
        "top_courses": [{"course": "CS101", "grade": "A"}],
        "grade_trend": "stable",
    }
    profile = generate_student_profile(resume_data, transcript_data, "Test Student")
    assert isinstance(profile, dict)
    assert "skills" in profile
    assert "gpa" in profile
