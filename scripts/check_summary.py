import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from database import init_db, get_investigator

init_db()
inv = get_investigator(645)
summary = inv.get("research_summary", "")
print(f"Research summary ({len(summary)} chars):")
print(summary)
