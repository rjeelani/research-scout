import sys, os, re
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from database import init_db, get_connection

init_db()
conn = get_connection()
c = conn.cursor()

# Title suffix patterns to strip from names (ordered by specificity)
SUFFIX_PATTERNS = [
    r'Academic\s*Director\b.*$',
    r'Associate\s*Professor\b.*$',
    r'Assistant\s*Professor\b.*$',
    r'Visiting\s*Professor\b.*$',
    r'Professor\b.*$',
    r'Emeritus\b.*$',
    r'\bDirector\b.*$',
    r'\bChair\b.*$',
    r'\bDean\b.*$',
    r'\bLecturer\b.*$',
    r'\bInstructor\b.*$',
    r'\bScientist\b.*$',
    r'Research\s*Associate\b.*$',
    r'Research\s*Assistant\b.*$',
    r'Postdoctoral\b.*$',
    r'\bPhD\b.*$',
    r'\bMD\b.*$',
]

PREFIX_PATTERNS = [
    r'^Email\s+',
    r'^Dr\.\s+',
    r'^Professor\s+',
]

NOT_PI_PATTERNS = [
    r'elected to',
    r'conference',
    r'update',
    r'lecture',
    r'seminar',
    r'workshop',
    r'award',
    r'prize',
    r'obituary',
    r'passed away',
    r'promoted',
    r'appointed',
]

def clean_name(name):
    if not name or len(name.strip()) < 2:
        return name, [], False, False

    changes = []
    name_lower = name.lower()
    for pattern in NOT_PI_PATTERNS:
        if re.search(pattern, name_lower):
            return name, [f'SKIP: not-a-PI'], True, False

    if re.match(r'^[,.\s]+$', name.strip()):
        return name, ['SKIP: placeholder'], True, False

    for pattern in PREFIX_PATTERNS:
        match = re.match(pattern, name, re.IGNORECASE)
        if match:
            name = name[match.end():]
            changes.append(f'Stripped prefix: "{match.group()}"')

    for pass_num in range(5):
        stripped_this_pass = False
        for pattern in SUFFIX_PATTERNS:
            match = re.search(pattern, name, re.IGNORECASE)
            if match:
                original_suffix = name[match.start():]
                name = name[:match.start()]
                changes.append(f'Stripped suffix: "{original_suffix}"')
                stripped_this_pass = True
                break
        if not stripped_this_pass:
            break

    if '  ' in name:
        name = re.sub(r'\s+', ' ', name).strip()
        changes.append('Fixed double spaces')

    name = name.strip().rstrip(',').strip()

    return name, changes, False, bool(changes)

print('=== PHASE A1: APPLYING NAME CHANGES ===')
print()

c.execute('SELECT id, name FROM investigators')
all_pis = c.fetchall()

cleaned_count = 0
skipped_count = 0
updated_ids = []

for pi in all_pis:
    cleaned, changes, should_skip, was_cleaned = clean_name(pi['name'])
    if should_skip:
        skipped_count += 1
        continue
    if was_cleaned:
        c.execute('UPDATE investigators SET name = ? WHERE id = ?', (cleaned, pi['id']))
        updated_ids.append(pi['id'])
        cleaned_count += 1

conn.commit()

print(f'Names cleaned: {cleaned_count}')
print(f'Names skipped (not real PIs): {skipped_count}')
print(f'Updated IDs: {updated_ids[:20]}...' if len(updated_ids) > 20 else f'Updated IDs: {updated_ids}')
print()

# Verify a few changes
print('=== VERIFICATION ===')
verify_ids = [93, 125, 135, 140, 274]
for vid in verify_ids:
    c.execute('SELECT id, name FROM investigators WHERE id = ?', (vid,))
    row = c.fetchone()
    if row:
        print(f'#{row["id"]}: "{row["name"]}"')

print()
print('=== PHASE A2: ADDING EXCLUDED COLUMN ===')
print()

