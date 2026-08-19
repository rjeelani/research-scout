"""Test FIX 1: _validate_paper_references() with empty publications."""
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from email_generator import _validate_paper_references

print("=" * 60)
print("FIX 1: Testing _validate_paper_references()")
print("=" * 60)

# Test 1: Empty body, empty publications -> should pass
valid, reason = _validate_paper_references("", [])
print(f"\nTest 1: Empty body, empty pubs")
print(f"  Result: {'PASS' if valid else 'REJECT'}")
print(f"  Reason: {reason or 'none'}")

# Test 2: Body with NO citation patterns, empty publications -> should pass
body_no_cite = "Your department does interesting work in computational biology. I have skills in Python and R."
valid, reason = _validate_paper_references(body_no_cite, [])
print(f"\nTest 2: No citation patterns, empty pubs")
print(f"  Result: {'PASS' if valid else 'REJECT'}")
print(f"  Reason: {reason or 'none'}")

# Test 3: Body with FAKE quoted title, empty publications -> should REJECT
body_fake_title = 'I read your paper "A novel approach to genomic analysis in cancer patients" and found it compelling.'
valid, reason = _validate_paper_references(body_fake_title, [])
print(f"\nTest 3: Fake quoted title, empty pubs")
print(f"  Result: {'PASS' if valid else 'REJECT'} (expected: REJECT)")
print(f"  Reason: {reason}")

# Test 4: Body with "your research on", empty publications -> should REJECT
body_your_research = "Your research on machine learning in healthcare has significant implications for patient outcomes."
valid, reason = _validate_paper_references(body_your_research, [])
print(f"\nTest 4: 'your research on', empty pubs")
print(f"  Result: {'PASS' if valid else 'REJECT'} (expected: REJECT)")
print(f"  Reason: {reason}")

# Test 5: Body with "your paper", empty publications -> should REJECT
body_your_paper = "Your recent paper demonstrates the potential for genomic analysis."
valid, reason = _validate_paper_references(body_your_paper, [])
print(f"\nTest 5: 'your paper', empty pubs")
print(f"  Result: {'PASS' if valid else 'REJECT'} (expected: REJECT)")
print(f"  Reason: {reason}")

# Test 6: Body with "published in Nature", empty publications -> should REJECT
body_journal = "This work was published in Nature and has broad implications."
valid, reason = _validate_paper_references(body_journal, [])
print(f"\nTest 6: 'published in Nature', empty pubs")
print(f"  Result: {'PASS' if valid else 'REJECT'} (expected: REJECT)")
print(f"  Reason: {reason}")

# Test 7: Body with real title, real publications -> should PASS
real_pubs = [{"title": "A novel approach to genomic analysis", "journal": "Nature", "year": 2024}]
body_real = 'I read your paper "A novel approach to genomic analysis" and found it compelling.'
valid, reason = _validate_paper_references(body_real, real_pubs)
print(f"\nTest 7: Real title, real pubs")
print(f"  Result: {'PASS' if valid else 'REJECT'} (expected: PASS)")
print(f"  Reason: {reason or 'none'}")

# Test 8: Body with fake title, real publications -> should REJECT
body_fake_vs_real = 'I read your paper "A completely made up title about quantum computing" and found it compelling.'
valid, reason = _validate_paper_references(body_fake_vs_real, real_pubs)
print(f"\nTest 8: Fake title vs real pubs")
print(f"  Result: {'PASS' if valid else 'REJECT'} (expected: REJECT)")
print(f"  Reason: {reason}")

print("\n" + "=" * 60)
print("All tests complete.")
print("=" * 60)
