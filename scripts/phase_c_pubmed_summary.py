import sys, os, re
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from database import init_db, get_connection

init_db()
conn = get_connection()
c = conn.cursor()

# Get PIs with publications but no research_summary
c.execute('''
    SELECT i.id, i.name, GROUP_CONCAT(p.abstract, ' ||| ') as all_abstracts
    FROM investigators i
    JOIN publications p ON i.id = p.investigator_id
    WHERE i.excluded = 0
    AND (i.research_summary IS NULL OR length(i.research_summary) <= 50)
    GROUP BY i.id
''')
pis = c.fetchall()

print(f'PIs with publications but no research_summary: {len(pis)}')

updated = 0
for pi in pis:
    abstracts = pi['all_abstracts'] or ''
    
    # Take the first non-empty abstract
    abstract_list = [a.strip() for a in abstracts.split('|||') if a.strip() and len(a.strip()) > 50]
    
    if abstract_list:
        summary = abstract_list[0]
        if len(summary) > 1000:
            summary = summary[:1000].rsplit(' ', 1)[0] + '...'
        c.execute('UPDATE investigators SET research_summary = ? WHERE id = ?', (summary, pi['id']))
        updated += 1

conn.commit()
print(f'Updated {updated} PIs with PubMed-derived research summaries')

c.execute("SELECT COUNT(*) as cnt FROM investigators WHERE excluded = 0 AND research_summary IS NOT NULL AND length(research_summary) > 50")
has_summary = c.fetchone()['cnt']
c.execute("SELECT COUNT(*) as cnt FROM investigators WHERE excluded = 0 AND (research_summary IS NULL OR length(research_summary) <= 50)")
no_summary = c.fetchone()['cnt']
print(f'PIs with research_summary now: {has_summary}')
print(f'PIs without research_summary: {no_summary}')
