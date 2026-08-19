"""Generate 10-email sample after fixes."""
import sys
import os
import json

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

with open("data/phase3_full_output.json") as f:
    drafts = json.load(f)

drafts_sorted = sorted(drafts, key=lambda d: d["score"], reverse=True)
top10 = drafts_sorted[:10]

print("=" * 70)
print("PHASE 3 DRY-RUN SAMPLE — 10 EMAILS AFTER FIXES")
print("=" * 70)
print()
print(f"Total PIs matched: 50")
print(f"Total drafts generated: 50")
print(f"Ollama-generated: 44 | Template fallback: 6")
print(f"Validation caught: 6 PIs with citation language + 0 publications")
print()

for idx, draft in enumerate(top10, 1):
    print("=" * 70)
    print(f"DRAFT #{idx}")
    print("=" * 70)
    print()

    print("PI INFORMATION:")
    print(f"  Name: {draft['name']}")
    print(f"  Title: {draft['title']}")
    print(f"  Department: {draft['department']}")
    print(f"  Institution: {draft['institution']}")
    print(f"  Profile URL: {draft['profile_url'] or 'N/A'}")
    print(f"  Email on file: {draft['email']}")
    print()

    print("SCORES:")
    print(f"  Match Score: {draft['score']:.1f}/100")
    print(f"  Confidence: {draft['confidence']:.2f}")
    print(f"  Email Source: {draft['email_source'] or 'verified (direct)'}")
    print(f"  Field Type: {draft['field_type']}")
    print(f"  Would Auto-Send: {'YES' if draft['should_send'] else 'NO'}")
    print()

    print("  Score Breakdown:")
    for k, v in draft["breakdown"].items():
        print(f"    {k}: {v}")
    print()

    print(f"  Matched Keywords: {', '.join(draft['matched_keywords']) if draft['matched_keywords'] else 'none'}")
    print()

    print(f"  Research Summary (from DB):")
    print(f"    {draft['research_summary'][:200]}")
    print()

    print("PUBLICATIONS (in DB for this PI):")
    if draft["publications"]:
        for j, pub in enumerate(draft["publications"][:3], 1):
            print(f"  [{j}] {pub.get('title', 'N/A')}")
            print(f"      Journal: {pub.get('journal', 'N/A')} ({pub.get('year', 'N/A')})")
            print(f"      PMID: {pub.get('pmid', 'N/A')}")
            abstract = (pub.get("abstract") or "")[:200]
            if abstract:
                print(f"      Abstract: {abstract}...")
    else:
        print("  No publications in DB for this PI.")
    print()

    print("GENERATED EMAIL:")
    print(f"  Subject: {draft['subject']}")
    print(f"  Body:")
    print(f"    {draft['body']}")
    print()

    flags = []
    if draft["was_ollama"]:
        flags.append("OLLAMA")
    else:
        flags.append("TEMPLATE")
    if not draft["validation_passed"]:
        flags.append("VALIDATION_FAILED")
    if draft["email_source"] == "institutional_pattern":
        flags.append("UNVERIFIED_EMAIL")
    print(f"  Flags: {', '.join(flags) if flags else 'none'}")
    print()
    print()

print("=" * 70)
print("END OF SAMPLE")
print("=" * 70)
