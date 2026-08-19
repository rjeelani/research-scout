import sys, os, re
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from database import init_db, get_connection

init_db()
conn = get_connection()
c = conn.cursor()

RESEARCH_KEYWORDS = [
    'genomics', 'transcriptomics', 'proteomics', 'metabolomics', 'epigenetics',
    'bioinformatics', 'computational biology', 'machine learning', 'deep learning',
    'statistical genetics', 'population genetics', 'single-cell', 'spatial',
    'CRISPR', 'gene therapy', 'immunology', 'cancer', 'neuroscience',
    'systems biology', 'network biology', 'multi-omics', 'data science',
    'RNA-seq', 'ChIP-seq', 'ATAC-seq', 'scRNA-seq', 'spatial transcriptomics',
    'GWAS', 'eQTL', 'Mendelian randomization', 'causal inference',
    'Bayesian', 'regression', 'classification', 'clustering', 'dimensionality reduction',
    'PCR', 'qPCR', 'Western blot', 'flow cytometry', 'microscopy',
    'cell culture', 'animal models', 'clinical trials', 'epidemiology',
    'biostatistics', 'survival analysis', 'longitudinal analysis',
]

c.execute('''
    SELECT i.id, i.name, GROUP_CONCAT(DISTINCT p.mesh_terms) as all_mesh, GROUP_CONCAT(DISTINCT p.author_keywords) as all_kw
    FROM investigators i
    JOIN publications p ON i.id = p.investigator_id
    WHERE i.excluded = 0
    AND (i.keywords IS NULL OR length(i.keywords) <= 5)
    GROUP BY i.id
''')
pis_with_pubs = c.fetchall()

print(f'PIs with publications but no keywords: {len(pis_with_pubs)}')

updated = 0
for pi in pis_with_pubs:
    all_text = f"{pi['all_mesh'] or ''} {pi['all_kw'] or ''}".lower()
    
    found = [kw for kw in RESEARCH_KEYWORDS if kw.lower() in all_text]
    
    if not found:
        mesh = pi['all_mesh'] or ''
        mesh_clean = re.sub(r"[\\[\\]']", '', mesh)
        mesh_list = [m.strip() for m in mesh_clean.split(',') if m.strip() and len(m.strip()) > 3]
        seen = set()
        unique_mesh = []
        for m in mesh_list:
            if m.lower() not in seen:
                seen.add(m.lower())
                unique_mesh.append(m)
        keywords = ', '.join(unique_mesh[:10])
    else:
        keywords = ', '.join(found[:15])
    
    if keywords:
        c.execute('UPDATE investigators SET keywords = ? WHERE id = ?', (keywords, pi['id']))
        updated += 1

conn.commit()
print(f'Updated {updated} PIs with PubMed-derived keywords')

c.execute("SELECT COUNT(*) as cnt FROM investigators WHERE excluded = 0 AND keywords IS NOT NULL AND length(keywords) > 5")
has_kw = c.fetchone()['cnt']
c.execute("SELECT COUNT(*) as cnt FROM investigators WHERE excluded = 0 AND (keywords IS NULL OR length(keywords) <= 5)")
no_kw = c.fetchone()['cnt']
print(f'PIs with keywords now: {has_kw}')
print(f'PIs without keywords: {no_kw}')
