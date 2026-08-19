import sys, traceback, time, json
sys.path.insert(0, '.')
from database import init_db, get_connection, get_publications, get_investigator
from config import USE_OLLAMA, AUTO_APPROVE_THRESHOLD, MIN_EMAIL_CONFIDENCE_SCORE
from matching import match_student_to_professors
from email_generator import generate_email
from orchestrator import _classify_field
init_db()

conn = get_connection()
c = conn.cursor()
c.execute("SELECT id FROM student_profiles ORDER BY id DESC LIMIT 1")
student_profile_id = c.fetchone()["id"]
conn.close()

matches = match_student_to_professors(student_profile_id, top_n=5)

for i, match in enumerate(matches):
    pubs = get_publications(match.investigator_id)
    print(f"\n[{i+1}] {match.name} score={match.score:.0f} pubs={len(pubs)}")
    try:
        t0 = time.time()
        subject, body, conf = generate_email(
            pi_name=match.name, pi_title=match.title, keywords="",
            research_summary="", publications=pubs,
            department=match.department, student_profile=None,
            use_ollama=USE_OLLAMA, has_attachments=True,
            field_type=_classify_field(match.department, match.matched_keywords),
            match_score=match.score,
            strongest_overlap=", ".join(match.matched_keywords[:3]),
        )
        print(f"  OK conf={conf:.2f} ({time.time()-t0:.1f}s)")
    except Exception as e:
        print(f"  ERROR: {e}")
        traceback.print_exc()
