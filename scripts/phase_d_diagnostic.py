import sys, os, re
from collections import Counter
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from database import init_db, get_connection

init_db()
conn = get_connection()
c = conn.cursor()

print('=' * 70)
print('PHASE D: FINAL DIAGNOSTIC')
print('=' * 70)
print()

# Get counts
c.execute('SELECT COUNT(*) as cnt FROM investigators WHERE excluded = 0')
total = c.fetchone()['cnt']
c.execute('SELECT COUNT(*) as cnt FROM investigators WHERE excluded = 1')
excluded = c.fetchone()['cnt']
c.execute('SELECT COUNT(DISTINCT i.id) as cnt FROM investigators i JOIN publications p ON i.id = p.investigator_id WHERE i.excluded = 0')
has_pubs = c.fetchone()['cnt']
no_pubs = total - has_pubs

print(f'Total PIs: {total + excluded}')
print(f'Excluded (UHN): {excluded}')
print(f'Retained (non-excluded): {total}')
print(f'With publications: {has_pubs} ({has_pubs/total*100:.1f}%)')
print(f'Without publications: {no_pubs}')
print()

# Q1: Basic composition
print('=' * 70)
print('[1] BASIC COMPOSITION (non-excluded only)')
print('=' * 70)
print()

c.execute('SELECT institution_id, COUNT(*) as cnt FROM investigators WHERE excluded = 0 GROUP BY institution_id ORDER BY cnt DESC')
print('By institution_id:')
for row in c.fetchall():
    inst = row['institution_id'] or 'NULL'
    print(f'  {inst}: {row["cnt"]}')

c.execute('SELECT source, COUNT(*) as cnt FROM investigators WHERE excluded = 0 GROUP BY source ORDER BY cnt DESC')
print()
print('By source:')
for row in c.fetchall():
    src = row['source'] or 'NULL'
    print(f'  {src}: {row["cnt"]}')

c.execute('SELECT department, COUNT(*) as cnt FROM investigators WHERE excluded = 0 AND department IS NOT NULL AND length(department) > 1 GROUP BY department ORDER BY cnt DESC LIMIT 15')
print()
print('Top 15 departments:')
for row in c.fetchall():
    dept = row['department'][:60]
    print(f'  {dept}: {row["cnt"]}')

# Q2: Keyword distribution
print()
print('=' * 70)
print('[2] KEYWORD DISTRIBUTION (non-excluded only)')
print('=' * 70)
print()

c.execute('SELECT keywords FROM investigators WHERE excluded = 0 AND keywords IS NOT NULL AND length(keywords) > 5')
all_keywords = [row['keywords'] for row in c.fetchall()]

if all_keywords:
    combined = ' '.join(all_keywords).lower()
    words = re.findall(r'\b[a-z]{4,}\b', combined)
    
    stopwords = {'the','and','for','are','but','not','you','all','can','had','her','was','one','our','out','has','his','how','its','may','new','now','old','see','way','who','did','get','let','say','she','too','use','with','that','this','will','each','make','like','long','look','many','some','than','them','then','these','from','have','been','said','more','when','what','your','were','there','their','about','would','could','other','which','after','people','also','into','just','over','such','take','year','they','well','only','come','made','find','here','thing','being','between','where','through','before','should','under','does','going','work','first','even','want','back','used','using'}
    
    filtered = [w for w in words if w not in stopwords and len(w) >= 4]
    word_counts = Counter(filtered)
    
    print(f'PIs with keywords: {len(all_keywords)}')
    print()
    print('Top 30 terms:')
    for word, count in word_counts.most_common(30):
        print(f'  {word}: {count}')
else:
    print('No keywords found')

# Q3: Relevance filter
print()
print('=' * 70)
print('[3] RELEVANCE FILTER (non-excluded only)')
print('=' * 70)
print()

relevance_terms = ['computational', 'genomics', 'bioinformatics', 'machine learning', 'statistical', 'sequencing', 'deep learning', 'neural', 'algorithm', 'data science']

print('PIs matching relevance terms:')
for term in relevance_terms:
    c.execute('SELECT COUNT(*) as cnt FROM investigators WHERE excluded = 0 AND (keywords LIKE ? OR research_summary LIKE ?)', [f'%{term}%', f'%{term}%'])
    count = c.fetchone()['cnt']
    print(f'  {term}: {count}')

like_clauses = []
params = []
for term in relevance_terms:
    like_clauses.append('(keywords LIKE ? OR research_summary LIKE ?)')
    params.extend([f'%{term}%', f'%{term}%'])
where_clause = ' OR '.join(like_clauses)

c.execute(f'SELECT COUNT(DISTINCT id) as cnt FROM investigators WHERE excluded = 0 AND ({where_clause})', params)
relevant = c.fetchone()['cnt']
print(f'')
print(f'PIs matching ANY relevance term: {relevant} ({relevant/total*100:.1f}%)')
print(f'Total non-excluded PIs: {total}')

# Q4: Publications check
print()
print('=' * 70)
print('[4] PUBLICATIONS CHECK (non-excluded only)')
print('=' * 70)
print()

c.execute('SELECT COUNT(*) as cnt FROM publications p JOIN investigators i ON p.investigator_id = i.id WHERE i.excluded = 0')
total_pubs = c.fetchone()['cnt']

print(f'Total PIs: {total}')
print(f'PIs with 1+ publications: {has_pubs} ({has_pubs/total*100:.1f}%)')
print(f'PIs with 0 publications: {no_pubs} ({no_pubs/total*100:.1f}%)')
print(f'Total publications stored: {total_pubs}')

# Q5: Sample PI records
print()
print('=' * 70)
print('[5] SAMPLE PI RECORDS (5 random non-excluded)')
print('=' * 70)
print()

c.execute('''
    SELECT i.*, GROUP_CONCAT(DISTINCT p.title) as pub_titles
    FROM investigators i
    LEFT JOIN publications p ON i.id = p.investigator_id
    WHERE i.excluded = 0
    GROUP BY i.id
    ORDER BY RANDOM()
    LIMIT 5
''')
sample_pis = c.fetchall()

for i, pi in enumerate(sample_pis, 1):
    print(f'--- Record {i} ---')
    print(f'  ID: {pi["id"]}')
    print(f'  Name: {pi["name"]}')
    print(f'  Department: {pi["department"]}')
    print(f'  Email: {pi["email"] or "(none)"}')
    print(f'  Keywords: {(pi["keywords"] or "(none)")[:100]}')
    print(f'  Research Summary: {(pi["research_summary"] or "(none)")[:150]}...')
    print(f'  Publications: {len(pi["pub_titles"].split(",")) if pi["pub_titles"] else 0}')
    print()

print('=' * 70)
print('PHASE D COMPLETE')
print('=' * 70)
