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


def test_fit_beats_being_easy_to_reach(make_pi):
    from database import insert_publications, insert_student_profile
    from matching import match_student_to_professors
    reachable = make_pi("Ann Lee", "ann.lee@utoronto.ca", keywords="chemistry", lab_status="accepting")
    insert_publications(reachable["id"], [{"title": f"Water chemistry {i}", "year": 2099, "pmid": str(i)} for i in range(9)])
    fits = make_pi("Bob Jones", "", keywords="")
    insert_publications(fits["id"], [{"title": f"Hippocampal neurons {i}", "year": 2099, "pmid": str(i)} for i in range(4)])
    student = insert_student_profile({"name": "T", "research_interests": json.dumps([{"topic": "neuroscience", "confidence": 1}])})
    assert [m.name for m in match_student_to_professors(student)][0] == "Bob Jones"


@pytest.mark.parametrize("interest,text,expected", [
    ("neuroscience", "We record hippocampal neurons", True),
    ("neuroscience", "We study cell membranes", False),
    ("cancer genomics", "The wheat genome", False),
    ("cancer genomics", "Whole-genome sequencing of breast cancer", True),
    ("bee keeping", "Urban bee-keeping", True),
    ("ecology", "Gynecology clinics", False),
])
def test_interests_are_recognised(interest, text, expected):
    from research_terms import find
    assert bool(find(interest, text)) is expected


def test_a_passing_mention_is_not_a_reason_to_write():
    from research_terms import about
    assert not about("immunology", "Fungal gene networks", "Yeast also has an immune analogue.")
    assert about("immunology", "Fungal gene networks", "Immune cells respond. T cells do too.")
