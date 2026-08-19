import sys, os, json
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from database import init_db, get_connection, get_student_profile, get_publications
from matching import match_student_to_professors
from email_generator import generate_email

init_db()

print('=' * 70)
print('PHASE D3: DRY-RUN AFTER FIXES')
print('=' * 70)
print()

# Run matching
print('Running matching against all non-excluded PIs...')
all_matches = match_student_to_professors(1, top_n=1054)
print(f'Total matches returned: {len(all_matches)}')
print()

# Score distribution
print('=' * 70)
print('[1] SCORE DISTRIBUTION (after fixes)')
print('=' * 70)
print()

scores = [m.score for m in all_matches]
above_50 = [m for m in all_matches if m.score > 50]
above_60 = [m for m in all_matches if m.score > 60]
above_70 = [m for m in all_matches if m.score > 70]

print(f'Total matches: {len(all_matches)}')
print(f'  Score > 50: {len(above_50)} ({len(above_50)/len(all_matches)*100:.1f}%)')
print(f'  Score > 60: {len(above_60)} ({len(above_60)/len(all_matches)*100:.1f}%)')
print(f'  Score > 70: {len(above_70)} ({len(above_70)/len(all_matches)*100:.1f}%)')
print()

# Score histogram
print('Score histogram:')
buckets = [(0, 20), (20, 30), (30, 40), (40, 50), (50, 60), (60, 70), (70, 80), (80, 100)]
for low, high in buckets:
    count = len([s for s in scores if low <= s < high])
    bar = '#' * (count // 2) if count > 0 else ''
    print(f'  {low:3d}-{high:3d}: {count:4d} {bar}')
print()

# Check availability updates
print('=' * 70)
print('[2] AVAILABILITY CHECK')
print('=' * 70)
print()

c = get_connection()
cursor = c.cursor()
cursor.execute('SELECT COUNT(*) as cnt FROM investigators WHERE lab_status = "accepting" AND excluded = 0')
accepting = cursor.fetchone()['cnt']
print(f'PIs with lab_status = "accepting": {accepting}')
print()

# Top 3 matches with email bodies
print('=' * 70)
print('[3] TOP 3 MATCHES - FULL EMAIL BODIES')
print('=' * 70)
print()

student = get_student_profile(1)
matches_with_email = [m for m in all_matches if m.email][:3]

for i, match in enumerate(matches_with_email, 1):
    pubs = get_publications(match.investigator_id)
    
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
    
    print(f'--- Match #{i} ---')
    print(f'  PI: {match.name}')
    print(f'  Department: {match.department}')
    print(f'  Email: {match.email}')
    print(f'  Score: {match.score}')
    print(f'  Confidence: {confidence}')
    print(f'  Lab Status: {match.lab_status}')
    print(f'  Publications: {len(pubs)}')
    print(f'  Matched Keywords: {match.matched_keywords[:5]}')
    print(f'  Subject: {subject}')
    print(f'  Body:')
    print(f'  {body}')
    print()

# Confidence score analysis
print('=' * 70)
print('[4] CONFIDENCE SCORE ANALYSIS')
print('=' * 70)
print()

# Generate emails for top 10 to check confidence distribution
confidences = []
for match in all_matches[:10]:
    if match.email:
        pubs = get_publications(match.investigator_id)
        _, _, conf = generate_email(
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
        confidences.append(conf)

print(f'Confidence scores for top 10 matches with email:')
for i, conf in enumerate(confidences, 1):
    print(f'  #{i}: {conf}')
print()
print(f'Unique confidence values: {set(confidences)}')
print()

print('=' * 70)
print('DRY-RUN COMPLETE')
print('=' * 70)
