from database import init_db, get_or_create_institution, insert_investigator, insert_publications, init_pipeline_status, get_connection
from scoring import score_investigator

def run_discovery(progress_callback=None):
    init_db()

    steps = [
        ("department", "Scraping department pages (research-stream only)..."),
        ("profiles", "Enriching profiles with research keywords..."),
        ("email_verify", "Verifying emails against profile pages..."),
        ("lab_check", "Scanning lab websites for student availability..."),
        ("usra", "Importing USRA supervisors..."),
        ("hospital", "Finding hospital program contacts..."),
        ("pubmed", "Enriching with PubMed publications..."),
    ]
    total_steps = len(steps)

    results = {}
    for i, (phase, msg) in enumerate(steps):
        if progress_callback:
            progress_callback(msg, i / total_steps)

        try:
            if phase == "department":
                count = _run_department_scrapers()
            elif phase == "profiles":
                from scraper.profiles import enrich_profiles
                count = enrich_profiles()
            elif phase == "email_verify":
                from scraper.email_verifier import verify_emails
                stats = verify_emails(batch_size=200)
                count = stats.get("checked", 0)
            elif phase == "lab_check":
                from scraper.lab_checker import check_lab_sites
                count = check_lab_sites()
            elif phase == "usra":
                from scraper.usra import import_usra_supervisors
                count = import_usra_supervisors()
            elif phase == "hospital":
                from scraper.hospital_programs import scrape_hospital_programs
                count = scrape_hospital_programs()
            elif phase == "pubmed":
                from scraper.pubmed import enrich_with_pubmed
                count = enrich_with_pubmed()
            else:
                count = 0
            results[phase] = count
        except Exception as e:
            if progress_callback:
                progress_callback(f"{msg} failed: {e}", (i + 1) / total_steps)
            results[phase] = 0

    if progress_callback:
        progress_callback("Discovery complete!", 1.0)

    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT COUNT(*) as cnt FROM investigators")
    total = cursor.fetchone()["cnt"]
    conn.close()
    return total


def _run_department_scrapers():
    from scraper.utsc import scrape_utsc
    from scraper.utm import scrape_utm
    from scraper.stgeorge import scrape_stgeorge
    from scraper.hospitals import scrape_hospitals

    total = 0
    for scraper_func, inst_name in [
        (scrape_utsc, "UTSC"),
        (scrape_utm, "UTM"),
        (scrape_stgeorge, "UofT St. George"),
        (scrape_hospitals, "Hospitals"),
    ]:
        try:
            raw = scraper_func()
        except Exception:
            continue

        inst_type = "hospital" if inst_name == "Hospitals" else f"uoft_{inst_name.lower().replace(' ', '_')}"
        inst_id = get_or_create_institution(inst_name, inst_type)

        for inv_data in raw:
            inv_data["institution_id"] = inst_id
            pubs = inv_data.pop("publications", [])
            score, _ = score_investigator(
                inv_data["name"], inv_data.get("title"),
                inv_data.get("department"), inv_data.get("keywords", ""),
                inv_data.get("research_summary", ""), pubs
            )
            inv_data["score"] = score
            inv_id = insert_investigator(inv_data)
            if pubs:
                insert_publications(inv_id, pubs)
            init_pipeline_status(inv_id)
            total += 1

    return total
