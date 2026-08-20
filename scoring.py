import re
import json
import logging
from datetime import date
from typing import Tuple, List, Dict, Optional
from config import BIO_MATH_KEYWORDS

logger = logging.getLogger(__name__)

KEYWORD_WEIGHTS: Dict[str, float] = {
    "computational biology": 2.0,
    "bioinformatics": 2.0,
    "machine learning": 2.0,
    "deep learning": 2.0,
    "single-cell": 1.8,
    "spatial transcriptomics": 1.8,
    "scRNA-seq": 1.8,
    "RNA-seq": 1.5,
    "ChIP-seq": 1.5,
    "ATAC-seq": 1.5,
    "CRISPR": 1.5,
    "genomics": 1.5,
    "transcriptomics": 1.5,
    "proteomics": 1.5,
    "epigenetics": 1.5,
    "systems biology": 1.5,
    "network biology": 1.5,
    "multi-omics": 1.5,
    "statistical genetics": 1.5,
    "population genetics": 1.5,
    "GWAS": 1.5,
    "eQTL": 1.5,
    "causal inference": 1.5,
    "Bayesian": 1.3,
    "regression": 1.0,
    "classification": 1.0,
    "clustering": 1.0,
    "dimensionality reduction": 1.0,
    "statistics": 1.2,
    "data science": 1.2,
    "python": 1.2,
    "r": 1.2,
    "matlab": 1.0,
    "julia": 1.0,
    "sql": 0.8,
    "linux": 0.8,
    "git": 0.8,
    "cancer": 1.3,
    "neuroscience": 1.3,
    "immunology": 1.3,
    "epidemiology": 1.3,
    "biostatistics": 1.5,
    "survival analysis": 1.3,
    "clinical trials": 1.3,
    "cell culture": 1.0,
    "pcr": 0.8,
    "western blot": 0.8,
    "flow cytometry": 1.0,
    "microscopy": 1.0,
    "animal models": 1.0,
}

DEPARTMENT_TIERS: Dict[int, List[str]] = {
    1: ["computer science", "biostatistics", "bioinformatics", "computational biology",
        "mathematics", "statistics", "data science", "machine learning"],
    2: ["biology", "molecular biology", "genetics", "neuroscience", "pharmacology",
        "physiology", "biochemistry", "cell biology", "developmental biology"],
    3: ["chemistry", "physics", "engineering", " biomedical engineering",
        "public health", "epidemiology", "psychology", "neurology"],
}

SENIORITY_SCORES: Dict[str, int] = {
    "assistant professor": 12,
    "associate professor": 10,
    "professor": 8,
    "full professor": 8,
    "chair": 7,
    "distinguished professor": 6,
    "emeritus": 3,
    "postdoctoral fellow": 4,
    "research scientist": 5,
    "instructor": 6,
    "lecturer": 4,
}


