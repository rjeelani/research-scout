import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from database import init_db, get_connection

init_db()
conn = get_connection()
c = conn.cursor()

c.execute('SELECT id, recipient_name, recipient_email, subject, draft_text FROM email_drafts ORDER BY id')
rows = c.fetchall()

print(f'Total drafts: {len(rows)}')
print()

for r in rows:
    print(f'=== #{r["id"]} | {r["recipient_name"]} | {r["recipient_email"]} ===')
    print(f'Subject: {r["subject"]}')
    print()
    print(r["draft_text"])
    print()
    print('-' * 60)
    print()
