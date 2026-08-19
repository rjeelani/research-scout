import sys, os, json
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from database import init_db, get_connection, get_student_profile

init_db()
conn = get_connection()
c = conn.cursor()
c.execute("SELECT id FROM student_profiles ORDER BY id DESC LIMIT 1")
row = c.fetchone()
sp = get_student_profile(row["id"])
conn.close()

print("Student profile:")
print(f"  ID: {sp.get('id')}")
print(f"  Name: {sp.get('name')}")
print(f"  Year: {sp.get('year')}")
print(f"  Program: {sp.get('program')}")
print(f"  Institution: {sp.get('institution')}")
print(f"  Research interests: {sp.get('research_interests')}")
print(f"  Skills: {sp.get('skills')}")
print(f"  Tools: {sp.get('tools')}")
