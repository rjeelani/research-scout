import requests
import xml.etree.ElementTree as ET

resp = requests.get(
    "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi",
    params={"db": "pubmed", "id": "40413178", "retmode": "xml"},
    timeout=10,
)
root = ET.fromstring(resp.content)

title_el = root.find(".//ArticleTitle")
title = title_el.text if title_el is not None else "N/A"

journal_el = root.find(".//Journal/Title")
journal = journal_el.text if journal_el is not None else "N/A"

year_el = root.find(".//PubDate/Year")
year = year_el.text if year_el is not None else "N/A"

authors = root.findall(".//Author")
for a in authors:
    last = a.find("LastName")
    first = a.find("ForeName")
    last_text = last.text if last is not None else "N/A"
    first_text = first.text if first is not None else "N/A"
    print(f"  {last_text}, {first_text}")

print(f"\nTitle: {title}")
print(f"Journal: {journal} ({year})")
