import sys, os, re, time, xml.etree.ElementTree as ET
from datetime import date
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from database import init_db, get_connection
import requests

init_db()
conn = get_connection()
c = conn.cursor()

PUBMED_SEARCH_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi"
PUBMED_FETCH_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi"

def build_name_variants(name):
    """Build name variants for PubMed author matching."""
    variants = set()
    
    # Handle "Last, First" format
    if ',' in name:
        parts = [p.strip() for p in name.split(',', 1)]
        last_name = parts[0]
        first_name = parts[1] if len(parts) > 1 else ''
    else:
        parts = name.split()
        if len(parts) < 2:
            return [name.lower()]
        last_name = parts[-1]
        first_name = ' '.join(parts[:-1])
    
    # Full names
    variants.add(f"{last_name.lower()} {first_name.lower()}")
    variants.add(f"{first_name.lower()} {last_name.lower()}")
    
    # Initials
    if first_name:
        first_initial = first_name[0].lower()
        variants.add(f"{last_name.lower()} {first_initial}")
        variants.add(f"{last_name.lower()} {first_initial}.")
        variants.add(f"{first_initial} {last_name.lower()}")
        variants.add(f"{first_initial}. {last_name.lower()}")
    
    # Last name only
    variants.add(last_name.lower())
    
    return list(variants)

def filter_pubs_by_author(pub_authors, name_variants):
    """Filter publications by author name matching."""
    for author in pub_authors:
        author_name = author.get('name', '').lower()
        if not author_name:
            continue
        
        for variant in name_variants:
            if variant in author_name or author_name in variant:
                return True
    return False

def search_pubmed(name, max_results=10):
    """Search PubMed for a researcher's publications."""
    # Parse name
    if ',' in name:
        parts = [p.strip() for p in name.split(',', 1)]
        last_name = parts[0]
        first_name = parts[1] if len(parts) > 1 else ''
    else:
        parts = name.split()
        if len(parts) < 2:
            return []
        last_name = parts[-1]
        first_name = ' '.join(parts[:-1])
    
    # Build query
    query = f"{last_name} {first_name}[Author]"
    
    try:
        # Search
        params = {
            'db': 'pubmed',
            'term': query,
            'retmax': max_results,
            'retmode': 'json'
        }
        resp = requests.get(PUBMED_SEARCH_URL, params=params, timeout=15)
        resp.raise_for_status()
        data = resp.json()
        
        id_list = data.get('esearchresult', {}).get('idlist', [])
        if not id_list:
            return []
        
        # Fetch details
        params = {
            'db': 'pubmed',
            'id': ','.join(id_list),
            'retmode': 'xml'
        }
        resp = requests.get(PUBMED_FETCH_URL, params=params, timeout=30)
        resp.raise_for_status()
        
        # Parse XML
        root = ET.fromstring(resp.content)
        publications = []
        
        for article in root.findall('.//PubmedArticle'):
            try:
                medline = article.find('.//MedlineCitation')
                art = medline.find('.//Article')
                
                # Title
                title_elem = art.find('.//ArticleTitle')
                title = title_elem.text if title_elem is not None else ''
                
                # Journal
                journal_elem = art.find('.//Journal/Title')
                journal = journal_elem.text if journal_elem is not None else ''
                
                # Year
                year_elem = art.find('.//Journal/JournalIssue/PubDate/Year')
                year = year_elem.text if year_elem is not None else ''
                
                # PMID
                pmid_elem = medline.find('.//PMID')
                pmid = pmid_elem.text if pmid_elem is not None else ''
                
                # DOI
                doi = ''
                for eid in article.findall('.//PubmedData/ArticleIdList/ArticleId'):
                    if eid.get('IdType') == 'doi':
                        doi = eid.text or ''
                        break
                
                # Authors
                authors = []
                for author_elem in art.findall('.//AuthorList/Author'):
                    last = author_elem.find('LastName')
                    fore = author_elem.find('ForeName')
                    if last is not None:
                        author_name = last.text or ''
                        if fore is not None and fore.text:
                            author_name = f"{fore.text} {author_name}"
                        authors.append({'name': author_name})
                
                # Abstract
                abstract_parts = []
                for abs_text in art.findall('.//Abstract/AbstractText'):
                    if abs_text.text:
                        abstract_parts.append(abs_text.text)
                abstract = ' '.join(abstract_parts)
                
                # MeSH terms
                mesh_terms = []
                for mesh in medline.findall('.//MeshHeadingList/MeshHeading/DescriptorName'):
                    if mesh.text:
                        mesh_terms.append(mesh.text)
                
                # Keywords
                keywords = []
                for kw in medline.findall('.//KeywordList/Keyword'):
                    if kw.text:
                        keywords.append(kw.text)
                
                publications.append({
                    'title': title,
                    'journal': journal,
                    'year': int(year) if year and year.isdigit() else None,
                    'pmid': pmid,
                    'doi': doi,
                    'authors': authors,
                    'abstract': abstract,
                    'mesh_terms': mesh_terms,
                    'author_keywords': keywords
                })
            except Exception as e:
                continue
        
        return publications
        
    except Exception as e:
        print(f'  Error searching PubMed: {e}')
        return []

