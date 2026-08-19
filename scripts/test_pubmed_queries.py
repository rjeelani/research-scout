import sys
import os
import requests
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from database import init_db, get_connection

init_db()
conn = get_connection()
c = conn.cursor()

# Get PIs with 0 publications and email
c.execute("""
    SELECT id, name FROM investigators
    WHERE id NOT IN (SELECT investigator_id FROM publications)
    AND email IS NOT NULL AND email != ''
    LIMIT 15
""")
rows = c.fetchall()
conn.close()

print("PIs with 0 publications — testing PubMed query format:")
print()

for r in rows:
    inv_id = r["id"]
    name = r["name"]
    parts = name.split()
    if len(parts) < 2:
        continue
    last_name = parts[-1]
    first_name = parts[0]

    # Test the enrichment query format (broken)
    q1 = f'{last_name}[Author] {first_name}[Author]'
    resp1 = requests.get(
        "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi",
        params={"db": "pubmed", "term": q1, "retmax": 5, "retmode": "xml"},
        timeout=10,
    )
    ids1 = [el.text for el in ET.fromstring(resp1.content).findall(".//Id") if el.text]

    # Test the working format
    q2 = f'{last_name} {first_name}[Author]'
    resp2 = requests.get(
        "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi",
        params={"db": "pubmed", "term": q2, "retmax": 5, "retmode": "xml"},
        timeout=10,
    )
    ids2 = [el.text for el in ET.fromstring(resp2.content).findall(".//Id") if el.text]

    status = "MISSED" if len(ids1) == 0 and len(ids2) > 0 else "ok"
    print(f"  #{inv_id} {name}:")
    print(f"    Enrichment query ({q1}): {len(ids1)} results")
    print(f"    Working query ({q2}): {len(ids2)} results")
    print(f"    Status: {status}")
    print()
