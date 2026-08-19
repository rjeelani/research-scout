import sys, os, json
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from database import init_db, get_connection, get_student_profile, get_publications
from email_generator import generate_email

init_db()

print('=' * 70)
print('REGENERATING BABAIAN EMAIL WITH NEW PROMPT')
print('=' * 70)
print()

# Get Babaian match
from matching import match_student_to_professors
all_matches = match_student_to_professors(1, top_n=10)
babaian = [m for m in all_matches if 'Babaian' in m.name][0]

pubs = get_publications(babaian.investigator_id)
student = get_student_profile(1)

print(f'PI: {babaian.name}')
print(f'Department: {babaian.department}')
print(f'Publications: {len(pubs)}')
print(f'Score: {babaian.score}')
print()

# Generate email
subject, body, confidence = generate_email(
    pi_name=babaian.name,
    pi_title=babaian.title,
    keywords="",
    research_summary="",
    publications=pubs,
    department=babaian.department,
    student_profile=student,
    use_ollama=True,
    has_attachments=True,
    field_type="unknown",
    match_score=babaian.score,
    strongest_overlap=", ".join(babaian.matched_keywords[:3]),
)

print(f'Subject: {subject}')
print(f'Confidence: {confidence}')
print()
print('Body:')
print(body)
print()

# Check for third-person references
print('=' * 70)
print('QUALITY CHECKS')
print('=' * 70)
print()

# Check for third-person references
import re
third_person_patterns = [
    r'(?:Dr\.|Professor|Prof\.)\s+\w+\'s\s+(?:work|research|paper|study)',
    r'(?:Dr\.|Professor|Prof\.)\s+\w+\s+(?:is|was|has)',
]
has_third_person = any(re.search(p, body) for p in third_person_patterns)
print(f'Third-person references: {"FOUND" if has_third_person else "None (good)"}')

# Check structure (3 sentences)
sentences = [s.strip() for s in re.split(r'[.!?]+', body) if s.strip()]
print(f'Sentence count: {len(sentences)}')

# Check if question is specific to the paper
has_generic_question = any(phrase in body.lower() for phrase in [
    'do you have space',
    'are you accepting',
    'open positions',
    'join your lab',
])
print(f'Generic question: {"FOUND (bad)" if has_generic_question else "None (good)"}')

# Check for direct address
uses_your = 'your' in body.lower()
print(f'Uses "your" (direct address): {"Yes (good)" if uses_your else "No (check for third-person)"}')

print()
print('=' * 70)
print('REGENERATION COMPLETE')
print('=' * 70)
