import re
import time
import logging
import xml.etree.ElementTree as ET
import requests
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


def enrich_with_pubmed(batch_size: int = 50) -> int:
    """Enrich investigators with PubMed publications.

    Queries PubMed for each investigator's publications, filters by author
    name, and inserts matching publications into the database.

    Args:
        batch_size: Maximum number of investigators to process.

    Returns:
        Number of investigators successfully enriched.
    """
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT i.id, i.name, i.department
        FROM investigators i
        WHERE i.id NOT IN (SELECT investigator_id FROM publications)
        AND i.email IS NOT NULL AND length(i.email) > 3
        ORDER BY i.score DESC
        LIMIT ?
    """, (batch_size,))
    investigators = cursor.fetchall()
    conn.close()

    enriched = 0
    for inv in investigators:
        name = inv["name"]
        inv_id = inv["id"]

        if not name or len(name.split()) < 2:
            continue

        parts = name.split()
        last_name = parts[-1]
        first_name = parts[0] if len(parts) > 1 else ""

        if not first_name:
            continue

        query = f'{last_name} {first_name}[Author]'

        params = {
            "db": "pubmed",
            "term": query,
            "retmax": 10,
        }

        try:
            time.sleep(REQUEST_DELAY)
            resp = requests.get(PUBMED_SEARCH_URL, params={**params, "retmode": "xml"}, timeout=10)
            resp.raise_for_status()
            root = ET.fromstring(resp.content)
            id_list = root.findall(".//Id")
            pmids = [id_el.text for id_el in id_list if id_el.text]

            if pmids:
                time.sleep(REQUEST_DELAY)
                fetch_resp = requests.get(
                    PUBMED_FETCH_URL,
                    params={"db": "pubmed", "id": ",".join(pmids), "retmode": "xml"},
                    timeout=10,
                )
                fetch_resp.raise_for_status()
                pubs = _parse_pubmed_xml(fetch_resp.content)

                filtered_pubs = _filter_pubs_by_author(pubs, first_name, last_name)

                if filtered_pubs:
                    insert_publications(inv_id, filtered_pubs)
                    enriched += 1

                    funding = _extract_funding(filtered_pubs)
                    if funding:
                        from database import update_investigator
                        update_investigator(inv_id, grant_funding=funding)
        except requests.Timeout:
            logger.warning(f"PubMed timeout for {name}")
        except requests.HTTPError as e:
            status = e.response.status_code if e.response is not None else None
            if status == 429:
                logger.warning(f"PubMed rate limited, waiting 5s")
                time.sleep(5)
            else:
                logger.warning(f"PubMed HTTP error for {name}: {e}")
        except Exception as e:
            logger.warning(f"PubMed enrichment failed for {name}: {e}")

    return enriched


def _filter_pubs_by_author(pubs, first_name, last_name):
    """Filter publications to only those where the author is listed.

    Uses exact name matching (word-boundary aware) with position preference
    for first/last/corresponding author positions.
    """
    filtered = []
    last_lower = last_name.lower().strip()
    first_lower = first_name.lower().strip()

    for pub in pubs:
        authors_raw = pub.get("authors", "")
        if not authors_raw:
            filtered.append(pub)
            continue

        if isinstance(authors_raw, list):
            author_list = [a.strip() for a in authors_raw if a.strip()]
        else:
            author_list = [a.strip() for a in str(authors_raw).split(",") if a.strip()]

        if not author_list:
            filtered.append(pub)
            continue

        target_variants = _build_name_variants(first_lower, last_lower)

        matched = False
        matched_position = -1

        for idx, author in enumerate(author_list):
            author_lower = author.lower()
            for variant in target_variants:
                if variant in author_lower:
                    matched = True
                    matched_position = idx
                    break
            if matched:
                break

        if matched:
            pub["_author_match_position"] = matched_position
            filtered.append(pub)

    filtered.sort(key=lambda p: p.get("_author_match_position", 99))
    for pub in filtered:
        pub.pop("_author_match_position", None)

    return filtered


def _build_name_variants(first_lower, last_lower):
    """Build all reasonable name variants for matching."""
    variants = set()
    variants.add(f"{first_lower} {last_lower}")
    variants.add(f"{last_lower}, {first_lower}")
    variants.add(f"{first_lower[0]} {last_lower}" if first_lower else "")
    variants.add(f"{first_lower} {last_lower[0]}" if last_lower else "")
    variants.add(f"{last_lower}" if last_lower else "")
    variants.add(f"{first_lower}" if first_lower else "")
    if len(first_lower) > 1:
        variants.add(f"{first_lower[:len(first_lower)//2+1]} {last_lower}")
    if len(last_lower) > 1:
        variants.add(f"{first_lower} {last_lower[:len(last_lower)//2+1]}")
    variants.discard("")
    return variants


def _parse_pubmed_xml(xml_content):
    pubs = []
    root = ET.fromstring(xml_content)

    for article in root.findall(".//PubmedArticle"):
        try:
            title_el = article.find(".//ArticleTitle")
            title = "".join(title_el.itertext()) if title_el is not None else ""

            abstract_el = article.find(".//AbstractText")
            abstract = ""
            if abstract_el is not None:
                abstract_parts = []
                for child in abstract_el:
                    if child.tag == "AbstractText":
                        label = child.get("Label", "")
                        text = "".join(child.itertext())
                        if label:
                            abstract_parts.append(f"{label}: {text}")
                        else:
                            abstract_parts.append(text)
                if not abstract_parts:
                    abstract = "".join(abstract_el.itertext())
                else:
                    abstract = " ".join(abstract_parts)

            if not abstract:
                abstract_text_el = article.find(".//Abstract/AbstractText")
                if abstract_text_el is not None:
                    abstract = "".join(abstract_text_el.itertext())

            journal_el = article.find(".//Journal/Title")
            journal = journal_el.text if journal_el is not None else ""

            year_el = article.find(".//PubDate/Year")
            if year_el is None:
                medline_date = article.find(".//PubDate/MedlineDate")
                year = int(medline_date.text[:4]) if medline_date is not None and medline_date.text else 0
            else:
                year = int(year_el.text)

            pmid_el = article.find(".//PMID")
            pmid = pmid_el.text if pmid_el is not None else ""

            doi = ""
            for id_el in article.findall(".//ArticleId"):
                if id_el.get("IdType") == "doi":
                    doi = id_el.text or ""
                    break

            authors = []
            for author_el in article.findall(".//Author"):
                last = author_el.find("LastName")
                first = author_el.find("ForeName")
                if last is not None:
                    author_name = last.text or ""
                    if first is not None and first.text:
                        author_name = f"{first.text} {author_name}"
                    if author_name.strip():
                        authors.append(author_name.strip())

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


def enrich_publications_with_citations(batch_size=50):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT DISTINCT investigator_id
        FROM publications
        WHERE citation_count IS NULL
        LIMIT ?
    """, (batch_size,))
    inv_ids = [row["investigator_id"] for row in cursor.fetchall()]
    conn.close()

    for inv_id in inv_ids:
        pubs = _get_publications_for_citation_lookup(inv_id)
        for pub in pubs:
            if pub.get("doi"):
                citations = _lookup_citation_count(pub["doi"])
                if citations is not None:
                    _update_citation_count(pub["id"], citations)

    return len(inv_ids)