def insert_publication(conn, investigator_id, pub):
    """Insert a publication into the database."""
    c = conn.cursor()
    
    # Check if already exists
    c.execute('SELECT id FROM publications WHERE pmid = ?', (pub['pmid'],))
    if c.fetchone():
        return False
    
    c.execute('''
        INSERT INTO publications (investigator_id, title, journal, year, pmid, doi, authors, abstract, mesh_terms, author_keywords)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    ''', (
        investigator_id,
        pub['title'],
        pub['journal'],
        pub['year'],
        pub['pmid'],
        pub['doi'],
        str(pub['authors']),
        pub['abstract'],
        str(pub['mesh_terms']),
        str(pub['author_keywords'])
    ))
    return True

# Get target PIs
c.execute('''
    SELECT i.id, i.name 
    FROM investigators i 
    WHERE i.excluded = 0 
    AND NOT EXISTS (SELECT 1 FROM publications p WHERE p.investigator_id = i.id)
    ORDER BY i.id
''')
target_pis = c.fetchall()

print(f'=== PHASE B: PUBMED RE-ENRICHMENT ===')
print(f'Target: {len(target_pis)} non-excluded PIs with 0 publications')
print(f'Batch size: 50, Delay: 2 seconds')
print()

batch_size = 50
delay_seconds = 2
total_processed = 0
total_with_pubs = 0
total_still_zero = 0
errors = 0

for batch_start in range(0, len(target_pis), batch_size):
    batch = target_pis[batch_start:batch_start + batch_size]
    
    print(f'--- Batch {batch_start // batch_size + 1} (PIs {batch_start + 1}-{batch_start + len(batch)}) ---')
    
    for pi in batch:
        try:
            pubs = search_pubmed(pi['name'], max_results=10)
            
            # Filter by author
            name_variants = build_name_variants(pi['name'])
            filtered_pubs = []
            for pub in pubs:
                if filter_pubs_by_author(pub['authors'], name_variants):
                    filtered_pubs.append(pub)
            
            # Insert
            inserted = 0
            for pub in filtered_pubs[:10]:  # Max 10 per PI
                if insert_publication(conn, pi['id'], pub):
                    inserted += 1
            
            if inserted > 0:
                total_with_pubs += 1
                print(f'  #{pi["id"]} {pi["name"]}: +{inserted} publications')
            
            total_processed += 1
            
        except Exception as e:
            errors += 1
            print(f'  #{pi["id"]} {pi["name"]}: ERROR - {e}')
    
    conn.commit()
    
    # Progress report every 200 PIs
    if (batch_start + len(batch)) % 200 == 0 or batch_start + len(batch) == len(target_pis):
        print(f'\n  PROGRESS: {total_processed}/{len(target_pis)} processed')
        print(f'  Now have publications: {total_with_pubs}')
        print(f'  Still at 0: {total_processed - total_with_pubs}')
        print()
    
    # Delay between batches
    if batch_start + batch_size < len(target_pis):
        time.sleep(delay_seconds)

print()
print('=== PHASE B COMPLETE ===')
print(f'Total PIs processed: {total_processed}')
print(f'Now have ≥1 publication: {total_with_pubs}')
print(f'Still at 0 publications: {total_processed - total_with_pubs}')
print(f'Errors: {errors}')
