import sqlite3
conn = sqlite3.connect('data/research.db')
row = conn.execute("SELECT title, abstract FROM publications WHERE investigator_id = 595 AND title LIKE '%Batch Effect%'").fetchone()
print("TITLE:", row[0] if row else "NOT FOUND")
print("ABSTRACT:", row[1][:800] if row and row[1] else "NO ABSTRACT")
conn.close()
