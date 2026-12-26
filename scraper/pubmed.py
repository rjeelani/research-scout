import re
import time
import logging
import xml.etree.ElementTree as ET
import requests
from datetime import date

from scraper.base import EMAIL_RE, _plain, is_author, name_parts, pick_email
from database import get_connection, insert_publications, update_investigator

logger = logging.getLogger(__name__)

PUBMED_SEARCH_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi"
PUBMED_FETCH_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi"

REQUEST_DELAY = 0.5

FUNDING_PATTERNS = [
    re.compile(r'(?:supported|funded|grant|award|provided)\s+(?:by|from|to)\s+(.+?)(?:\.|,|\s+and\s+|\s+to\s+)', re.I),
    re.compile(r'(?:NIH|NSERC|CIHR|NSF|SSHRC|CIHR|CCSRI|CFC|CRC)\s+(?:grant|award|funding)\s+(?:number\s+)?(\S+)', re.I),
    re.compile(r'Grant\s+(?:No\.?|number|#)\s*(\S+)', re.I),
]


def _get(url, params):
    import config
    params = {"db": "pubmed", "retmode": "xml", **params}
    if config.NCBI_API_KEY:
        params["api_key"] = config.NCBI_API_KEY
    for attempt in range(3):
        time.sleep(0.12 if config.NCBI_API_KEY else 0.4)  # NCBI allows 10 or 3 requests a second
        resp = requests.get(url, params=params, timeout=20)
        if resp.status_code != 429:
            resp.raise_for_status()
            return resp.content
        time.sleep(3 * (attempt + 1))
    resp.raise_for_status()


def find_publications(name, limit=10):
    """Recent papers by this person at a Toronto institution. The affiliation keeps namesakes out."""
    first, last = name_parts(name)
    if not first or len(last) < 2:
        return []
    query = f'"{last} {first}*"[Author] AND (Toronto[Affiliation] OR Mississauga[Affiliation])'
    root = ET.fromstring(_get(PUBMED_SEARCH_URL, {"term": query, "retmax": limit, "sort": "pub_date"}))
    pmids = [el.text for el in root.findall(".//IdList/Id") if el.text]
    if not pmids:
        return []
    return _filter_pubs_by_author(_parse_pubmed_xml(_get(PUBMED_FETCH_URL, {"id": ",".join(pmids)})), name)


def find_people_by_interests(interests, per_interest=1000, years=4):
    """Find which people we already know lead recent papers on each interest, and store those papers.

    One search per interest covers everyone at once, instead of one search per person.
    Returns how many people were linked to at least one paper.
    """
    from research_terms import term_groups
    conn = get_connection()
    people = {}
    for row in conn.execute("SELECT id, name FROM investigators"):
        first, last = name_parts(row["name"])
        if first and len(last) > 1:
            people.setdefault(last, []).append((row["id"], row["name"]))
    conn.close()
    names = {inv_id: name for group in people.values() for inv_id, name in group}

    found, since = {}, date.today().year - years
    for interest in interests:
        words = " AND ".join("(" + " OR ".join(f'"{t}"[Title/Abstract]' for t in group) + ")"
                             for group in term_groups(interest))
        query = (f"{words} AND (Toronto[Affiliation] OR Mississauga[Affiliation] OR Scarborough[Affiliation]) "
                 f"AND {since}:3000[dp]")
        try:
            root = ET.fromstring(_get(PUBMED_SEARCH_URL, {"term": query, "retmax": per_interest, "sort": "relevance"}))
            pmids = [el.text for el in root.findall(".//IdList/Id") if el.text]
            papers = []
            for i in range(0, len(pmids), 100):
                papers += _parse_pubmed_xml(_get(PUBMED_FETCH_URL, {"id": ",".join(pmids[i:i + 100])}))
        except Exception as e:
            logger.warning("PubMed search for '%s' failed: %s", interest, e)
            continue
        for paper in papers:
            for inv_id in _known_leads(paper, people):
                found.setdefault(inv_id, {})[paper["pmid"]] = paper
    for inv_id, papers in found.items():
        insert_publications(inv_id, _with_own_address(papers.values(), names[inv_id]))
        _keep_printed_address(inv_id, list(papers.values()))
    return len(found)


