import requests
import xml.etree.ElementTree as ET

resp = requests.get(
    "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi",
    params={"db": "pubmed", "id": "42118985", "retmode": "xml"},
    timeout=10,
)
root = ET.fromstring(resp.content)
authors = root.findall(".//Author")
for a in authors:
    last = a.find("LastName")
    first = a.find("ForeName")
    last_text = last.text if last is not None else "N/A"
    first_text = first.text if first is not None else "N/A"
    print(f"  {last_text}, {first_text}")
