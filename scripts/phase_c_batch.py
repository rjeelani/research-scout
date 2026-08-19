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
    if not text:
        return ""
    research_match = re.search(r'(?:Research Interests|Research Summary|Research Area|Research Focus)[:\s]*(.*?)(?:\n\n|\Z)', text, re.I | re.DOTALL)
    if research_match:
        text = research_match.group(1).strip()
    for pattern in BOILERPLATE_PATTERNS:
        text = re.sub(pattern, '', text, flags=re.I)
    text = re.sub(r'\n\s*\n', '\n', text)
    text = re.sub(r'  +', ' ', text)
    return text.strip()

def extract_keywords(text):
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
    if not text:
        return None
    cleaned = clean_text(text)
    if len(cleaned) < 50:
        return None
    if len(cleaned) > max_len:
        cleaned = cleaned[:max_len].rsplit(' ', 1)[0] + '...'
    return cleaned

def scrape_profile(url):
    try:
        headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'}
        resp = requests.get(url, headers=headers, timeout=10)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, 'html.parser')
        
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
        
        if len(body_text) < 100:
            broad_selectors = ["main", "article", ".content"]
            for sel in broad_selectors:
                el = soup.select_one(sel)
                if el:
                    body_text = clean_text(el.get_text())
                    if len(body_text) >= 100:
                        break
        
        if len(body_text) < 100:
            body_text = clean_text(soup.get_text())
        
        if not body_text or len(body_text) < 50:
            return None, None
        
        keywords = extract_keywords(body_text)
        summary = extract_research_summary(body_text)
        return keywords, summary
    except Exception:
        return None, None

# Get target PIs - only those still needing keywords
c.execute('''
    SELECT i.id, i.name, i.profile_url
    FROM investigators i
    WHERE i.excluded = 0
    AND (i.keywords IS NULL OR length(i.keywords) <= 5)
    AND i.profile_url IS NOT NULL
    AND length(i.profile_url) > 5
    ORDER BY i.id
    LIMIT 100
''')
target_pis = c.fetchall()

print(f'Processing batch of {len(target_pis)} PIs...')

total_updated = 0
samples = []

for i, pi in enumerate(target_pis):
    c.execute('SELECT keywords, research_summary FROM investigators WHERE id = ?', (pi['id'],))
    current = c.fetchone()
    old_keywords = current['keywords']
    old_summary = current['research_summary']
    
    new_keywords, new_summary = scrape_profile(pi['profile_url'])
    
    if new_keywords or new_summary:
        c.execute('UPDATE investigators SET keywords = ?, research_summary = ? WHERE id = ?', 
                  (new_keywords, new_summary, pi['id']))
        total_updated += 1
        
        if len(samples) < 5 and (new_keywords != old_keywords or new_summary != old_summary):
            samples.append({
                'id': pi['id'], 'name': pi['name'],
                'old_keywords': old_keywords, 'new_keywords': new_keywords,
                'old_summary': (old_summary or '')[:200],
                'new_summary': (new_summary or '')[:200],
            })
    
    if (i + 1) % 25 == 0:
        print(f'  Processed {i + 1}/{len(target_pis)}, updated: {total_updated}')

conn.commit()

print(f'\nBatch complete: {total_updated} updated out of {len(target_pis)} processed')
print()
print('=== BEFORE/AFTER SAMPLES ===')
for s in samples:
    print(f'\n#{s["id"]} {s["name"]}:')
    print(f'  Keywords before: {s["old_keywords"] or "(none)"}')
    print(f'  Keywords after:  {s["new_keywords"] or "(none)"}')
    if s["new_summary"]:
        print(f'  Summary after:   {s["new_summary"][:150]}...')
