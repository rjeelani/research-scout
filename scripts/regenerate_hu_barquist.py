import sys, os, json
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from database import init_db, get_connection, get_student_profile, get_publications
from email_generator import generate_email, _select_best_paper
from matching import match_student_to_professors

init_db()

print('=' * 70)
print('REGENERATING HU AND BARQUIST EMAILS')
print('=' * 70)
print()

# Get top matches
all_matches = match_student_to_professors(1, top_n=10)
hu = [m for m in all_matches if 'Hu' in m.name and 'Pingzhao' in m.name][0]
barquist = [m for m in all_matches if 'Barquist' in m.name][0]

student = get_student_profile(1)
student_interests = json.loads(student.get('research_interests', '[]') or '[]')

for match in [hu, barquist]:
    pubs = get_publications(match.investigator_id)
    best_paper = _select_best_paper(pubs, student_interests)
    
    print(f'=== {match.name} ===')
    print(f'Department: {match.department}')
    print(f'Publications: {len(pubs)}')
    print(f'Score: {match.score}')
    print()
    
    print('--- PAPER ABSTRACT PASSED TO OLLAMA ---')
    print(f'Title: {best_paper.get("title", "N/A")}')
    print(f'Journal: {best_paper.get("journal", "N/A")}')
    print(f'Year: {best_paper.get("year", "N/A")}')
    abstract = best_paper.get('abstract', 'N/A')
    print(f'Abstract: {abstract}')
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
    
    print('--- GENERATED EMAIL ---')
    print(f'Subject: {subject}')
    print(f'Confidence: {confidence}')
    print(f'Body: {body}')
    print()
    
    # Verify hook grounding
    print('--- HOOK VERIFICATION ---')
    body_lower = body.lower()
    abstract_lower = abstract.lower()
    
    # Extract the hook sentence (first sentence)
    first_sentence = body.split('.')[0] + '.'
    print(f'Hook: {first_sentence}')
    
    # Check key terms from hook against abstract
    hook_words = set(first_sentence.lower().split())
    abstract_words = set(abstract_lower.split())
    potentially_hallucinated = hook_words - abstract_words
    
    # Filter out common words
    common = {'the', 'and', 'for', 'are', 'but', 'not', 'you', 'all', 'can', 'had', 'her', 'was', 'one', 'our', 'out', 'has', 'his', 'how', 'its', 'may', 'new', 'now', 'old', 'see', 'way', 'who', 'did', 'get', 'let', 'say', 'she', 'too', 'use', 'with', 'that', 'this', 'will', 'each', 'make', 'like', 'long', 'look', 'many', 'some', 'than', 'them', 'then', 'these', 'from', 'have', 'been', 'said', 'more', 'when', 'what', 'your', 'were', 'there', 'their', 'about', 'would', 'could', 'other', 'which', 'after', 'people', 'also', 'into', 'just', 'over', 'such', 'take', 'year', 'they', 'well', 'only', 'come', 'made', 'find', 'here', 'thing', 'being', 'between', 'where', 'through', 'before', 'should', 'under', 'does', 'going', 'work', 'first', 'even', 'want', 'back', 'used', 'using', 'caught', 'attention', 'recent', 'paper', 'because', 'it', 'an', 'my', 'i'}
    potentially_hallucinated = potentially_hallucinated - common
    
    if potentially_hallucinated:
        print(f'Potentially hallucinated terms: {potentially_hallucinated}')
    else:
        print('No hallucinated terms detected')
    print()
    print('=' * 70)
    print()
