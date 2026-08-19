import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from database import init_db, get_publications, get_investigator
from email_generator import generate_email

init_db()

# Get a PI with publications
inv = get_investigator(2243)  # Sandy Smith - has 10 pubs
pubs = get_publications(2243)

print(f"PI: {inv.get('name')}")
print(f"Keywords: {inv.get('keywords', '')[:200]}")
print(f"Publications: {len(pubs)}")
if pubs:
    print(f"  First pub: {pubs[0].get('title', '')[:100]}")
    print(f"  Abstract: {(pubs[0].get('abstract') or '')[:200]}")

# Test email generation
subject, body, confidence = generate_email(
    pi_name=inv.get('name'),
    pi_title='Professor',
    keywords='',
    research_summary=inv.get('research_summary', '') or '',
    publications=pubs,
    department=inv.get('department', ''),
    student_profile=None,
    use_ollama=True,
    has_attachments=True,
    field_type='general',
    match_score=40,
    strongest_overlap='',
    lab_members='',
    lab_projects='',
    grant_funding='',
    accepting_students='',
)

print(f"\nSubject: {subject}")
print(f"Confidence: {confidence}")
print(f"Body:\n{body[:500]}...")
