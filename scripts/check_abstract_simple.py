import sys, os, json
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from database import init_db, get_connection

init_db()
conn = get_connection()
c = conn.cursor()

# Get Babaian's publications
c.execute('''
    SELECT p.title, p.abstract, p.journal, p.year
    FROM publications p
    JOIN investigators i ON p.investigator_id = i.id
    WHERE i.name LIKE '%Babaian%'
    LIMIT 5
''')
pubs = c.fetchall()

print('=== BABAIAN PUBLICATIONS ===')
for i, pub in enumerate(pubs, 1):
    print(f'#{i}: {pub["title"]}')
    print(f'    Journal: {pub["journal"]}')
    print(f'    Year: {pub["year"]}')
    abstract = pub['abstract'] or 'N/A'
    print(f'    Abstract: {abstract[:600]}')
    print()
