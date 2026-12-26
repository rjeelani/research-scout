import pytest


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
    assert "Test Student" in body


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
    assert "Single-cell RNA-seq reveals novel cell types" in body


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


def _write(**kwargs):
    from email_generator import generate_email
    return generate_email("Jane Smith", department="Biology", use_ollama=False, **kwargs)


def test_nothing_is_invented_when_nothing_is_known():
    _, body, confidence = _write()
    assert "paper" not in body and "genomics" not in body and "computational" not in body
    assert "Biology" in body
    assert confidence < 0.55  # too vague to send automatically


def test_confidence_rises_with_evidence():
    paper = {"title": "Gene drives in yeast", "year": 2025, "abstract": "We study drives."}
    assert _write(publications=[paper], keywords="genomics")[2] > _write(keywords="genomics")[2] > _write()[2]


@pytest.mark.parametrize("name,last", [
    ("Jane Smith, PhD", "Smith"), ("Smith, Jane", "Smith"), ("Juan van der Berg", "van der Berg"),
])
def test_last_names(name, last):
    from email_generator import _get_last_name
    assert _get_last_name(name) == last


@pytest.mark.parametrize("body,problem", [
    ('Your paper "A completely made up title here" was great?', "quotes a title"),
    ("Your work published in Nature Genetics is great?", "unknown journal"),
    ("Hello [NAME], do you have a spot?", "placeholders"),
])
def test_llm_output_with_invented_facts_is_rejected(body, problem):
    from email_generator import validate_body
    paper = {"title": "Real title of the paper", "journal": "Cell"}
    assert any(problem in failure for failure in validate_body(body + " word" * 45, paper))


def test_only_listed_interests_are_claimed():
    profile = {"skills": "[]", "research_interests": '[{"topic": "genomics"}]'}
    _, body, _ = _write(keywords="immunology, cancer", student_profile=profile)
    assert "interested in" not in body and "immunology" in body
    subject, body, _ = _write(keywords="genomics, cancer", student_profile=profile)
    assert "interested in genomics" in body and subject == "Undergraduate interested in genomics"


def _profile(*topics):
    import json
    return {"skills": "[]", "research_interests": json.dumps([{"topic": t} for t in topics])}


def test_a_coauthored_paper_is_not_called_theirs():
    paper = {"title": "Gene drives in yeast", "year": 2025, "authors": ["A One", "Jane Smith", "B Two"]}
    assert "which you co-authored" in _write(publications=[paper])[1]
    paper["authors"] = ["A One", "Jane Smith"]
    assert "your 2025 paper" in _write(publications=[paper])[1]


def test_on_topic_paper_is_chosen_and_terms_come_from_it():
    papers = [{"title": "Academic politics", "year": 2026, "authors": ["Jane Smith"], "abstract": "x"},
              {"title": "Neurons at rest", "year": 2022, "authors": ["Jane Smith"], "author_keywords": ["Sleep Spindles", "Mice", "Dragons"],
               "abstract": "We measured sleep spindles in mice."}]
    subject, body, _ = _write(publications=papers, student_profile=_profile("neuroscience"))
    assert "Neurons at rest" in body and "I'm interested in neuroscience" in body
    assert "sleep spindles" in body and "Dragons" not in body and "sleep spindles" in subject


def test_related_field_does_not_become_a_claimed_interest():
    body = _write(keywords="immunology", student_profile=_profile("ecology"))[1]
    assert "I'm interested in" not in body
