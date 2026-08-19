import sys, os, json
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from database import init_db, get_connection, get_investigator, get_publications

init_db()
conn = get_connection()
c = conn.cursor()

# Check some top PIs to see what data they have
pi_ids = [615, 1, 2, 100, 50, 200]
for pid in pi_ids:
    inv = get_investigator(pid)
    if not inv:
        continue
    pubs = get_publications(pid)
    topics = []
    if inv.get("research_topics"):
        try:
            topics = json.loads(inv["research_topics"]) if isinstance(inv["research_topics"], str) else inv["research_topics"]
        except:
            pass
    print(f"PI #{pid}: {inv.get('name')}")
    print(f"  Dept: {inv.get('department')}")
    print(f"  Keywords: {inv.get('keywords', '')[:100]}")
    print(f"  Topics: {topics[:3]}")
    print(f"  Summary: {(inv.get('research_summary') or '')[:100]}")
    print(f"  Publications: {len(pubs)}")
    print(f"  Lab status: {inv.get('lab_status')}")
    print()
