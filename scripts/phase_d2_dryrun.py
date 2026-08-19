import sys, os, json
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from database import init_db, get_connection, get_student_profile, get_publications
from matching import match_student_to_professors

init_db()

print('=' * 70)
print('PHASE D2: FULL MATCHING DRY-RUN')
print('=' * 70)
print()

# Run matching for all non-excluded PIs
print('Running matching against all non-excluded PIs...')
all_matches = match_student_to_professors(1, top_n=1054)
print(f'Total matches returned: {len(all_matches)}')
print()

# Score distribution
print('=' * 70)
print('[1] SCORE DISTRIBUTION')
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

# Top 20 matches
print('=' * 70)
print('[2] TOP 20 MATCHES BY SCORE')
print('=' * 70)
print()

for i, match in enumerate(all_matches[:20], 1):
    pubs = get_publications(match.investigator_id)
    recent_pubs = [p for p in pubs if (p.get('year') or 0) >= 2023]
    
    print(f'--- #{i} ---')
    print(f'  Name: {match.name}')
    print(f'  Department: {match.department}')
    print(f'  Score: {match.score}')
    print(f'  Breakdown:')
    for key, value in match.breakdown.items():
        print(f'    {key}: {value}')
    print(f'  Matched keywords: {match.matched_keywords[:5]}')
    print(f'  Publications: {len(pubs)} total, {len(recent_pubs)} recent')
    print(f'  Email: {match.email or "(none)"}')
    print(f'  Explanation: {match.explanation}')
    print()

# Identify false positives
print('=' * 70)
print('[3] FALSE POSITIVE ANALYSIS')
print('=' * 70)
print()

clinical_departments = ['dalla lana', 'public health', 'epidemiology', 'biostatistics', 
                        'social & behavioural', 'occupational', 'clinical']
computational_keywords = ['machine learning', 'deep learning', 'neural', 'algorithm', 
                          'data science', 'computational', 'bioinformatics']

false_positives = []
for match in all_matches:
    if match.score < 40:
        continue
    
    dept_lower = match.department.lower()
    is_clinical = any(clinical in dept_lower for clinical in clinical_departments)
    
    ml_in_keywords = any(ml in (match.matched_keywords or []) for ml in ['machine learning', 'deep learning', 'neural', 'algorithm'])
    
    if is_clinical and ml_in_keywords:
        false_positives.append(match)

print(f'Potential false positives (clinical dept + ML keywords): {len(false_positives)}')
print()
for fp in false_positives[:10]:
    print(f'  {fp.name} ({fp.department})')
    print(f'    Score: {fp.score}, Matched: {fp.matched_keywords[:3]}')
    print()

# Generate 10 highest-scoring drafts
print('=' * 70)
print('[4] TOP 10 DRAFTS FOR REVIEW')
print('=' * 70)
print()

from email_generator import generate_email

student = get_student_profile(1)

# Get matches with emails
matches_with_email = [m for m in all_matches if m.email][:10]

for i, match in enumerate(matches_with_email, 1):
    pubs = get_publications(match.investigator_id)
    field_type = 'unknown'
    
    try:
        subject, body, confidence = generate_email(
            pi_name=match.name,
            pi_title=match.title,
            keywords="",
            research_summary="",
            publications=pubs,
            department=match.department,
            student_profile=student,
            use_ollama=False,
            has_attachments=True,
            field_type=field_type,
            match_score=match.score,
            strongest_overlap=", ".join(match.matched_keywords[:3]),
        )
        
        print(f'--- Draft #{i} ---')
        print(f'  PI: {match.name}')
        print(f'  Department: {match.department}')
        print(f'  Email: {match.email}')
        print(f'  Score: {match.score}')
        print(f'  Confidence: {confidence}')
        print(f'  Publications: {len(pubs)}')
        print(f'  Subject: {subject}')
        print(f'  Body:')
        print(f'  {body[:500]}...' if len(body) > 500 else f'  {body}')
        print()
    except Exception as e:
        print(f'  Draft #{i}: Error - {e}')
        print()

print('=' * 70)
print('DRY-RUN COMPLETE')
print('=' * 70)
