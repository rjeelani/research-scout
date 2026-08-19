"""FIX 2: Re-run PubMed enrichment for 8 confirmed PIs with known papers."""
import sys
import os
import time
import requests
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from database import init_db, get_connection, get_publications, update_investigator

init_db()

# The 8 PIs from Q2 that have known papers on PubMed
PI_IDS = [6, 7, 10, 11, 12, 14, 16, 17]

PUBMED_SEARCH_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi"
PUBMED_FETCH_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi"

def filter_pubs_by_author(pubs, first_name, last_name):
    filtered = []
    last_lower = last_name.lower().strip()
    first_lower = first_name.lower().strip()
    for pub in pubs:
        authors = pub.get("authors", "") or ""
        authors_lower = authors.lower()
        if last_lower in authors_lower:
            if first_lower and first_lower[0] in authors_lower:
                filtered.append(pub)
    return filtered

def parse_pubmed_xml(xml_content):
    root = ET.fromstring(xml_content)
    pubs = []
    for article in root.findall(".//PubmedArticle"):
        title_el = article.find(".//ArticleTitle")
        title = title_el.text if title_el is not None else ""
        
        journal_el = article.find(".//Journal/Title")
        journal = journal_el.text if journal_el is not None else ""
        
        year_el = article.find(".//PubDate/Year")
        year = int(year_el.text) if year_el is not None else 0
        
        abstract_el = article.find(".//Abstract/AbstractText")
        abstract = abstract_el.text if abstract_el is not None else ""
        
        pmid_el = article.find(".//PMID")
        pmid = pmid_el.text if pmid_el is not None else ""
        
        authors_list = []
        for author in article.findall(".//Author"):
            last = author.find("LastName")
            first = author.find("ForeName")
            if last is not None:
                name = last.text
                if first is not None:
                    name += " " + first.text
                authors_list.append(name)
        
        pubs.append({
            "title": title,
            "journal": journal,
            "year": year,
            "abstract": abstract,
            "pmid": pmid,
            "authors": ", ".join(authors_list),
        })
    return pubs

conn = get_connection()
c = conn.cursor()

print("BEFORE publication counts:")
for inv_id in PI_IDS:
    c.execute("SELECT name FROM investigators WHERE id = ?", (inv_id,))
    row = c.fetchone()
    name = row["name"] if row else "Unknown"
    pubs = get_publications(inv_id)
    print(f"  #{inv_id} {name}: {len(pubs)} publications")

print("\nRe-running PubMed enrichment with fixed query format...")

for inv_id in PI_IDS:
    c.execute("SELECT name FROM investigators WHERE id = ?", (inv_id,))
    row = c.fetchone()
    if not row:
        continue
    name = row["name"]
    
    parts = name.split()
    if len(parts) < 2:
        continue
    last_name = parts[-1]
    first_name = parts[0]
    
    # FIXED query format
    query = f'{last_name} {first_name}[Author]'
    
    try:
        time.sleep(0.5)
        resp = requests.get(
            PUBMED_SEARCH_URL,
            params={"db": "pubmed", "term": query, "retmax": 10, "retmode": "xml"},
            timeout=10,
        )
        resp.raise_for_status()
        root = ET.fromstring(resp.content)
        pmids = [el.text for el in root.findall(".//Id") if el.text]
        
        if pmids:
            time.sleep(0.5)
            fetch_resp = requests.get(
                PUBMED_FETCH_URL,
                params={"db": "pubmed", "id": ",".join(pmids), "retmode": "xml"},
                timeout=10,
            )
            fetch_resp.raise_for_status()
            pubs = parse_pubmed_xml(fetch_resp.content)
            filtered = filter_pubs_by_author(pubs, first_name, last_name)
            
            if filtered:
                # Store publications
                from database import insert_publications
                insert_publications(inv_id, filtered)
                print(f"  #{inv_id} {name}: Found {len(filtered)} publications, stored.")
            else:
                print(f"  #{inv_id} {name}: {len(pmids)} results but none matched author filter.")
        else:
            print(f"  #{inv_id} {name}: 0 results.")
    except Exception as e:
        print(f"  #{inv_id} {name}: ERROR - {e}")

conn.close()

print("\nAFTER publication counts:")
conn = get_connection()
c = conn.cursor()
for inv_id in PI_IDS:
    c.execute("SELECT name FROM investigators WHERE id = ?", (inv_id,))
    row = c.fetchone()
    name = row["name"] if row else "Unknown"
    pubs = get_publications(inv_id)
    print(f"  #{inv_id} {name}: {len(pubs)} publications")
conn.close()