def score_investigator(
    name: str,
    title: Optional[str],
    department: Optional[str],
    keywords_str: str,
    research_summary: str,
    publications: Optional[List[Dict]],
    lab_status: Optional[str] = None,
    h_index: Optional[int] = None,
    email_verified: Optional[str] = None,
    lab_members: Optional[str] = None,
    grant_funding: Optional[str] = None,
) -> Tuple[float, Dict[str, float], str, List[str]]:
    """Score an investigator for relevance to computational biology research.

    Evaluates research fit, title seniority, publication activity, department
    tier, availability, and response likelihood.

    Args:
        name: Investigator's full name.
        title: Academic title (e.g., "Assistant Professor").
        department: Department name.
        keywords_str: Comma-separated research keywords.
        research_summary: Research summary text.
        publications: List of publication dicts.
        lab_status: "accepting", "full", or "unknown".
        h_index: Google Scholar h-index if available.
        email_verified: Email verification status.
        lab_members: JSON string of lab members.
        grant_funding: Grant/funding information.

    Returns:
        Tuple of (score, breakdown_dict, explanation, matched_keywords).
    """
    text = " ".join(filter(None, [
        title or "",
        department or "",
        keywords_str or "",
        research_summary or "",
        " ".join(p.get("title", "") for p in (publications or []) if p.get("title")),
        " ".join(p.get("abstract", "") for p in (publications or []) if p.get("abstract")),
    ])).lower()

    breakdown: Dict[str, float] = {}

    # Research fit
    research_score = 0.0
    matched_keywords: List[str] = []
    for kw in KEYWORD_WEIGHTS:
        if len(kw) > 2 and re.search(r'\b' + re.escape(kw.lower()) + r'\b', text):
            weight = KEYWORD_WEIGHTS[kw]
            research_score += weight * 4
            matched_keywords.append(kw)
    breakdown["research_fit"] = min(40, research_score)

    # Title seniority
    title_score = 0
    title_lower = (title or "").lower()
    for role, score in SENIORITY_SCORES.items():
        if role in title_lower:
            title_score = score
            break
    if not title_score and any(t in title_lower for t in ["professor", "scientist", "investigator", "chair"]):
        title_score = 5
    breakdown["title"] = min(10, title_score)

    # Publication activity
    recent_cutoff = date.today().year - 3
    recent_pubs = [p for p in (publications or []) if (p.get("year") or 0) >= recent_cutoff]
    total_pubs = len(publications or [])
    pub_score = min(15, len(recent_pubs) * 3)
    if total_pubs >= 20:
        pub_score += 2
    elif total_pubs >= 10:
        pub_score += 1
    breakdown["publications"] = min(20, pub_score)

    # Department tier
    dept_lower = (department or "").lower()
    dept_score = 0
    for tier, depts in DEPARTMENT_TIERS.items():
        if any(d in dept_lower for d in depts):
            dept_score = [10, 6, 3][tier - 1]
            break
    breakdown["department"] = dept_score

    # Availability
    avail_score = 5.0
    if lab_status == "accepting":
        avail_score = 15
    elif lab_status == "full":
        avail_score = 0

    if grant_funding:
        avail_score += 3

    if lab_members:
        try:
            members = json.loads(lab_members) if isinstance(lab_members, str) else lab_members
            if isinstance(members, list) and len(members) > 0:
                avail_score += 2
        except Exception:
            pass

    breakdown["availability"] = min(15, avail_score)

    # Response likelihood
    response_score = 5.0
    if h_index and 10 <= h_index <= 40:
        response_score += 4
    elif h_index and h_index > 40:
        response_score += 2

    if email_verified:
        response_score += 3

    if title_score >= 10:
        response_score += 2

    breakdown["response_likelihood"] = min(15, response_score)

    total = sum(breakdown.values())

    # Build explanation
    explanation_parts: List[str] = []
    if matched_keywords:
        explanation_parts.append(f"Research alignment: {', '.join(matched_keywords[:5])}")
    if breakdown["availability"] >= 10:
        explanation_parts.append("Likely accepting students")
    elif breakdown["availability"] <= 2:
        explanation_parts.append("May not have openings")
    if breakdown["response_likelihood"] >= 10:
        explanation_parts.append("High response likelihood")
    if recent_pubs:
        explanation_parts.append(f"{len(recent_pubs)} publications in last 3 years")

    return min(100, total), breakdown, "; ".join(explanation_parts), matched_keywords


def score_investigator_legacy(
    name: str,
    title: Optional[str],
    department: Optional[str],
    keywords_str: str,
    research_summary: str,
    publications: Optional[List[Dict]],
) -> Tuple[float, List[str]]:
    """Legacy scoring function (kept for backward compatibility).

    Uses a simpler keyword-matching approach without weighted scoring.
    """
    text = " ".join(filter(None, [
        title or "", department or "", keywords_str or "", research_summary or "",
        " ".join(p.get("title", "") for p in (publications or []) if p.get("title")),
    ])).lower()

    matched: List[str] = []
    for kw in BIO_MATH_KEYWORDS:
        if len(kw) > 2 and re.search(re.escape(kw.lower()), text):
            matched.append(kw)

    keyword_score = len(matched) / max(len(BIO_MATH_KEYWORDS), 1) * 60

    title_bonus = 0
    if title and any(t in title.lower() for t in ["professor", "scientist", "investigator", "chair"]):
        title_bonus = 5

    recent = sum(1 for p in publications if p.get("year", 0) >= 2022) if publications else 0
    pub_score = min(15, recent * 2)

    dept_lower = (department or "").lower()
    if any(t in dept_lower for t in ["computer", "math", "statistic", "biostatistic", "bioinformatic"]):
        dept_bonus = 10
    elif any(t in dept_lower for t in ["biology", "molecular", "genetic", "neuroscien", "pharmacol"]):
        dept_bonus = 5
    else:
        dept_bonus = 0

    return min(90, keyword_score + title_bonus + pub_score + dept_bonus), matched
