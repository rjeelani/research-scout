"""Tests for scoring.py — PI relevance scoring engine."""
import pytest
from scoring import score_investigator, KEYWORD_WEIGHTS, DEPARTMENT_TIERS, SENIORITY_SCORES


class TestScoreInvestigator:
    def test_returns_tuple_of_four(self):
        result = score_investigator(
            name="Dr. Smith",
            title="Assistant Professor",
            department="Computer Science",
            keywords_str="bioinformatics, machine learning",
            research_summary="Computational biology research",
            publications=[],
        )
        assert len(result) == 4

    def test_score_range(self):
        score, breakdown, explanation, keywords = score_investigator(
            name="Dr. Smith",
            title="Assistant Professor",
            department="Computer Science",
            keywords_str="bioinformatics, machine learning",
            research_summary="Computational biology research",
            publications=[],
        )
        assert 0 <= score <= 100

    def test_breakdown_is_dict(self):
        _, breakdown, _, _ = score_investigator(
            name="Dr. Smith",
            title="Professor",
            department="Biology",
            keywords_str="",
            research_summary="",
            publications=[],
        )
        assert isinstance(breakdown, dict)

    def test_keywords_is_list(self):
        _, _, _, keywords = score_investigator(
            name="Dr. Smith",
            title="Professor",
            department="Biology",
            keywords_str="bioinformatics, genomics",
            research_summary="",
            publications=[],
        )
        assert isinstance(keywords, list)

    def test_high_weight_keywords_boost_score(self):
        score_high, _, _, _ = score_investigator(
            name="Dr. Smith",
            title="Assistant Professor",
            department="Computer Science",
            keywords_str="computational biology, deep learning, bioinformatics",
            research_summary="",
            publications=[],
        )
        score_low, _, _, _ = score_investigator(
            name="Dr. Smith",
            title="Assistant Professor",
            department="Computer Science",
            keywords_str="history, philosophy",
            research_summary="",
            publications=[],
        )
        assert score_high > score_low

    def test_assistant_professor_beats_emeritus(self):
        score_ap, _, _, _ = score_investigator(
            name="Dr. Smith",
            title="Assistant Professor",
            department="Biology",
            keywords_str="",
            research_summary="",
            publications=[],
        )
        score_em, _, _, _ = score_investigator(
            name="Dr. Smith",
            title="Emeritus Professor",
            department="Biology",
            keywords_str="",
            research_summary="",
            publications=[],
        )
        assert score_ap > score_em

    def test_publications_boost_score(self):
        score_with, _, _, _ = score_investigator(
            name="Dr. Smith",
            title="Assistant Professor",
            department="Biology",
            keywords_str="",
            research_summary="",
            publications=[
                {"title": "Paper 1", "year": 2024, "abstract": "genomics study"},
                {"title": "Paper 2", "year": 2023},
            ],
        )
        score_without, _, _, _ = score_investigator(
            name="Dr. Smith",
            title="Assistant Professor",
            department="Biology",
            keywords_str="",
            research_summary="",
            publications=[],
        )
        assert score_with > score_without

    def test_accepting_lab_boosts_score(self):
        score_acc, _, _, _ = score_investigator(
            name="Dr. Smith",
            title="Assistant Professor",
            department="Biology",
            keywords_str="",
            research_summary="",
            publications=[],
            lab_status="accepting",
        )
        score_full, _, _, _ = score_investigator(
            name="Dr. Smith",
            title="Assistant Professor",
            department="Biology",
            keywords_str="",
            research_summary="",
            publications=[],
            lab_status="full",
        )
        assert score_acc > score_full

    def test_verified_email_boosts_score(self):
        score_v, _, _, _ = score_investigator(
            name="Dr. Smith",
            title="Assistant Professor",
            department="Biology",
            keywords_str="",
            research_summary="",
            publications=[],
            email_verified="exact",
        )
        score_u, _, _, _ = score_investigator(
            name="Dr. Smith",
            title="Assistant Professor",
            department="Biology",
            keywords_str="",
            research_summary="",
            publications=[],
            email_verified=None,
        )
        assert score_v > score_u


class TestConstants:
    def test_keyword_weights_are_positive(self):
        for kw, weight in KEYWORD_WEIGHTS.items():
            assert weight > 0, f"Keyword '{kw}' has non-positive weight"

    def test_department_tiers_have_three_levels(self):
        assert 1 in DEPARTMENT_TIERS
        assert 2 in DEPARTMENT_TIERS
        assert 3 in DEPARTMENT_TIERS

    def test_seniority_scores_cover_titles(self):
        assert "assistant professor" in SENIORITY_SCORES
        assert "emeritus" in SENIORITY_SCORES