# Check if column already exists
c.execute("PRAGMA table_info(investigators)")
columns = [row[1] for row in c.fetchall()]
if 'excluded' not in columns:
    c.execute('ALTER TABLE investigators ADD COLUMN excluded INTEGER DEFAULT 0')
    print('Added "excluded" column')
else:
    print('"excluded" column already exists')

# Count UHN PIs to exclude
c.execute("""
    SELECT COUNT(*) as cnt FROM investigators 
    WHERE department = 'UHN' 
       OR department LIKE '%Toronto General%'
       OR department LIKE '%Toronto Western%'
       OR department LIKE '%Princess Margaret%'
       OR department LIKE '%Mount Sinai%'
""")
uhn_count = c.fetchone()['cnt']
print(f'PIs matching UHN/hospital exclusion criteria: {uhn_count}')

# Set excluded flag
c.execute("""
    UPDATE investigators 
    SET excluded = 1 
    WHERE department = 'UHN' 
       OR department LIKE '%Toronto General%'
       OR department LIKE '%Toronto Western%'
       OR department LIKE '%Princess Margaret%'
       OR department LIKE '%Mount Sinai%'
""")
conn.commit()

print(f'Set excluded=1 for {c.rowcount} PIs')
print()

# Final counts
c.execute('SELECT COUNT(*) as cnt FROM investigators WHERE excluded = 1')
excluded = c.fetchone()['cnt']
c.execute('SELECT COUNT(*) as cnt FROM investigators WHERE excluded = 0')
retained = c.fetchone()['cnt']

print(f'=== A2 SUMMARY ===')
print(f'Excluded PIs: {excluded}')
print(f'Retained PIs: {retained}')
print()

print('=== PHASE A3: CLEANING ARTIFACT KEYWORDS ===')
print()

# Count before
c.execute("""
    SELECT COUNT(*) as cnt FROM investigators 
    WHERE excluded = 0 AND (
        keywords IS NOT NULL 
        OR research_summary IS NOT NULL
    )
""")
before_count = c.fetchone()['cnt']
print(f'Non-excluded PIs with non-NULL keywords/research_summary: {before_count}')

# NULL out artifacts
c.execute("""
    UPDATE investigators 
    SET keywords = NULL, research_summary = NULL 
    WHERE excluded = 0 AND (
        keywords LIKE '%divisionposition%'
        OR keywords LIKE '%professorsgs%'
        OR keywords LIKE '%sgs.%'
        OR keywords LIKE '%Email %'
        OR keywords LIKE '%http%'
        OR keywords LIKE '%Follow Us%'
        OR keywords LIKE '%Faculty Member%'
        OR keywords LIKE '%Breadcrumb%'
        OR keywords LIKE '%Office Phone%'
        OR research_summary LIKE '%divisionposition%'
        OR research_summary LIKE '%professorsgs%'
        OR research_summary LIKE '%Email Address%'
        OR research_summary LIKE '%Faculty Member%'
        OR LENGTH(keywords) < 100
        OR LENGTH(research_summary) < 100
    )
""")
nulled_count = c.rowcount
conn.commit()

print(f'Records nulled: {nulled_count}')
print()

# After counts
c.execute("""
    SELECT COUNT(*) as cnt FROM investigators 
    WHERE excluded = 0 AND (
        keywords IS NOT NULL 
        OR research_summary IS NOT NULL
    )
""")
after_count = c.fetchone()['cnt']
print(f'Non-excluded PIs with non-NULL keywords/research_summary after cleanup: {after_count}')

c.execute("""
    SELECT COUNT(*) as cnt FROM investigators 
    WHERE excluded = 0 AND keywords IS NULL AND research_summary IS NULL
""")
null_count = c.fetchone()['cnt']
print(f'Non-excluded PIs with NULL keywords AND research_summary: {null_count}')

print()
print('=== PHASE A COMPLETE ===')
