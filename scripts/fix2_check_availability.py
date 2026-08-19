import sys, os, re
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from database import init_db, get_connection, get_publications
from matching import match_student_to_professors
import requests

init_db()
conn = get_connection()
c = conn.cursor()

AVAILABILITY_PHRASES = [
    'accepting students',
    'looking for students',
    'prospective students',
    'join the lab',
    'openings',
    'positions available',
    'accepting undergrad',
    'looking for undergrad',
    'summer positions',
    'research positions',
]

print('Checking top 20 PIs for availability phrases...')
print()

# Get top 20 matches
all_matches = match_student_to_professors(1, top_n=20)

updated = 0
for i, match in enumerate(all_matches, 1):
    if not match.profile_url:
        print(f'#{i} {match.name}: No profile URL')
        continue
    
    try:
        headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'}
        resp = requests.get(match.profile_url, headers=headers, timeout=10)
        resp.raise_for_status()
        
        text = resp.text.lower()
        
        found_phrases = [phrase for phrase in AVAILABILITY_PHRASES if phrase in text]
        
        if found_phrases:
            print(f'#{i} {match.name}: FOUND - {found_phrases}')
            # Update lab_status to "accepting"
            c.execute('UPDATE investigators SET lab_status = ? WHERE id = ?', ('accepting', match.investigator_id))
            updated += 1
        else:
            print(f'#{i} {match.name}: No availability phrases found')
    
    except Exception as e:
        print(f'#{i} {match.name}: Error - {e}')

conn.commit()
print()
print(f'Updated {updated} PIs with availability_status = "accepting"')
