import sys, os, json
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from database import init_db, get_connection
init_db()
conn = get_connection()
c = conn.cursor()

c.execute('SELECT * FROM student_profiles')
profiles = c.fetchall()
cols = [d[0] for d in c.description]
print(f'Student profiles: {len(profiles)}')
for p in profiles:
    row = dict(zip(cols, p))
    print(f'  ID: {row["id"]}')
    print(f'  Name: {row["name"]}')
    interests = json.loads(row.get('research_interests', '[]') or '[]')
    skills = json.loads(row.get('skills', '[]') or '[]')
    tools = json.loads(row.get('tools', '[]') or '[]')
    print(f'  Research interests: {json.dumps(interests, indent=4)}')
    print(f'  Skills: {json.dumps(skills, indent=4)}')
    print(f'  Tools: {json.dumps(tools, indent=4)}')
    print()

# Also check the config for the default student profile used in matching
from config import CONFIG
print(f'Default student_profile_id: {CONFIG.get("student_profile_id", "not set")}')
