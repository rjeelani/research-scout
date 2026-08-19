"""FIX 3: Test research_summary extraction on Dalla Lana PI."""
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from database import init_db, get_connection, get_investigator
from scraper.base import clean_text

init_db()

# Get current research_summary for PI #645 (Kustra, Rafal)
conn = get_connection()
c = conn.cursor()
c.execute("SELECT research_summary FROM investigators WHERE id = 645")
row = c.fetchone()
old_summary = row["research_summary"] if row else ""
conn.close()

print("=" * 60)
print("FIX 3: research_summary extraction test")
print("=" * 60)
print(f"\nPI #645: Kustra, Rafal")
print(f"\nBEFORE (current DB):")
print(f"  Length: {len(old_summary)} chars")
print(f"  Content: {old_summary[:300]}...")

# Now test the new extraction logic
import requests
from bs4 import BeautifulSoup

resp = requests.get("https://www.dlsph.utoronto.ca/faculty-profile/kustra-rafal/", timeout=15)
soup = BeautifulSoup(resp.text, "html.parser")

# Stage 1: Specific selectors
specific_selectors = [
    ".field--name-field-research-interests",
    ".field--name-field-research-summary",
    ".field--name-body",
    "[class*='research']",
    "[class*='biography']",
    "[class*='bio']",
]
body_text = ""
matched_selector = ""
for sel in specific_selectors:
    el = soup.select_one(sel)
    if el:
        body_text = clean_text(el.get_text())
        if len(body_text) >= 100:
            matched_selector = sel
            break

# Stage 2: Broad selectors
if len(body_text) < 100:
    broad_selectors = ["main", "article", ".content"]
    for sel in broad_selectors:
        el = soup.select_one(sel)
        if el:
            body_text = clean_text(el.get_text())
            if len(body_text) >= 100:
                matched_selector = sel
                break

# Final fallback
if len(body_text) < 100:
    body_text = clean_text(soup.get_text())
    matched_selector = "entire page"

new_summary = body_text[:2000]

print(f"\nAFTER (new extraction):")
print(f"  Matched selector: {matched_selector}")
print(f"  Length: {len(new_summary)} chars")
print(f"  Content: {new_summary[:300]}...")

# Update the database
conn = get_connection()
c = conn.cursor()
c.execute("UPDATE investigators SET research_summary = ? WHERE id = 645", (new_summary,))
conn.commit()
conn.close()

print(f"\nDatabase updated.")
