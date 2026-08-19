import sys, os, json
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from database import init_db, get_connection, get_publications
from matching import match_student_to_professors
from email_generator import _select_best_paper

init_db()
all_matches = match_student_to_professors(1, top_n=10)
babaian = [m for m in all_matches if 'Babaian' in m.name][0]
pubs = get_publications(babaian.investigator_id)

student = get_connection().cursor().execute('SELECT * FROM student_profiles WHERE id = 1').fetchone()
student_interests = json.loads(student['research_interests'] or '[]')

best_paper = _select_best_paper(pubs, student_interests)

print('=== BEST PAPER SELECTED FOR BABAIAN ===')
print(f'Title: {best_paper.get("title", "N/A")}')
print(f'Journal: {best_paper.get("journal", "N/A")}')
print(f'Year: {best_paper.get("year", "N/A")}')
print()
print('=== FULL ABSTRACT ===')
abstract = best_paper.get('abstract', 'N/A')
print(abstract)
print()
print('=== CHECKING FOR "human neuronal datasets" ===')
if 'human neuronal datasets' in abstract.lower():
    print('FOUND in abstract - NOT a hallucination')
else:
    print('NOT FOUND in abstract - CONFIRMED HALLUCINATION')
print()
print('=== CHECKING FOR RELATED TERMS ===')
for term in ['neuronal', 'neuron', 'brain', 'human', 'dataset', 'datasets']:
    if term in abstract.lower():
        print(f'  Found: "{term}"')
    else:
        print(f'  NOT found: "{term}"')
