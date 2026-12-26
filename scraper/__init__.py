import logging
from typing import Dict

from database import init_db, get_or_create_institution, insert_investigator, insert_publications, init_pipeline_status, get_connection
from scoring import score_investigator
from scraper.base import match_email_to_name, normalize_name
from scraper.playwright_base import is_research_stream

logger = logging.getLogger(__name__)


def run_discovery(progress_callback=None) -> int:
    """Run the full PI discovery pipeline.

    Pipeline steps:
    1. Scrape department pages (research-stream only)
    2. Import USRA supervisors and hospital programs
    3. Find who publishes on the student's interests, and rank everyone by fit
    4. For the best fits first: read profiles, papers, email addresses and lab sites

    Args:
        progress_callback: Optional callable(msg: str, progress: float) for UI updates.

    Returns:
        Total number of investigators in the database after discovery.
    """
    init_db()

    steps = [
        ("department", "Reading department and hospital directories"),
        ("usra", "Adding USRA supervisors"),
        ("hospital", "Finding hospital student programs"),
        ("interests", "Finding who publishes on your interests"),
        ("profiles", "Reading profile pages, best matches first"),
        ("pubmed", "Reading recent papers, best matches first"),
        ("email_verify", "Checking email addresses"),
        ("emails", "Looking for missing email addresses"),
        ("lab_check", "Checking lab websites for openings"),
        ("ranking", "Ranking everyone by fit"),
    ]
    total_steps = len(steps)

    results: Dict[str, int] = {}
    for i, (phase, msg) in enumerate(steps):
        if progress_callback:
            progress_callback(msg, i / total_steps)

        try:
            if phase == "department":
                count = _run_department_scrapers()
            elif phase == "profiles":
                from scraper.profiles import enrich_profiles
                count = enrich_profiles()
            elif phase == "interests":
                from matching import study_interests
                count = study_interests()
            elif phase == "ranking":
                from matching import rescore_investigators
                count = rescore_investigators()
            elif phase == "emails":
                from email_discovery import EmailDiscovery
                count = EmailDiscovery().run_batch(limit=60)["found"]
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
            logger.info(f"Discovery phase '{phase}' completed: {count} items")
        except Exception as e:
            logger.error(f"Discovery phase '{phase}' failed: {e}")
            if progress_callback:
                progress_callback(f"{msg} failed: {e}", (i + 1) / total_steps)
            results[phase] = 0

    from outlook_import import apply_already_emailed
    apply_already_emailed()
    if progress_callback:
        progress_callback("Finished", 1.0)

    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT COUNT(*) as cnt FROM investigators")
    total = cursor.fetchone()["cnt"]
    conn.close()
    return total


def _run_department_scrapers() -> int:
    """Run all department scrapers and insert results into the database.

    Returns:
        Number of investigators inserted.
    """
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
        except Exception as e:
            logger.error(f"Scraper for {inst_name} failed: {e}")
            continue

        inst_type = "hospital" if inst_name == "Hospitals" else f"uoft_{inst_name.lower().replace(' ', '_')}"
        inst_id = get_or_create_institution(inst_name, inst_type)

        for inv_data in raw:
            try:
                inv_data["institution_id"] = inst_id
                inv_data["name"] = normalize_name(inv_data.get("name"))
                if not inv_data["name"] or not is_research_stream(inv_data.get("title") or ""):
                    continue
                if inv_data.get("email"):
                    inv_data["email_verified"] = match_email_to_name(inv_data["name"], inv_data["email"])
                pubs = inv_data.pop("publications", [])
                score, _, _, _ = score_investigator(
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
            except Exception as e:
                logger.warning(f"Failed to insert investigator {inv_data.get('name', '?')}: {e}")
                continue

    logger.info(f"Department scrapers completed: {total} investigators inserted")
    return total