def _keep_printed_address(investigator_id, papers):
    """Store the address a paper prints beside this author, if we have none. Newest paper first."""
    from database import get_investigator
    from email_discovery import _is_institutional_email
    person = get_investigator(investigator_id)
    if not person or person.get("email"):
        return
    for paper in sorted(papers, key=lambda p: p.get("year") or 0, reverse=True):
        for author, place in (paper.get("affiliations") or {}).items():
            if not is_author(author, person["name"]):
                continue
            email, quality = pick_email(person["name"], EMAIL_RE.findall(place or ""))
            if quality in ("exact", "initials", "partial") and _is_institutional_email(email):
                update_investigator(investigator_id, email=email, email_verified=quality, email_source="pubmed_affiliation")
                return


def _known_leads(paper, people):
    """Ids of known people who are first or last author, from a Toronto address, with a full matching name."""
    ids = set()
    for author in {a for a in (paper["authors"][:1] + paper["authors"][-1:])}:
        words = _plain(author).split()
        if len(words) < 2 or len(re.sub(r"[^a-z]", "", words[0])) < 2:
            continue  # an initial is not enough to tell people apart
        if not re.search(r"Toronto|Mississauga|Scarborough", (paper.get("affiliations") or {}).get(author) or ""):
            continue
        last = re.sub(r"[^a-z]", "", words[-1])
        same = [(inv_id, name_parts(name)[0]) for inv_id, name in people.get(last, [])
                if len(name_parts(name)[0]) > 1 and is_author(author, name)]
        if len({first for _, first in same}) == 1:  # "Dan Lee" and "Daniel Lee" may be two people, so skip those
            ids.update(inv_id for inv_id, _ in same)
    return ids


def find_affiliation_emails(name):
    """Every address printed in the affiliations of this person's recent Toronto papers."""
    first, last = name_parts(name)
    if not first or len(last) < 2:
        return []
    query = f'"{last} {first}*"[Author] AND Toronto[Affiliation]'
    root = ET.fromstring(_get(PUBMED_SEARCH_URL, {"term": query, "retmax": 5, "sort": "pub_date"}))
    pmids = [el.text for el in root.findall(".//IdList/Id") if el.text]
    if not pmids:
        return []
    papers = ET.fromstring(_get(PUBMED_FETCH_URL, {"id": ",".join(pmids)}))
    return [e for a in papers.findall(".//Affiliation") for e in EMAIL_RE.findall(a.text or "")]


def enrich_with_pubmed(batch_size: int = 50) -> int:
    """Look up papers for PIs not checked in the last 30 days. Returns how many got papers."""
    conn = get_connection()
    investigators = conn.execute("""
        SELECT id, name FROM investigators
        WHERE pubmed_checked IS NULL OR pubmed_checked < date('now', '-30 days')
        ORDER BY pubmed_checked IS NOT NULL, score DESC LIMIT ?
    """, (batch_size,)).fetchall()
    conn.close()

    return sum(look_up_papers(inv["id"], inv["name"]) for inv in investigators)


def look_up_papers(investigator_id, name):
    """Fetch and store one person's recent papers. Returns whether any were found."""
    try:
        pubs = find_publications(name)
    except Exception as e:
        logger.warning("PubMed lookup failed for %s: %s", name, e)
        return False
    updates = {"pubmed_checked": date.today().isoformat()}
    if pubs:
        insert_publications(investigator_id, _with_own_address(pubs, name))
        _keep_printed_address(investigator_id, pubs)
        funding = _extract_funding(pubs)
        if funding:
            updates["grant_funding"] = funding
    update_investigator(investigator_id, **updates)
    return bool(pubs)


