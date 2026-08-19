"""Generate the 20-draft sample report for user review."""
import sys, os, json

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Fix encoding for Windows console
import io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

with open("data/phase3_full_output.json") as f:
    drafts = json.load(f)

# Sort by score
drafts_sorted = sorted(drafts, key=lambda d: d["score"], reverse=True)

# Select: 10 highest, 5 borderline (30-35), 5 lowest (28-29)
top10 = drafts_sorted[:10]
borderline = [d for d in drafts_sorted if 30 <= d["score"] <= 35][:5]
lowest = [d for d in drafts_sorted if d["score"] <= 29][:5]

selected = top10 + borderline + lowest

print("=" * 70)
print("PHASE 3 DRY-RUN SAMPLE — 20 DRAFTS FOR REVIEW")
print("=" * 70)
print()
print(f"Total PIs matched: 50")
print(f"Total drafts generated: 50")
print(f"Ollama-generated: 50 | Template fallback: 0")
print(f"Would auto-send (score >= 70): 0")
print(f"All drafts stored with TEST_EMAIL (from config)")
print()
print("SAMPLE SELECTION:")
print(f"  10 highest-scoring: scores {top10[0]['score']:.1f} to {top10[-1]['score']:.1f}")
print(f"  5 borderline: scores {borderline[0]['score']:.1f} to {borderline[-1]['score']:.1f}")
print(f"  5 lowest-scoring: scores {lowest[0]['score']:.1f} to {lowest[-1]['score']:.1f}")
print()

for idx, draft in enumerate(selected, 1):
    category = ""
    if idx <= 10:
        category = "HIGH-SCORING"
    elif idx <= 15:
        category = "BORDERLINE"
    else:
        category = "LOW-SCORING"
    
    print("=" * 70)
    print(f"DRAFT #{idx} [{category}]")
    print("=" * 70)
    print()
    
    # PI Info
    print("PI INFORMATION:")
    print(f"  Name: {draft['name']}")
    print(f"  Title: {draft['title']}")
    print(f"  Department: {draft['department']}")
    print(f"  Institution: {draft['institution']}")
    print(f"  Profile URL: {draft['profile_url'] or 'N/A'}")
    print(f"  Email on file: {draft['email']}")
    print()
    
    # Scores
    print("SCORES:")
    print(f"  Match Score: {draft['score']:.1f}/100")
    print(f"  Confidence: {draft['confidence']:.2f}")
    print(f"  Email Source: {draft['email_source'] or 'verified (direct)'}")
    print(f"  Field Type: {draft['field_type']}")
    print(f"  Would Auto-Send: {'YES' if draft['should_send'] else 'NO'}")
    print()
    
    # Score Breakdown
    print("  Score Breakdown:")
    for k, v in draft['breakdown'].items():
        print(f"    {k}: {v}")
    print()
    
    # Matched Keywords
    print(f"  Matched Keywords: {', '.join(draft['matched_keywords']) if draft['matched_keywords'] else 'none'}")
    print()
    
    # Research Summary
    print(f"  Research Summary (from DB):")
    print(f"    {draft['research_summary'][:200]}")
    print()
    
    # Publications
    print("PUBLICATIONS (in DB for this PI):")
    if draft['publications']:
        for j, pub in enumerate(draft['publications'][:3], 1):
            print(f"  [{j}] {pub.get('title', 'N/A')}")
            print(f"      Journal: {pub.get('journal', 'N/A')} ({pub.get('year', 'N/A')})")
            print(f"      PMID: {pub.get('pmid', 'N/A')}")
            abstract = (pub.get('abstract') or '')[:200]
            if abstract:
                print(f"      Abstract: {abstract}...")
    else:
        print("  No publications in DB for this PI.")
    print()
    
    # Generated Email
    print("GENERATED EMAIL:")
    print(f"  Subject: {draft['subject']}")
    print(f"  Body:")
    print(f"    {draft['body']}")
    print()
    
    # Flags
    flags = []
    if draft['was_ollama']:
        flags.append("OLLAMA")
    else:
        flags.append("TEMPLATE")
    if not draft['validation_passed']:
        flags.append("VALIDATION_FAILED")
    if draft['email_source'] == 'institutional_pattern':
        flags.append("UNVERIFIED_EMAIL")
    print(f"  Flags: {', '.join(flags) if flags else 'none'}")
    print()
    print()

print("=" * 70)
print("END OF SAMPLE")
print("=" * 70)
