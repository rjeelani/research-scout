import requests
from bs4 import BeautifulSoup

resp = requests.get("https://www.dlsph.utoronto.ca/faculty-profile/kustra-rafal/", timeout=15)
soup = BeautifulSoup(resp.text, "html.parser")

article = soup.select_one("article")
if article:
    # Find all divs with class attributes
    divs = article.find_all("div", class_=True)
    print(f"Found {len(divs)} divs with classes in article:")
    for d in divs[:20]:
        classes = d.get("class", [])
        text = d.get_text(separator=" ", strip=True)[:100]
        print(f"  Classes: {classes}")
        print(f"  Text: {text}")
        print()
