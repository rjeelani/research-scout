import sys, os, json
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from database import init_db, get_connection, get_student_profile, get_publications
from matching import match_student_to_professors
from email_generator import generate_email, _select_best_paper

init_db()

print('=' * 70)
print('REGENERATING EMAILS FOR TOP 3 MATCHES')
print('=' * 70)
print()

# Get top 3 matches
all_matches = match_student_to_professors(1, top_n=10)
matches_with_email = [m for m in all_matches if m.email][:3]

student = get_student_profile(1)
student_interests = json.loads(student.get("research_interests", "[]") or "[]")

print(f'Student interests: {json.dumps(student_interests, indent=2)}')
print()

for i, match in enumerate(matches_with_email, 1):
    pubs = get_publications(match.investigator_id)
    
    # Show paper selection logic
    print(f'--- Match #{i}: {match.name} ---')
    print(f'  Publications available: {len(pubs)}')
    
    # Show top 3 papers by score
    best_paper = _select_best_paper(pubs, student_interests)
    
    print(f'  Selected paper: {best_paper.get("title", "N/A") if best_paper else "None"}')
    if best_paper:
        print(f'    Journal: {best_paper.get("journal", "N/A")}')
        print(f'    Year: {best_paper.get("year", "N/A")}')
        # Check author position
        authors = best_paper.get("authors", "")
        if isinstance(authors, str):
            try:
                import ast
                author_list = ast.literal_eval(authors)
            except:
                author_list = [a.strip() for a in authors.split(",")]
        else:
            author_list = authors
        print(f'    Authors: {author_list[:5]}...' if len(author_list) > 5 else f'    Authors: {author_list}')
    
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
    
    print(f'  Score: {match.score}')
    print(f'  Confidence: {confidence}')
    print(f'  Subject: {subject}')
    print(f'  Body:')
    print(f'  {body}')
    print()

print('=' * 70)
print('REGENERATION COMPLETE')
print('=' * 70)