def _with_own_address(pubs, name):
    """Each paper with the address printed beside this person, which helps tell namesakes apart."""
    return [{**p, "affiliation": next((place for author, place in (p.get("affiliations") or {}).items()
                                       if place and is_author(author, name)), "")} for p in pubs]


def _filter_pubs_by_author(pubs, name):
    """Keep only papers this person is an author of. No author list means no evidence, so drop it."""
    def written_by_them(pub):
        for author in pub["authors"] if isinstance(pub.get("authors"), list) else []:
            if is_author(author, name):
                place = (pub.get("affiliations") or {}).get(author)
                # The search matches any author's address, so check this author's own.
                if place is None or re.search(r"Toronto|Mississauga|Scarborough", place):
                    return True
        return False

    return [p for p in pubs if written_by_them(p)]


def _parse_pubmed_xml(xml_content):
    pubs = []
    root = ET.fromstring(xml_content)

    for article in root.findall(".//PubmedArticle"):
        try:
            title_el = article.find(".//ArticleTitle")
            title = "".join(title_el.itertext()) if title_el is not None else ""

            sections = []
            for el in article.findall(".//Abstract/AbstractText"):
                text = "".join(el.itertext()).strip()
                if text:
                    sections.append(f"{el.get('Label')}: {text}" if el.get("Label") else text)
            abstract = " ".join(sections)

            journal_el = article.find(".//Journal/Title")
            journal = journal_el.text if journal_el is not None else ""

            year_el = article.find(".//PubDate/Year")
            if year_el is None:
                medline_date = article.find(".//PubDate/MedlineDate")
                year = int(medline_date.text[:4]) if medline_date is not None and medline_date.text else 0
            else:
                year = int(year_el.text)
            if year > date.today().year:  # an issue dated ahead: use the day it appeared online
                online = article.findtext(".//ArticleDate/Year")
                year = min(int(online), date.today().year) if online else date.today().year

            pmid_el = article.find(".//PMID")
            pmid = pmid_el.text if pmid_el is not None else ""

            doi = ""
            for id_el in article.findall("./PubmedData/ArticleIdList/ArticleId"):
                if id_el.get("IdType") == "doi":
                    doi = id_el.text or ""
                    break

            authors = []
            affiliations = {}
            for author_el in article.findall(".//Author"):
                last = author_el.find("LastName")
                first = author_el.find("ForeName")
                if last is not None:
                    author_name = last.text or ""
                    if first is not None and first.text:
                        author_name = f"{first.text} {author_name}"
                    if author_name.strip():
                        authors.append(author_name.strip())
                        places = " ".join(a.text or "" for a in author_el.findall(".//Affiliation"))
                        affiliations[author_name.strip()] = places

            mesh_terms = []
            for mesh_el in article.findall(".//MeshHeading/DescriptorName"):
                if mesh_el.text:
                    mesh_terms.append(mesh_el.text)

            author_keywords = []
            for kw_el in article.findall(".//Keyword"):
                if kw_el.text:
                    author_keywords.append(kw_el.text)

            if title:
                pubs.append({
                    "title": title,
                    "abstract": abstract,
                    "journal": journal,
                    "year": year,
                    "pmid": pmid,
                    "doi": doi,
                    "authors": authors,
                    "affiliations": affiliations,
                    "mesh_terms": mesh_terms,
                    "author_keywords": author_keywords,
                })
        except Exception as e:
            logger.debug(f"Failed to parse PubMed article: {e}")

    return pubs


def _extract_funding(pubs):
    funding_sources = []
    for pub in pubs:
        abstract = pub.get("abstract", "")
        for pattern in FUNDING_PATTERNS:
            matches = pattern.findall(abstract)
            for match in matches:
                clean = match.strip().rstrip(".")
                if len(clean) > 5 and clean not in funding_sources:
                    funding_sources.append(clean)
    return funding_sources[:10] if funding_sources else []
