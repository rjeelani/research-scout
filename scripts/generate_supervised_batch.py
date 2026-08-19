import sys, os, json
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from database import init_db, get_connection, get_student_profile, get_publications, insert_email_draft
from email_generator import generate_email, _select_best_paper
from matching import match_student_to_professors
from datetime import datetime

init_db()
conn = get_connection()
c = conn.cursor()

print('=' * 70)
print('GENERATING SUPERVISED SEND BATCH — TOP 3 PIs')
print('=' * 70)
print()

# Get top 3 matches with emails
all_matches = match_student_to_professors(1, top_n=10)
top3 = [m for m in all_matches if m.email][:3]

student = get_student_profile(1)
student_interests = json.loads(student.get('research_interests', '[]') or '[]')

drafts = []

for i, match in enumerate(top3, 1):
    pubs = get_publications(match.investigator_id)
    best_paper = _select_best_paper(pubs, student_interests)
    
    print(f'--- PI #{i}: {match.name} ---')
    print(f'  Email: {match.email}')
    print(f'  Score: {match.score}')
    print(f'  Paper: {best_paper.get("title", "N/A") if best_paper else "None"}')
    print()
    
    # Generate email
    subject, body, confidence = generate_email(
        pi_name=match.name,
        pi_title=match.title,
        keywords="",
        research_summary="",
        publications=pubs,
        department=match.department,
        student_profile=student,
        use_ollama=True,
        has_attachments=True,
        field_type="unknown",
        match_score=match.score,
        strongest_overlap=", ".join(match.matched_keywords[:3]),
    )
    
    print(f'  Subject: {subject}')
    print(f'  Confidence: {confidence}')
    print(f'  Body:')
    print(f'  {body}')
    print()
    
    # Create draft
    idempotency_key = f"supervised_{match.investigator_id}_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    
    draft_id = insert_email_draft({
        "recipient_type": "investigator",
        "recipient_id": match.investigator_id,
        "recipient_name": match.name,
        "recipient_email": match.email,
        "draft_text": body,
        "subject": subject,
        "status": "draft",
        "confidence_score": confidence,
        "idempotency_key": idempotency_key,
        "sent_by": "supervised_batch",
        "email_source": "verified",
    })
    
    drafts.append({
        "draft_id": draft_id,
        "name": match.name,
        "email": match.email,
        "subject": subject,
        "body": body,
        "confidence": confidence,
        "score": match.score,
    })
    
    print(f'  Draft ID: {draft_id}')
    print()

print('=' * 70)
print('DRAFTS CREATED — READY FOR REVIEW')
print('=' * 70)
print()
print('Configuration:')
print(f'  DRY_RUN: false')
print(f'  TEST_MODE: false')
print(f'  SAFE_MODE: true')
print(f'  HUMAN_APPROVAL_REQUIRED_FIRST_N: 10')
print()
print('Drafts saved to database. To send, use:')
print('  python run.py send --draft-id <DRAFT_ID>')
print()
print('Or to send all 3:')
print('  python run.py send-all --supervised')
