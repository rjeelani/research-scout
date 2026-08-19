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

# Prefix patterns
PREFIX_PATTERNS = [
    r'^Email\s+',
    r'^Dr\.\s+',
    r'^Professor\s+',
]

# Patterns indicating NOT a real PI (news, events, etc.)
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
    """Clean a PI name, returning (cleaned_name, changes_made, should_skip)"""
    if not name or len(name.strip()) < 2:
        return name, [], False

    original = name
    changes = []

    # Check if this is NOT a real PI
    name_lower = name.lower()
    for pattern in NOT_PI_PATTERNS:
        if re.search(pattern, name_lower):
            return name, [f'SKIP: matches not-a-PI pattern "{pattern}"'], True

    # Skip if just ",," or similar
    if re.match(r'^[,.\s]+$', name.strip()):
        return name, ['SKIP: empty/placeholder'], True

    # Strip prefix patterns
    for pattern in PREFIX_PATTERNS:
        match = re.match(pattern, name, re.IGNORECASE)
        if match:
            name = name[match.end():]
            changes.append(f'Stripped prefix: "{match.group()}"')

    # Strip suffix patterns (multiple passes to handle concatenated titles)
    max_passes = 5
    for pass_num in range(max_passes):
        stripped_this_pass = False
        for pattern in SUFFIX_PATTERNS:
            match = re.search(pattern, name, re.IGNORECASE)
            if match:
                original_suffix = name[match.start():]
                name = name[:match.start()]
                changes.append(f'Stripped suffix: "{original_suffix}"')
                stripped_this_pass = True
                break  # Restart from first pattern
        if not stripped_this_pass:
            break  # No more patterns matched

    # Fix double spaces
    if '  ' in name:
        name = re.sub(r'\s+', ' ', name).strip()
        changes.append('Fixed double spaces')

    # Fix trailing/leading commas
    name = name.strip().rstrip(',').strip()

    if not changes:
        return name, [], False

    return name, changes, False

# Get all PIs
c.execute('SELECT id, name, department, institution_id, profile_url FROM investigators')
all_pis = c.fetchall()

# Find affected names
affected = []
for pi in all_pis:
    cleaned, changes, should_skip = clean_name(pi['name'])
    if changes:
        affected.append({
            'id': pi['id'],
            'original': pi['name'],
            'cleaned': cleaned,
            'changes': changes,
            'skip': should_skip,
            'department': pi['department'],
            'institution_id': pi['institution_id'],
            'profile_url': pi['profile_url']
        })

print(f'=== PHASE A1: NAME CLEANING ANALYSIS (FINAL) ===')
print(f'Total PIs: {len(all_pis)}')
print(f'Names needing changes: {len(affected)}')
print()

# Show specific edge cases
print('=== EDGE CASES ===')
print()

# Record #343 (",,")
edge_343 = [p for p in affected if p['id'] == 343]
if edge_343:
    p = edge_343[0]
    print(f'#{p["id"]} (PLACEHOLDER):')
    print(f'  Original: "{p["original"]}"')
    print(f'  Cleaned:  "{p["cleaned"]}"')
    print(f'  Changes:  {p["changes"]}')
    print(f'  Skip:     {p["skip"]}')
else:
    print('#343: Not in affected list')

print()

# Record #2169 (news headline)
edge_2169 = [p for p in affected if p['id'] == 2169]
if edge_2169:
    p = edge_2169[0]
    print(f'#{p["id"]} (NEWS HEADLINE):')
    print(f'  Original: "{p["original"]}"')
    print(f'  Cleaned:  "{p["cleaned"]}"')
    print(f'  Changes:  {p["changes"]}')
    print(f'  Skip:     {p["skip"]}')
else:
    print('#2169: Not in affected list')

print()

# Record #93 (Arvind Gupta with long title)
edge_93 = [p for p in affected if p['id'] == 93]
if edge_93:
    p = edge_93[0]
    print(f'#{p["id"]} (EMBEDDED TITLE):')
    print(f'  Original: "{p["original"]}"')
    print(f'  Cleaned:  "{p["cleaned"]}"')
    print(f'  Changes:  {p["changes"]}')

print()

# Record #274 ("Email" prefix)
edge_274 = [p for p in affected if p['id'] == 274]
if edge_274:
    p = edge_274[0]
    print(f'#{p["id"]} (EMAIL PREFIX):')
    print(f'  Original: "{p["original"]}"')
    print(f'  Cleaned:  "{p["cleaned"]}"')
    print(f'  Changes:  {p["changes"]}')

print()
print('=== BEFORE/AFTER SAMPLE (20 records) ===')
print()

# Show a diverse sample
for p in affected[:20]:
    skip_marker = ' [SKIP]' if p['skip'] else ''
    print(f'#{p["id"]}{skip_marker}:')
    print(f'  Before: "{p["original"]}"')
    print(f'  After:  "{p["cleaned"]}"')
    print(f'  Changes: {", ".join(p["changes"])}')
    print()

# Summary of what will happen
will_change = [p for p in affected if not p['skip']]
will_skip = [p for p in affected if p['skip']]
print(f'=== SUMMARY ===')
print(f'Will be cleaned: {len(will_change)} names')
print(f'Will be skipped (not real PIs): {len(will_skip)} names')
if will_skip:
    print(f'Skipped IDs: {[p["id"] for p in will_skip]}')
