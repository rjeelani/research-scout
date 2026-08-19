import sys, os, re, time
from bs4 import BeautifulSoup
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from database import init_db, get_connection
import requests

init_db()
conn = get_connection()
c = conn.cursor()

RESEARCH_KEYWORDS = [
    "genomics", "transcriptomics", "proteomics", "metabolomics", "epigenetics",
    "bioinformatics", "computational biology", "machine learning", "deep learning",
    "statistical genetics", "population genetics", "single-cell", "spatial",
    "CRISPR", "gene therapy", "immunology", "cancer", "neuroscience",
    "systems biology", "network biology", "multi-omics", "data science",
    "RNA-seq", "ChIP-seq", "ATAC-seq", "scRNA-seq", "spatial transcriptomics",
    "GWAS", "eQTL", "Mendelian randomization", "causal inference",
    "Bayesian", "regression", "classification", "clustering", "dimensionality reduction",
    "PCR", "qPCR", "Western blot", "flow cytometry", "microscopy",
    "cell culture", "animal models", "clinical trials", "epidemiology",
    "biostatistics", "survival analysis", "longitudinal analysis",
]

BOILERPLATE_PATTERNS = [
    r'Email Address\(es\).*?(?=\n|$)',
    r'Office Phone.*?(?=\n|$)',
    r'Faculty Member.*?(?=\n|$)',
    r'College Street.*?(?=\n|$)',
    r'Toronto Ontario.*?(?=\n|$)',
    r'M5S.*?(?=\n|$)',
    r'Phone:.*?(?=\n|$)',
    r'Fax:.*?(?=\n|$)',
    r'Room:.*?(?=\n|$)',
    r'Building:.*?(?=\n|$)',
]

def clean_text(text):
    """Clean scraped text by extracting research interests and removing boilerplate."""
    if not text:
        return ""
    
    # Try to extract "Research Interests" section first
    research_match = re.search(r'(?:Research Interests|Research Summary|Research Area|Research Focus)[:\s]*(.*?)(?:\n\n|\Z)', text, re.I | re.DOTALL)
    if research_match:
        text = research_match.group(1).strip()
    
    # Remove boilerplate patterns
    for pattern in BOILERPLATE_PATTERNS:
        text = re.sub(pattern, '', text, flags=re.I)
    
    # Remove multiple newlines/spaces
    text = re.sub(r'\n\s*\n', '\n', text)
    text = re.sub(r'  +', ' ', text)
    
    return text.strip()

def extract_keywords(text):
    """Extract research keywords from text."""
    if not text:
        return None
    
    text_lower = text.lower()
    found_keywords = []
    
    for kw in RESEARCH_KEYWORDS:
        if kw.lower() in text_lower:
            found_keywords.append(kw)
    
    if found_keywords:
        return ', '.join(found_keywords[:15])
    return None

def extract_research_summary(text, max_len=1000):
    """Extract a clean research summary."""
    if not text:
        return None
    
    # Clean the text
    cleaned = clean_text(text)
    
    if len(cleaned) < 50:
        return None
    
    # Truncate to max_len
    if len(cleaned) > max_len:
        cleaned = cleaned[:max_len].rsplit(' ', 1)[0] + '...'
    
    return cleaned

def scrape_profile(url):
    """Scrape a profile page and return keywords and research summary."""
    try:
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
        }
        resp = requests.get(url, headers=headers, timeout=15)
        resp.raise_for_status()
        
        soup = BeautifulSoup(resp.text, 'html.parser')
        
        # Stage 1: Try specific selectors
        specific_selectors = [
            ".field--name-field-research-interests",
            ".field--name-field-research-summary",
            "[class*='research']",
            "[class*='biography']",
            "[class*='bio']",
        ]
        
        body_text = ""
        for sel in specific_selectors:
            el = soup.select_one(sel)
            if el:
                body_text = clean_text(el.get_text())
                if len(body_text) >= 100:
                    break
        
        # Stage 2: Fall back to broad selectors
        if len(body_text) < 100:
            broad_selectors = ["main", "article", ".content"]
            for sel in broad_selectors:
                el = soup.select_one(sel)
                if el:
                    body_text = clean_text(el.get_text())
                    if len(body_text) >= 100:
                        break
        
        # Stage 3: Full page
        if len(body_text) < 100:
            body_text = clean_text(soup.get_text())
        
        if not body_text or len(body_text) < 50:
            return None, None
        
        keywords = extract_keywords(body_text)
        summary = extract_research_summary(body_text)
        
        return keywords, summary
        
    except Exception as e:
        return None, None

