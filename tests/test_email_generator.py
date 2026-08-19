import pytest
from config import CONTACT_NAME


def test_generate_email_returns_tuple():
    from email_generator import generate_email
    result = generate_email(
        pi_name="Dr. Jane Smith",
        pi_title="Assistant Professor",
        keywords="bioinformatics, genomics",
        research_summary="Computational biology research",
        publications=[],
        department="Computer Science",
        use_ollama=False,
    )
    assert isinstance(result, tuple)
    assert len(result) == 3


def test_generate_email_has_subject():
    from email_generator import generate_email
    subject, body, confidence = generate_email(
        pi_name="Dr. Jane Smith",
        pi_title="Assistant Professor",
        keywords="bioinformatics",
        research_summary="Computational biology",
        publications=[],
        department="Computer Science",
        use_ollama=False,
    )
    assert isinstance(subject, str)
    assert len(subject) > 0


def test_generate_email_has_body():
    from email_generator import generate_email
    subject, body, confidence = generate_email(
        pi_name="Dr. Jane Smith",
        pi_title="Assistant Professor",
        keywords="bioinformatics",
        research_summary="Computational biology",
        publications=[],
        department="Computer Science",
        use_ollama=False,
    )
    assert isinstance(body, str)
    assert len(body) > 0


def test_generate_email_mentions_professor():
    from email_generator import generate_email
    _, body, _ = generate_email(
        pi_name="Dr. Jane Smith",
        pi_title="Assistant Professor",
        keywords="bioinformatics",
        research_summary="Computational biology",
        publications=[],
        department="Computer Science",
        use_ollama=False,
    )
    assert "Smith" in body


def test_generate_email_has_signature():
    from email_generator import generate_email
    _, body, _ = generate_email(
        pi_name="Dr. Jane Smith",
        pi_title="Assistant Professor",
        keywords="bioinformatics",
        research_summary="Computational biology",
        publications=[],
        department="Computer Science",
        use_ollama=False,
    )
    assert CONTACT_NAME in body


def test_generate_email_under_200_words():
    from email_generator import generate_email
    _, body, _ = generate_email(
        pi_name="Dr. Jane Smith",
        pi_title="Assistant Professor",
        keywords="bioinformatics",
        research_summary="Computational biology",
        publications=[],
        department="Computer Science",
        use_ollama=False,
    )
    assert len(body.split()) <= 200


def test_generate_email_with_publications():
    from email_generator import generate_email
    pubs = [
        {
            "title": "Single-cell RNA-seq reveals novel cell types",
            "journal": "Nature",
            "year": 2024,
        }
    ]
    _, body, confidence = generate_email(
        pi_name="Dr. Jane Smith",
        pi_title="Assistant Professor",
        keywords="bioinformatics, single-cell",
        research_summary="Computational biology and single-cell RNA-seq",
        publications=pubs,
        department="Computer Science",
        use_ollama=False,
    )
    assert "Dear Dr. Smith" in body
    assert confidence == 0.9


def test_generate_email_template_mode():
    from email_generator import generate_email
    subject, body, confidence = generate_email(
        pi_name="Dr. Jane Smith",
        pi_title="Assistant Professor",
        keywords="bioinformatics",
        research_summary="Computational biology",
        publications=[],
        department="Computer Science",
        use_ollama=False,
    )
    assert subject
    assert body
    assert "Smith" in body


def test_generate_email_confidence_is_number():
    from email_generator import generate_email
    _, _, confidence = generate_email(
        pi_name="Dr. Jane Smith",
        pi_title="Assistant Professor",
        keywords="bioinformatics",
        research_summary="Computational biology",
        publications=[],
        department="Computer Science",
        use_ollama=False,
    )
    assert isinstance(confidence, (int, float))
    assert 0 <= confidence <= 1
