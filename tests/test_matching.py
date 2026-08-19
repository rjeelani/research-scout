"""Tests for matching.py — student-to-professor matching."""
import json
import pytest


@pytest.fixture
def matching_investigators(db_conn, sample_institution):
    """Insert two investigators with pipeline records."""
    cursor = db_conn.cursor()
    cursor.execute(
        """INSERT INTO investigators
           (name, title, email, department, institution_id, lab_status, keywords, research_summary, score)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        ("Dr. Bio Inf", "Assistant Professor", "bio@uni.edu", "CS",
         sample_institution, "accepting", "bioinformatics, genomics, single-cell",
         "Research focuses on computational biology and single-cell RNA-seq", 90.0),
    )
    inv1 = cursor.lastrowid
    cursor.execute(
        """INSERT INTO investigators
           (name, title, email, department, institution_id, lab_status, keywords, research_summary, score)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        ("Dr. Chem Lab", "Associate Professor", "chem@uni.edu", "Chemistry",
         sample_institution, "unknown", "organic chemistry, synthesis",
         "Research focuses on chemical synthesis", 50.0),
    )
    inv2 = cursor.lastrowid
    db_conn.commit()
    return inv1, inv2


def test_match_returns_list(mock_db, sample_student_profile, matching_investigators):
    from matching import match_student_to_professors
    results = match_student_to_professors(sample_student_profile)
    assert isinstance(results, list)


def test_match_returns_match_result(mock_db, sample_student_profile, matching_investigators):
    from matching import match_student_to_professors
    results = match_student_to_professors(sample_student_profile)
    assert len(results) > 0
    for m in results:
        assert hasattr(m, "name")
        assert hasattr(m, "score")
        assert hasattr(m, "email")
        assert hasattr(m, "explanation")


def test_match_with_no_pis(mock_db, sample_student_profile):
    from matching import match_student_to_professors
    results = match_student_to_professors(sample_student_profile)
    assert results == []


def test_match_scores_above_zero(mock_db, sample_student_profile, matching_investigators):
    from matching import match_student_to_professors
    results = match_student_to_professors(sample_student_profile)
    assert len(results) > 0
    for m in results:
        assert m.score > 0


def test_match_sorted_by_score(mock_db, sample_student_profile, matching_investigators):
    from matching import match_student_to_professors
    results = match_student_to_professors(sample_student_profile)
    assert len(results) >= 2
    scores = [m.score for m in results]
    assert scores == sorted(scores, reverse=True)