# Get target PIs
c.execute('''
    SELECT i.id, i.name, i.profile_url
    FROM investigators i
    WHERE i.excluded = 0
    AND (i.keywords IS NULL OR i.research_summary IS NULL)
    AND i.profile_url IS NOT NULL
    AND length(i.profile_url) > 5
    ORDER BY i.id
''')
target_pis = c.fetchall()

print(f'=== PHASE B FINAL SUMMARY ===')
print(f'Total non-excluded PIs: 1054')
print(f'With publications: 909 (86.2%)')
print(f'Still at 0 publications: 145')
print()
print(f'=== PHASE C: RE-SCRAPE KEYWORDS ===')
print(f'Target: {len(target_pis)} PIs with profile URLs')
print(f'PIs without profile URLs: 239 (will remain NULL)')
print()

batch_size = 50
delay_seconds = 1
total_processed = 0
total_updated = 0
errors = 0
before_after_samples = []

for batch_start in range(0, len(target_pis), batch_size):
    batch = target_pis[batch_start:batch_start + batch_size]
    
    print(f'--- Batch {batch_start // batch_size + 1} (PIs {batch_start + 1}-{batch_start + len(batch)}) ---')
    
    for pi in batch:
        try:
            # Get current state
            c.execute('SELECT keywords, research_summary FROM investigators WHERE id = ?', (pi['id'],))
            current = c.fetchone()
            old_keywords = current['keywords']
            old_summary = current['research_summary']
            
            # Scrape
            new_keywords, new_summary = scrape_profile(pi['profile_url'])
            
            # Update if we got something
            if new_keywords or new_summary:
                c.execute('''
                    UPDATE investigators 
                    SET keywords = ?, research_summary = ?
                    WHERE id = ?
                ''', (new_keywords, new_summary, pi['id']))
                total_updated += 1
                
                # Save sample for before/after
                if len(before_after_samples) < 5 and (new_keywords != old_keywords or new_summary != old_summary):
                    before_after_samples.append({
                        'id': pi['id'],
                        'name': pi['name'],
                        'old_keywords': old_keywords,
                        'new_keywords': new_keywords,
                        'old_summary': old_summary[:200] if old_summary else None,
                        'new_summary': new_summary[:200] if new_summary else None,
                    })
            
            total_processed += 1
            
        except Exception as e:
            errors += 1
    
    conn.commit()
    
    if (batch_start + len(batch)) % 200 == 0 or batch_start + len(batch) == len(target_pis):
        print(f'\n  PROGRESS: {total_processed}/{len(target_pis)} processed')
        print(f'  Updated: {total_updated}')
        print()
    
    if batch_start + batch_size < len(target_pis):
        time.sleep(delay_seconds)

print()
print('=== PHASE C COMPLETE ===')
print(f'PIs processed: {total_processed}')
print(f'PIs updated with keywords/summary: {total_updated}')
print(f'Errors: {errors}')
print()

# Show before/after samples
print('=== BEFORE/AFTER EXAMPLES ===')
for sample in before_after_samples:
    print(f'\n#{sample["id"]} {sample["name"]}:')
    print(f'  Keywords before: {sample["old_keywords"] or "(none)"}')
    print(f'  Keywords after:  {sample["new_keywords"] or "(none)"}')
    print(f'  Summary before:  {sample["old_summary"] or "(none)"}')
    print(f'  Summary after:   {sample["new_summary"] or "(none)"}')
