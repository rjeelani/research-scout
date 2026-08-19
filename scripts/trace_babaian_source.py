import sys, os, json
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from database import init_db, get_connection

init_db()
conn = get_connection()
c = conn.cursor()

# Get Babaian PI record
c.execute("SELECT * FROM investigators WHERE name LIKE '%Babaian%'")
row = c.fetchone()
cols = [d[0] for d in c.description]
pi = dict(zip(cols, row))

print('=== INVESTIGATOR RECORD ===')
for key in ['id', 'name', 'department', 'keywords', 'research_summary', 'lab_members', 'lab_projects', 'specific_positions', 'research_topics', 'grant_funding']:
    val = pi.get(key, 'NULL')
    if val and len(str(val)) > 300:
        val = str(val)[:300] + '...'
    print(f'{key}: {val}')

print()

# Get publications
c.execute('''
    SELECT p.title, p.abstract, p.journal, p.year, p.authors
    FROM publications p
    WHERE p.investigator_id = ?
    ORDER BY p.year DESC
''', (pi['id'],))
pubs = c.fetchall()

print(f'=== PUBLICATIONS ({len(pubs)} total) ===')
for i, pub in enumerate(pubs[:5], 1):
    print(f'#{i}: {pub["title"]}')
    abstract = pub['abstract'] or 'N/A'
    # Show full abstract for the paper with "human neuronal datasets"
    if 'neuronal' in abstract.lower() or 'neuronal' in (pub['title'] or '').lower():
        print(f'    FULL ABSTRACT: {abstract}')
    else:
        print(f'    Abstract (last 150 chars): ...{abstract[-150:]}')
    print()

# Check specifically for "human neuronal datasets" in all fields
print('=== SEARCHING FOR "human neuronal datasets" ===')
search_term = 'human neuronal datasets'

# Check PI fields
for key in ['keywords', 'research_summary', 'lab_members', 'lab_projects', 'research_topics']:
    val = pi.get(key, '') or ''
    if search_term.lower() in val.lower():
        print(f'FOUND in investigators.{key}')

# Check publications
for pub in pubs:
    title = pub['title'] or ''
    abstract = pub['abstract'] or ''
    if search_term.lower() in title.lower() or search_term.lower() in abstract.lower():
        print(f'FOUND in publications: {title[:60]}...')
        # Show context
        idx = abstract.lower().find(search_term.lower())
        if idx >= 0:
            start = max(0, idx - 50)
            end = min(len(abstract), idx + len(search_term) + 50)
            print(f'  Context: ...{abstract[start:end]}...')
