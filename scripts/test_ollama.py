import requests
import json
import re

# Test Ollama with a simple prompt
prompt = """Return ONLY valid JSON. No preamble. No markdown fences.

{
  "subject": "string",
  "body": "string",
  "confidence_score": 0.8
}"""

print("Testing Ollama...")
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
    timeout=90,
)

print(f"Status: {resp.status_code}")
raw = resp.json().get("response", "").strip()
print(f"Raw response ({len(raw)} chars):")
print(raw[:1000])

# Try to parse
raw_cleaned = re.sub(r'^```(?:json)?\s*', '', raw)
raw_cleaned = re.sub(r'\s*```$', '', raw_cleaned)
raw_cleaned = re.sub(r'^["\']+', "", raw_cleaned)
raw_cleaned = re.sub(r'["\']+$', "", raw_cleaned)

print(f"\nCleaned ({len(raw_cleaned)} chars):")
print(raw_cleaned[:500])

try:
    parsed = json.loads(raw_cleaned)
    print(f"\nParsed successfully: {parsed}")
except json.JSONDecodeError as e:
    print(f"\nJSON decode error: {e}")
