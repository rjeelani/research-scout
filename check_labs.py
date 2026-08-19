import sqlite3
conn = sqlite3.connect('data/research.db')
conn.row_factory = sqlite3.Row
c = conn.cursor()

professors = [
    'Lars Barquist', 'Artem Babaian', 'Wainberg, Michael', 'Michael Brudno',
    'Sandy Smith', 'Matthew Hoffman', 'Alan M. Moses', 'Kara Layton',
    'Barbara Sherwood Lollar', 'Nicholas Mandrak', 'Ramin Farnood', 'Hu, Pingzhao'
]

for name in professors:
    c.execute('SELECT id, name, lab_status, lab_url, department, email FROM investigators WHERE name LIKE ?', (f'%{name}%',))
    row = c.fetchone()
    if row:
        lab_status = row['lab_status'] or 'unknown'
        has_url = 'Yes' if row['lab_url'] else 'No'
        print(f'{row["name"]}: lab_status={lab_status}, has_lab_url={has_url}, dept={row["department"]}')
    else:
        print(f'{name}: NOT FOUND')

conn.close()
