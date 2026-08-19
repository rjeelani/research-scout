import sys, os, json
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from database import init_db, get_connection, get_publications
from email_generator import _select_best_paper

init_db()
conn = get_connection()
c = conn.cursor()

# Get student interests
c.execute('SELECT research_interests FROM student_profiles WHERE id = 1')
row = c.fetchone()
student_interests = json.loads(row['research_interests'] or '[]')

# Get Babaian publications
c.execute('''
    SELECT i.id FROM investigators i WHERE i.name LIKE '%Babaian%'
''')
babaian_id = c.fetchone()['id']

pubs = get_publications(babaian_id)
print(f'Total publications: {len(pubs)}')
print()

# Show paper selection
best = _select_best_paper(pubs, student_interests)
print('=== SELECTED BEST PAPER ===')
print(f'Title: {best.get("title", "N/A")}')
print(f'Year: {best.get("year", "N/A")}')
print(f'Journal: {best.get("journal", "N/A")}')
abstract = best.get('abstract', 'N/A')
print(f'Abstract: {abstract[:500]}')
print()

# Check if "human neuronal datasets" appears in ANY paper
print('=== CHECKING ALL PAPERS FOR "human neuronal datasets" ===')
for i, pub in enumerate(pubs[:5], 1):
    title = pub.get('title', '')
    abstract = pub.get('abstract', '')
    if 'human neuronal datasets' in (title + abstract).lower():
        print(f'  FOUND in paper #{i}: {title}')
    else:
        print(f'  NOT in paper #{i}: {title[:60]}...')
