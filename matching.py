import json
import logging
import re
from datetime import date
from dataclasses import dataclass, field
from typing import List, Dict, Optional
from database import get_investigators, get_publications, get_student_profile

logger = logging.getLogger(__name__)


@dataclass
class MatchResult:
    """Result of matching a student profile against a PI."""

    investigator_id: int
    name: str
    title: str
    department: str
    institution: str
    score: float
    breakdown: Dict[str, float]
    explanation: str
    matched_keywords: List[str]
    lab_status: str
    email: str
    profile_url: str
    h_index: Optional[int] = None
    publication_count: int = 0
    recent_publication_count: int = 0
    email_confidence: float = 0.0
    lab_size_score: float = 0.0


def match_student_to_professors(student_profile_id: int, top_n: int = 30) -> List[MatchResult]:
    """Match a student profile against all investigators in the database.

    Scores each PI on research fit, skill match, availability, publication
    activity, response likelihood, and lab size. Returns the top-N matches.

    Args:
        student_profile_id: Database ID of the student profile.
        top_n: Maximum number of matches to return.

    Returns:
        List of MatchResult objects sorted by score descending.
    """
    student = get_student_profile(student_profile_id)
    if not student:
        logger.warning(f"Student profile {student_profile_id} not found")
        return []

    student_interests = json.loads(student.get("research_interests", "[]") or "[]")
    student_skills = json.loads(student.get("skills", "[]") or "[]")
    student_tools = json.loads(student.get("tools", "[]") or "[]")
    all_student_skills = set(s.lower() for s in (student_skills + student_tools))

    investigators = get_investigators()
    matches: List[MatchResult] = []

    for inv in investigators:
        if inv.get("status") in ("rejected", "contacted", "replied", "sending"):
            continue

        pubs = get_publications(inv["id"])
        match = _score_single_match(inv, pubs, student_interests, all_student_skills)
        if match:
            matches.append(match)

    matches.sort(key=lambda m: m.score, reverse=True)
    return matches[:top_n]


def _score_single_match(
    inv: Dict,
    publications: List[Dict],
    student_interests: List[Dict],
    student_skills: set,
) -> Optional[MatchResult]:
    """Score a single investigator against the student profile.

    Args:
        inv: Investigator database record.
        publications: List of investigator's publications.
        student_interests: List of student research interests.
        student_skills: Set of student skills (lowercase).

    Returns:
        MatchResult if score >= 10, None otherwise.
    """
    breakdown: Dict[str, float] = {}

    # Research fit scoring
    research_score = 0.0
    matched_keywords: List[str] = []
    inv_topics: List[str] = []
    if inv.get("research_topics"):
        try:
            inv_topics = json.loads(inv["research_topics"]) if isinstance(inv["research_topics"], str) else inv["research_topics"]
        except Exception:
            pass

    inv_keywords = (inv.get("keywords") or "").lower()
    inv_summary = (inv.get("research_summary") or "").lower()
    inv_text = inv_keywords + " " + inv_summary

    for interest in student_interests:
        topic = interest.get("topic", "").lower()
        confidence = interest.get("confidence", 0.5)

        if topic in inv_text:
            research_score += 15 * confidence
            matched_keywords.append(topic)

        for inv_topic in inv_topics:
            if isinstance(inv_topic, str) and topic in inv_topic.lower():
                research_score += 10 * confidence
                if topic not in matched_keywords:
                    matched_keywords.append(topic)

    for pub in publications[:10]:
        pub_title = (pub.get("title") or "").lower()
        pub_abstract = (pub.get("abstract") or "").lower()
        for interest in student_interests:
            topic = interest.get("topic", "").lower()
            if topic in pub_title or topic in pub_abstract:
                research_score += 5 * interest.get("confidence", 0.5)
                if topic not in matched_keywords:
                    matched_keywords.append(topic)

    breakdown["research_fit"] = min(35, research_score)

    # Skill match scoring
    skill_score = 0.0
    skills_already_matched: set = set()
    inv_text_all = inv_text + " " + " ".join(
        p.get("title", "") for p in publications if p.get("title")
    ).lower()

    skill_keywords = {
        "python": ["python", "django", "flask", "pandas", "numpy", "scipy"],
        "r": ["r programming", "bioconductor", "ggplot", "tidyverse"],
        "machine learning": ["machine learning", "deep learning", "neural network", "pytorch", "tensorflow"],
        "statistics": ["statistical", "regression", "bayesian", "hypothesis testing"],
        "bioinformatics": ["bioinformatics", "genomics", "sequence analysis", "alignment"],
        "cell culture": ["cell culture", "cell line", "in vitro"],
        "pcr": ["pcr", "qpcr", "rt-pcr"],
        "flow cytometry": ["flow cytometry", "facs"],
        "microscopy": ["microscopy", "confocal", "imaging"],
    }

    for skill in student_skills:
        if skill.lower() in skills_already_matched:
            continue
        skill_lower = skill.lower()
        matched_this_skill = False
        for category, keywords in skill_keywords.items():
            if skill_lower == category or skill_lower in keywords:
                if any(re.search(r'\b' + re.escape(kw) + r'\b', inv_text_all) for kw in keywords):
                    skill_score += 5
                    matched_this_skill = True
                    skills_already_matched.add(skill_lower)
                    break
        if not matched_this_skill:
            if re.search(r'\b' + re.escape(skill_lower) + r'\b', inv_text_all):
                skill_score += 2
                skills_already_matched.add(skill_lower)

    breakdown["skill_match"] = min(20, skill_score)

    # Publication scoring
    recent_cutoff = date.today().year - 3
    recent_pubs = [p for p in publications if (p.get("year") or 0) >= recent_cutoff]
    total_pubs = len(publications)
    pub_score = min(15, len(recent_pubs) * 3)
    if total_pubs >= 20:
        pub_score += 3
    elif total_pubs >= 10:
        pub_score += 1
    breakdown["publications"] = min(20, pub_score)

    # Availability scoring
    avail_score = 5.0
    lab_status = inv.get("lab_status", "unknown")
    if lab_status == "accepting":
        avail_score = 20
    elif lab_status == "full":
        avail_score = 0

    if inv.get("grant_funding"):
        avail_score += 3

    if inv.get("lab_members"):
        try:
            members = json.loads(inv["lab_members"]) if isinstance(inv["lab_members"], str) else inv["lab_members"]
            if isinstance(members, list) and len(members) > 0:
                avail_score += 2
        except Exception:
            pass

    breakdown["availability"] = min(25, avail_score)

    # Response likelihood scoring
    response_score = 5.0
    if inv.get("h_index") and 10 <= inv["h_index"] <= 40:
        response_score += 3
    elif inv.get("h_index") and inv["h_index"] > 40:
        response_score += 1

    if inv.get("email_verified"):
        response_score += 2

    title_lower = (inv.get("title") or "").lower()
    if any(t in title_lower for t in ["assistant professor", "associate professor"]):
        response_score += 2

    breakdown["response_likelihood"] = min(10, response_score)

    # Lab size scoring
    lab_size_score = _score_lab_size(inv.get("lab_members"))
    breakdown["lab_size"] = lab_size_score

    # Normalize to 0-100
    total_raw = sum(breakdown.values())
    max_raw = 35 + 20 + 25 + 10 + 20 + 10
    total = (total_raw / max_raw) * 100 if max_raw > 0 else total_raw

    if total < 10:
        return None

    explanation = _generate_explanation(inv, matched_keywords, breakdown, publications)

    return MatchResult(
        investigator_id=inv["id"],
        name=inv["name"],
        title=inv.get("title", ""),
        department=inv.get("department", ""),
        institution=inv.get("institution_name", ""),
        score=round(min(100, total), 1),
        breakdown=breakdown,
        explanation=explanation,
        matched_keywords=matched_keywords,
        lab_status=lab_status,
        email=inv.get("email", ""),
        profile_url=inv.get("profile_url", ""),
        h_index=inv.get("h_index"),
        publication_count=len(publications),
        recent_publication_count=sum(1 for p in publications if (p.get("year") or 0) >= date.today().year - 3),
        lab_size_score=lab_size_score,
    )


