import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from database import init_db, get_connection

init_db()
conn = get_connection()
c = conn.cursor()

# Find PIs with actual research keywords (not junk)
c.execute("""
    SELECT id, name, department, keywords, research_summary, email
    FROM investigators
    WHERE (keywords LIKE '%genomic%' OR keywords LIKE '%computation%' OR keywords LIKE '%machine learning%'
           OR keywords LIKE '%bioinformatic%' OR keywords LIKE '%cancer%' OR keywords LIKE '%neuro%'
           OR keywords LIKE '%molecular%' OR keywords LIKE '%proteom%' OR keywords LIKE '%epigenet%')
    AND keywords NOT LIKE '%Follow Us%' AND keywords NOT LIKE '%Breadcrumb%'
    AND keywords NOT LIKE '%Confirmed research%'
    LIMIT 30
""")
rows = c.fetchall()

print(f"PIs with actual research keywords: {len(rows)}")
for r in rows:
    print(f"  #{r['id']}: {r['name']} | {r['department'][:40]}")
    print(f"    Keywords: {r['keywords'][:150]}")
    print(f"    Summary: {(r['research_summary'] or '')[:100]}")
    print(f"    Email: {'yes' if r['email'] else 'no'}")
    print()

# Also check how many PIs have research_topics populated
c.execute("SELECT COUNT(*) as cnt FROM investigators WHERE research_topics IS NOT NULL AND research_topics != '[]' AND research_topics != ''")
row = c.fetchone()
print(f"PIs with research_topics populated: {row['cnt']}")

# How many have clean keywords (not junk)
c.execute("""
    SELECT COUNT(*) as cnt FROM investigators
    WHERE keywords IS NOT NULL
    AND LENGTH(keywords) > 30
    AND keywords NOT LIKE '%Follow Us%'
    AND keywords NOT LIKE '%Breadcrumb%'
    AND keywords NOT LIKE '%Confirmed research%'
""")
row = c.fetchone()
print(f"PIs with clean keywords: {row['cnt']}")

# How many have research_summary that's not junk
c.execute("""
    SELECT COUNT(*) as cnt FROM investigators
    WHERE research_summary IS NOT NULL
    AND LENGTH(research_summary) > 50
    AND research_summary NOT LIKE '%Breadcrumb%'
    AND research_summary NOT LIKE '%Follow Us%'
""")
row = c.fetchone()
print(f"PIs with clean research_summary: {row['cnt']}")
