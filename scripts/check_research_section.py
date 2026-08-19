import requests
from bs4 import BeautifulSoup
import re

resp = requests.get("https://www.dlsph.utoronto.ca/faculty-profile/kustra-rafal/", timeout=15)
soup = BeautifulSoup(resp.text, "html.parser")

article = soup.select_one("article")
if article:
    text = article.get_text(separator=" ", strip=True)
    
    # Find "Research Interests" section
    match = re.search(r'Research Interests?\s*(.*?)(?=Education|Teaching|Other|Primary|Back to|$)', text, re.IGNORECASE)
    if match:
        research_text = match.group(1).strip()
        print(f"Research Interests found:")
        print(f"  {research_text[:500]}")
    else:
        print("No 'Research Interests' section found")
        print(f"Full text: {text[:500]}")