def _score_lab_size(lab_members: Optional[str]) -> float:
    """Score based on lab size — smaller labs reply more to undergrads.

    Args:
        lab_members: JSON string of lab members list.

    Returns:
        Score from 0-10.
    """
    if not lab_members:
        return 5
    try:
        members = json.loads(lab_members) if isinstance(lab_members, str) else lab_members
        if not isinstance(members, list):
            return 5
        member_count = len([m for m in members if isinstance(m, dict) and m.get("name")])
    except Exception:
        return 5

    if member_count <= 2:
        return 10
    if member_count <= 6:
        return 7
    if member_count <= 12:
        return 4
    return 2


def _generate_explanation(
    inv: Dict,
    matched_keywords: List[str],
    breakdown: Dict[str, float],
    publications: List[Dict],
) -> str:
    """Generate a human-readable explanation of the match score.

    Args:
        inv: Investigator database record.
        matched_keywords: List of keywords that matched.
        breakdown: Score breakdown dict.
        publications: List of investigator's publications.

    Returns:
        Semicolon-separated explanation string.
    """
    parts: List[str] = []

    if matched_keywords:
        parts.append(f"Research alignment: {', '.join(matched_keywords[:3])}")

    if breakdown["availability"] >= 10:
        parts.append("Likely accepting students")
    elif breakdown["availability"] <= 2:
        parts.append("May not have openings")

    if breakdown["response_likelihood"] >= 10:
        parts.append("High response likelihood")
    elif breakdown["response_likelihood"] >= 7:
        parts.append("Moderate response likelihood")

    recent_pubs = [p for p in publications if (p.get("year") or 0) >= date.today().year - 3]
    if recent_pubs:
        parts.append(f"{len(recent_pubs)} recent publications")

    if inv.get("h_index"):
        parts.append(f"h-index: {inv['h_index']}")

    if breakdown["skill_match"] >= 15:
        parts.append("Strong skill match")
    elif breakdown["skill_match"] >= 8:
        parts.append("Good skill overlap")

    return "; ".join(parts) if parts else "General match"
