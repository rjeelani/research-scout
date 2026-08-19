import requests
import json
import re
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from database import init_db, get_publications, get_investigator

init_db()

# Get a PI with publications
inv = get_investigator(780)  # Andrew Paterson - has genomics keywords
pubs = get_publications(780)

print(f"PI: {inv.get('name')}")
print(f"Keywords: {inv.get('keywords', '')[:200]}")
print(f"Publications: {len(pubs)}")
if pubs:
    print(f"  First pub: {pubs[0].get('title', '')[:100]}")
    print(f"  Abstract: {(pubs[0].get('abstract') or '')[:200]}")

# Build a simplified version of the prompt
pub_context = ""
if pubs:
    pub_lines = []
    for p in pubs[:2]:
        line = f"- Title: {p.get('title', '')}"
        if p.get("journal"):
            line += f"\n  Journal: {p['journal']}"
        if p.get("year"):
            line += f" ({p['year']})"
        if p.get("abstract"):
            line += f"\n  Abstract: {p['abstract'][:300]}..."
        pub_lines.append(line)
    pub_context = "\n".join(pub_lines)

prompt = f"""You are a cold email specialist for undergraduate research outreach.

RULES:
1. Hard 200-word limit.
2. Never open with "I", "My name is".
3. Every email must contain one specific paper reference.
4. Every email must end with one scientific question.
5. Return ONLY valid JSON.

=== PI PROFILE ===
Name: {inv.get('name')}
Department: {inv.get('department')}
Research Summary: {(inv.get('research_summary') or 'Not available')[:300]}

=== PUBLICATIONS ===
{pub_context}

=== OUTPUT ===
{{
  "subject": "string",
  "body": "string",
  "confidence_score": 0.8
}}"""

print(f"\nPrompt length: {len(prompt)} chars")
print(f"\nSending to Ollama...")

resp = requests.post(
    "http://localhost:11434/api/generate",
    json={
        "model": "llama3:8b",
        "prompt": prompt,
        "stream": False,
        "options": {
            "temperature": 0.7,
            "top_p": 0.9,
            "num_predict": 500,
        },
    },
    timeout=120,
)

print(f"Status: {resp.status_code}")
raw = resp.json().get("response", "").strip()
print(f"Raw response ({len(raw)} chars):")
print(raw[:1000])

# Parse
raw_cleaned = re.sub(r'^```(?:json)?\s*', '', raw)
raw_cleaned = re.sub(r'\s*```$', '', raw_cleaned)
raw_cleaned = re.sub(r'^["\']+', "", raw_cleaned)
raw_cleaned = re.sub(r'["\']+$', "", raw_cleaned)

try:
    parsed = json.loads(raw_cleaned)
    print(f"\nParsed successfully!")
    print(f"  Subject: {parsed.get('subject')}")
    print(f"  Body: {parsed.get('body', '')[:200]}...")
    print(f"  Confidence: {parsed.get('confidence_score')}")
except json.JSONDecodeError as e:
    print(f"\nJSON decode error: {e}")
    print(f"  Cleaned response: {raw_cleaned[:500]}")