def _get_publications_for_citation_lookup(investigator_id):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT id, doi FROM publications
        WHERE investigator_id = ? AND doi IS NOT NULL AND doi != ''
    """, (investigator_id,))
    rows = cursor.fetchall()
    conn.close()
    return [dict(r) for r in rows]


def _lookup_citation_count(doi):
    try:
        url = f"https://api.semanticscholar.org/graph/v1/paper/DOI:{doi}?fields=citationCount"
        time.sleep(0.5)
        resp = requests.get(url, timeout=10)
        if resp.status_code == 200:
            data = resp.json()
            return data.get("citationCount")
    except Exception:
        pass
    return None


def _update_citation_count(pub_id, citation_count):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("UPDATE publications SET citation_count = ? WHERE id = ?", (citation_count, pub_id))
    conn.commit()
    conn.close()


def enrich_with_pubmed_burst(batch_size=200, delay_seconds=1.5):
    """Large enrichment pass with configurable rate limiting.

    Args:
        batch_size: Number of PIs to process (default 200)
        delay_seconds: Delay between API calls (default 1.5s without API key)
    """
    from config import _config

    api_key = _config.get("ncbi_api_key", "")
    requests_per_second = _config.get("pubmed_requests_per_second", 3)

    if api_key:
        delay_seconds = max(0.1, 1.0 / requests_per_second)
    else:
        delay_seconds = max(delay_seconds, 1.0 / min(requests_per_second, 3))

    logger.info(f"Starting PubMed burst enrichment: batch_size={batch_size}, delay={delay_seconds:.2f}s, api_key={'yes' if api_key else 'no'}")

    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT i.id, i.name, i.department
        FROM investigators i
        WHERE i.id NOT IN (SELECT investigator_id FROM publications)
        ORDER BY i.score DESC
        LIMIT ?
    """, (batch_size,))
    investigators = cursor.fetchall()
    conn.close()

    enriched = 0
    for i, inv in enumerate(investigators):
        name = inv["name"]
        inv_id = inv["id"]

        if not name or len(name.split()) < 2:
            continue

        parts = name.split()
        last_name = parts[-1]
        first_name = parts[0] if len(parts) > 1 else ""

        if not first_name:
            continue

        query = f'{last_name} {first_name}[Author]'

        params = {
            "db": "pubmed",
            "term": query,
            "retmax": 10,
        }
        if api_key:
            params["api_key"] = api_key

        try:
            time.sleep(delay_seconds)
            resp = requests.get(PUBMED_SEARCH_URL, params={**params, "retmode": "xml"}, timeout=10)
            resp.raise_for_status()
            root = ET.fromstring(resp.content)
            id_list = root.findall(".//Id")
            pmids = [id_el.text for id_el in id_list if id_el.text]

            if pmids:
                time.sleep(delay_seconds)
                fetch_params = {"db": "pubmed", "id": ",".join(pmids), "retmode": "xml"}
                if api_key:
                    fetch_params["api_key"] = api_key
                fetch_resp = requests.get(PUBMED_FETCH_URL, params=fetch_params, timeout=10)
                fetch_resp.raise_for_status()
                pubs = _parse_pubmed_xml(fetch_resp.content)
                filtered_pubs = _filter_pubs_by_author(pubs, first_name, last_name)

                if filtered_pubs:
                    insert_publications(inv_id, filtered_pubs)
                    enriched += 1

                    funding = _extract_funding(filtered_pubs)
                    if funding:
                        update_investigator(inv_id, grant_funding=funding)

            if (i + 1) % 50 == 0:
                logger.info(f"Burst progress: {i + 1}/{len(investigators)} checked, {enriched} enriched")

        except Exception as e:
            logger.warning(f"PubMed burst failed for {name}: {e}")

    logger.info(f"PubMed burst complete: {enriched}/{len(investigators)} enriched")
    return enriched
