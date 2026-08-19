import sys, os, json
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from database import init_db, get_connection, get_student_profile, get_publications
from email_generator import generate_email
from matching import match_student_to_professors

init_db()

print('=' * 70)
print('REGENERATING BABAIAN EMAIL WITH GROUNDING FIXES')
print('=' * 70)
print()

# Get Babaian match
all_matches = match_student_to_professors(1, top_n=10)
babaian = [m for m in all_matches if 'Babaian' in m.name][0]

pubs = get_publications(babaian.investigator_id)
student = get_student_profile(1)

print(f'PI: {babaian.name}')
print(f'Department: {babaian.department}')
print(f'Publications: {len(pubs)}')
print()

# Show the paper being referenced
best_pub = pubs[0] if pubs else {}
print('=== PAPER BEING REFERENCED ===')
print(f'Title: {best_pub.get("title", "N/A")}')
print(f'Abstract: {best_pub.get("abstract", "N/A")}')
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
print('=== EMAIL BODY ===')
print(body)
print()

# Quality checks
print('=' * 70)
print('QUALITY CHECKS')
print('=' * 70)
print()

import re

# Check for third-person references
third_person_patterns = [
    r'(?:Dr\.|Professor|Prof\.)\s+\w+\'s\s+(?:work|research|paper|study)',
    r'(?:Dr\.|Professor|Prof\.)\s+\w+\s+(?:is|was|has)',
]
has_third_person = any(re.search(p, body) for p in third_person_patterns)
print(f'1. Third-person references: {"FOUND (bad)" if has_third_person else "None (good)"}')

# Check structure (3 sentences)
sentences = [s.strip() for s in re.split(r'[.!?]+', body) if s.strip()]
print(f'2. Sentence count: {len(sentences)} (target: 3)')

# Check for single question mark
question_marks = body.count('?')
print(f'3. Question marks: {question_marks} (target: 1)')

# Check for hallucinated terms not in abstract
abstract = best_pub.get('abstract', '').lower()
body_lower = body.lower()

# Extract key terms from abstract
abstract_terms = set(re.findall(r'\b[a-z]{4,}\b', abstract))
body_terms = set(re.findall(r'\b[a-z]{4,}\b', body_lower))

# Check for terms in body but not in abstract (potential hallucinations)
potentially_hallucinated = body_terms - abstract_terms
common_words = {'the', 'and', 'for', 'are', 'but', 'not', 'you', 'all', 'can', 'had', 'her', 'was', 'one', 'our', 'out', 'has', 'his', 'how', 'its', 'may', 'new', 'now', 'old', 'see', 'way', 'who', 'did', 'get', 'let', 'say', 'she', 'too', 'use', 'with', 'that', 'this', 'will', 'each', 'make', 'like', 'long', 'look', 'many', 'some', 'than', 'them', 'then', 'these', 'from', 'have', 'been', 'said', 'more', 'when', 'what', 'your', 'were', 'there', 'their', 'about', 'would', 'could', 'other', 'which', 'after', 'people', 'also', 'into', 'just', 'over', 'such', 'take', 'year', 'they', 'well', 'only', 'come', 'made', 'find', 'here', 'thing', 'being', 'between', 'where', 'through', 'before', 'should', 'under', 'does', 'going', 'work', 'first', 'even', 'want', 'back', 'used', 'using'}
potentially_hallucinated = potentially_hallucinated - common_words

print(f'4. Potentially hallucinated terms (in email but not abstract): {len(potentially_hallucinated)}')
if potentially_hallucinated:
    print(f'   Examples: {list(potentially_hallucinated)[:10]}')

# Check for direct address
uses_your = 'your' in body_lower
print(f'5. Uses "your" (direct address): {"Yes (good)" if uses_your else "No (check for third-person)"}')

# Check for generic question
generic_phrases = ['do you have space', 'are you accepting', 'open positions', 'join your lab']
has_generic = any(phrase in body_lower for phrase in generic_phrases)
print(f'6. Generic question: {"FOUND (bad)" if has_generic else "None (good)"}')

print()
print('=' * 70)
print('REGENERATION COMPLETE')
print('=' * 70)
