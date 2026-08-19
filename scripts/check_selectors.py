import requests
from bs4 import BeautifulSoup

resp = requests.get("https://www.dlsph.utoronto.ca/faculty-profile/kustra-rafal/", timeout=15)
soup = BeautifulSoup(resp.text, "html.parser")

selectors = [
    ".field--name-field-research-interests",
    ".field--name-field-research-summary",
    ".field--name-body",
    "[class*='research']",
    "[class*='biography']",
    "[class*='bio']",
]

for s in selectors:
    el = soup.select_one(s)
    if el:
        text = el.get_text(separator=" ", strip=True)[:200]
        print(f"MATCH: {s}")
        print(f"  Tag: {el.name}, Classes: {el.get('class', [])}")
        print(f"  Text: {text}")
        print()
