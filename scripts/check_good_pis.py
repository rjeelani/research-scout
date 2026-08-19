import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from database import init_db, get_connection

init_db()
conn = get_connection()
c = conn.cursor()

# Find PIs with publications and clean keywords
c.execute("""
    SELECT i.id, i.name, i.department, i.keywords, i.research_topics, i.email,
           COUNT(p.id) as pub_count
    FROM investigators i
    JOIN publications p ON p.investigator_id = i.id
    WHERE LENGTH(i.keywords) > 50 AND i.keywords NOT LIKE '%Follow Us%' AND i.keywords NOT LIKE '%Breadcrumb%'
    GROUP BY i.id
    HAVING pub_count >= 3
    ORDER BY pub_count DESC
    LIMIT 20
""")
rows = c.fetchall()
conn.close()

print(f"PIs with clean keywords and publications: {len(rows)}")
for r in rows:
    print(f"  #{r['id']}: {r['name']} | {r['department'][:40]} | pubs={r['pub_count']} | email={'yes' if r['email'] else 'no'}")
    print(f"    Keywords: {r['keywords'][:120]}")
    print()
