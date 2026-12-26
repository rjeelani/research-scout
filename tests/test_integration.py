"""Integration test for the full pipeline."""

import json


def test_full_pipeline_dry_run(mock_db):
    """Create student profile, insert investigator, run pipeline with dry_run."""
    from orchestrator import auto_generate_and_send

    cursor = mock_db.cursor()

    # Insert a student profile
    cursor.execute(
        """INSERT INTO student_profiles (name, skills, research_interests, top_courses, projects, created_date, updated_date)
           VALUES (?, ?, ?, ?, ?, '2026-01-01', '2026-01-01')""",
        (
            "Test Student",
            json.dumps(["Python", "R", "machine learning"]),
            json.dumps([{"topic": "computational biology", "confidence": 0.9}]),
            json.dumps([{"course": "CSC108 Python", "grade": "A"}]),
            json.dumps([{"name": "scRNA-seq pipeline"}]),
        ),
    )
    student_id = cursor.lastrowid

    # Insert an institution
    cursor.execute("INSERT INTO institutions (name, type) VALUES (?, ?)", ("TestU", "test"))
    inst_id = cursor.lastrowid

    # Insert an investigator with email
    cursor.execute(
        """INSERT INTO investigators
           (name, title, email, department, institution_id, lab_status, score, keywords, research_summary)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            "Dr. Test Professor",
            "Assistant Professor",
            "test.prof@utoronto.ca",
            "Computer Science",
            inst_id,
            "accepting",
            85.0,
            "bioinformatics, machine learning",
            "Computational biology research",
        ),
    )
    inv_id = cursor.lastrowid
    cursor.execute(
        "INSERT INTO pipeline_status (investigator_id, status) VALUES (?, 'pending')",
        (inv_id,),
    )
    mock_db.commit()

    # Run the pipeline in dry_run mode
    results = auto_generate_and_send(
        student_profile_id=student_id,
        max_emails=5,
        dry_run=True,
        use_ollama=False,
    )

    # Verify results structure
    assert isinstance(results, dict)
    assert "generated" in results
    assert "sent" in results
    assert "drafts" in results
    assert "failed" in results

    # In dry_run, no emails should be sent
    assert results["sent"] == 0
