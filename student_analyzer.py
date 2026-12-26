import os
import re
import json
import logging

logger = logging.getLogger(__name__)

RESEARCH_AREA_KEYWORDS = {
    "computational biology": ["bioinformatics", "computational", "algorithm", "pipeline", "workflow"],
    "genomics": ["genome", "genomic", "DNA", "RNA", "sequencing", "variant", "mutation"],
    "transcriptomics": ["transcriptome", "RNA-seq", "expression", "gene expression", "single-cell"],
    "epigenetics": ["epigenetic", "methylation", "chromatin", "histone", "acetylation"],
    "machine learning": ["machine learning", "deep learning", "neural network", "classification", "prediction"],
    "statistics": ["statistical", "regression", "bayesian", "hypothesis", "inference", "p-value"],
    "cancer biology": ["cancer", "tumor", "oncology", "carcinoma", "metastasis", "chemotherapy"],
    "neuroscience": ["neural", "brain", "neuron", "cognitive", "neurodegenerat", "synapse"],
    "immunology": ["immune", "immunolog", "antibody", "antigen", "T cell", "B cell", "cytokine"],
    "cell biology": ["cell", "membrane", "organelle", "mitosis", "apoptosis", "signaling"],
    "microbiology": ["microb", "bacteria", "virus", "fungal", "pathogen", "antibiotic"],
    "epidemiology": ["epidemiol", "cohort", "prevalence", "incidence", "risk factor", "population health"],
}

COURSE_CATEGORIES = {
    "computational": ["python", "programming", "computer", "algorithm", "data structure", "software", "machine learning", "data science"],
    "statistics": ["statistics", "biostatistics", "probability", "regression", "inference", "statistical"],
    "biology": ["biology", "biochemistry", "molecular", "cell biology", "genetics", "genomics", "physiology"],
    "mathematics": ["calculus", "linear algebra", "algebra", "mathematics", "differential", "discrete"],
    "chemistry": ["chemistry", "organic chemistry", "biochemistry", "analytical chemistry"],
    "research methods": ["research methods", "scientific writing", "laboratory", "experimental design"],
}


def analyze_resume(resume_path):
    if not os.path.isfile(resume_path):
        return {"error": f"Resume not found at {resume_path}"}

    try:
        import pdfplumber
        with pdfplumber.open(resume_path) as pdf:
            text = "\n".join(page.extract_text() or "" for page in pdf.pages)
    except ImportError:
        return {"error": "pdfplumber not installed"}
    except Exception as e:
        return {"error": f"Failed to read resume: {e}"}

    if not text.strip():
        return {"error": "Could not extract text from resume"}

    skills = _extract_skills_from_text(text)
    projects = _extract_projects_from_text(text)
    experience = _extract_experience_from_text(text)

    return {
        "skills": skills,
        "projects": projects,
        "experience": experience,
        "raw_text": text[:3000],
    }


def analyze_transcript(transcript_path):
    if not os.path.isfile(transcript_path):
        return {"error": f"Transcript not found at {transcript_path}"}

    try:
        import pdfplumber
        with pdfplumber.open(transcript_path) as pdf:
            text = "\n".join(page.extract_text() or "" for page in pdf.pages)
    except ImportError:
        return {"error": "pdfplumber not installed"}
    except Exception as e:
        return {"error": f"Failed to read transcript: {e}"}

    if not text.strip():
        return {"error": "Could not extract text from transcript"}

    courses = _extract_courses_from_text(text)
    gpa = _calculate_gpa(courses)
    top_courses = _get_top_research_courses(courses)
    grade_trend = _analyze_grade_trend(courses)

    return {
        "courses": courses,
        "gpa": gpa,
        "top_courses": top_courses,
        "grade_trend": grade_trend,
        "raw_text": text[:3000],
    }


def generate_student_profile(resume_data, transcript_data, student_name=""):
    skills = resume_data.get("skills", [])
    tools = [s for s in skills if s.lower() in _TECHNICAL_TOOLS]

    top_courses = transcript_data.get("top_courses", [])
    gpa = transcript_data.get("gpa")
    grade_trend = transcript_data.get("grade_trend")

    research_interests = _infer_research_interests(skills, top_courses, resume_data.get("projects", []))

    narrative = _generate_narrative(student_name, skills, top_courses, research_interests, gpa)

    return {
        "name": student_name,
        "skills": json.dumps(skills),
        "tools": json.dumps(tools),
        "projects": json.dumps(resume_data.get("projects", [])),
        "experience": json.dumps(resume_data.get("experience", [])),
        "gpa": gpa,
        "top_courses": json.dumps(top_courses),
        "grade_trend": grade_trend,
        "research_interests": json.dumps(research_interests),
        "student_narrative": narrative,
    }


def _extract_skills_from_text(text):
    programming = ["python", "r", "matlab", "java", "javascript", "c++", "sql", "julia", "perl", "scala", "rust"]
    tools = ["git", "linux", "docker", "github", "latex", "word", "excel", "powerpoint", "tableau",
             "spss", "sas", "stata", "graphpad", "imagej", "fiji", "flowjo", "seurat", "scanpy",
             "cellranger", "bwa", "samtools", "gatk", "fastqc", "multiqc", "snakemake", "nextflow"]
    lab = ["pcr", "qpcr", "western blot", "elisa", "flow cytometry", "cell culture", "microscopy",
           "confocal", "facs", "immunofluorescence", "immunohistochemistry", "crispr", "cas9",
           "rna extraction", "dna extraction", "protein purification", "chromatography", "spectroscopy"]
    methods = ["machine learning", "deep learning", "statistical analysis", "data analysis",
               "bioinformatics", "genomics", "transcriptomics", "proteomics", "epigenomics"]

    text_lower = text.lower()
    found = []
    for kw in programming + tools + lab + methods:
        if kw == "r":  # a lone capital R, not R&D or an initial
            hit = re.search(r"(?<![\w&.])R(?![\w&.'])", text)
        else:
            hit = re.search(rf"(?<!\w){re.escape(kw)}(?!\w)", text_lower)
        if hit and kw not in found:
            found.append(kw)
    return found


def _extract_projects_from_text(text):
    projects = []
    lines = text.split("\n")
    for i, line in enumerate(lines):
        line = line.strip()
        if any(kw in line.lower() for kw in ["project", "developed", "built", "created", "implemented", "designed"]):
            context = " ".join(lines[max(0, i):min(len(lines), i + 3)])
            projects.append({"name": line[:100], "description": context[:300]})
    return projects[:5]


def _extract_experience_from_text(text):
    experience = []
    lines = text.split("\n")
    for i, line in enumerate(lines):
        line = line.strip()
        if any(kw in line.lower() for kw in ["research assistant", "lab assistant", "intern", "volunteer", "ta "]):
            context = " ".join(lines[max(0, i):min(len(lines), i + 3)])
            experience.append({"role": line[:100], "description": context[:300]})
    return experience[:5]


def _extract_courses_from_text(text):
    courses = []
    lines = text.split("\n")
    for line in lines:
        line = line.strip()
        grade_match = re.search(r'(?<!\S)([A-F][+-]?)\s*$', line)
        if grade_match:
            course_name = line[:grade_match.start()].strip()
            grade = grade_match.group(1)
            if course_name and len(course_name) > 3:
                courses.append({"course": course_name, "grade": grade})
    return courses


def _calculate_gpa(courses):
    grade_points = {
        "A+": 4.0, "A": 4.0, "A-": 3.7,
        "B+": 3.3, "B": 3.0, "B-": 2.7,
        "C+": 2.3, "C": 2.0, "C-": 1.7,
        "D+": 1.3, "D": 1.0, "F": 0.0,
    }
    total = 0
    count = 0
    for course in courses:
        grade = course.get("grade", "")
        if grade in grade_points:
            total += grade_points[grade]
            count += 1
    return round(total / count, 2) if count > 0 else None


def _get_top_research_courses(courses):
    research_relevant = []
    for course in courses:
        name = course.get("course", "").lower()
        grade = course.get("grade", "")
        grade_points = {"A+": 4.0, "A": 4.0, "A-": 3.7, "B+": 3.3, "B": 3.0}
        gp = grade_points.get(grade, 0)

        for category, keywords in COURSE_CATEGORIES.items():
            if any(kw in name for kw in keywords):
                research_relevant.append({
                    "course": course["course"],
                    "grade": grade,
                    "category": category,
                    "grade_points": gp,
                })
                break

    research_relevant.sort(key=lambda x: x["grade_points"], reverse=True)
    return research_relevant[:5]


def _analyze_grade_trend(courses):
    if len(courses) < 4:
        return "insufficient_data"

    grade_points = {
        "A+": 4.0, "A": 4.0, "A-": 3.7,
        "B+": 3.3, "B": 3.0, "B-": 2.7,
        "C+": 2.3, "C": 2.0, "C-": 1.7,
    }

    gps = []
    for course in courses:
        gp = grade_points.get(course.get("grade", ""), 0)
        if gp > 0:
            gps.append(gp)

    if len(gps) < 4:
        return "insufficient_data"

    mid = len(gps) // 2
    first_half = sum(gps[:mid]) / mid
    second_half = sum(gps[mid:]) / (len(gps) - mid)

    diff = second_half - first_half
    if diff > 0.3:
        return "improving"
    elif diff < -0.3:
        return "declining"
    else:
        return "stable"


def _infer_research_interests(skills, top_courses, projects):
    interests = []
    evidence = []

    for skill in skills:
        for area, keywords in RESEARCH_AREA_KEYWORDS.items():
            if any(kw.lower() in skill.lower() for kw in keywords):
                if area not in interests:
                    interests.append(area)
                    evidence.append(f"skill: {skill}")

    for course in top_courses:
        course_name = course.get("course", "").lower()
        for area, keywords in RESEARCH_AREA_KEYWORDS.items():
            if any(kw.lower() in course_name for kw in keywords):
                if area not in interests:
                    interests.append(area)
                    evidence.append(f"course: {course['course']}")

    for project in projects:
        proj_text = (project.get("name", "") + " " + project.get("description", "")).lower()
        for area, keywords in RESEARCH_AREA_KEYWORDS.items():
            if any(kw.lower() in proj_text for kw in keywords):
                if area not in interests:
                    interests.append(area)
                    evidence.append(f"project: {project['name'][:50]}")

    result = []
    for i, area in enumerate(interests[:5]):
        result.append({
            "topic": area,
            "confidence": max(0.5, 1.0 - i * 0.15),
            "evidence": evidence[i] if i < len(evidence) else "",
        })
    return result


def _generate_narrative(name, skills, top_courses, research_interests, gpa):
    parts = []

    if name:
        parts.append(f"{name} is a student")

    if top_courses:
        course_names = [c["course"] for c in top_courses[:3]]
        parts.append(f"with strong coursework in {', '.join(course_names)}")

    if skills:
        tech_skills = [s for s in skills if s.lower() in _PROGRAMMING_LANGUAGES or s.lower() in _TECHNICAL_TOOLS]
        if tech_skills:
            parts.append(f"and technical skills including {', '.join(tech_skills[:4])}")

    if research_interests:
        areas = [r["topic"] for r in research_interests[:2]]
        parts.append(f"with interests in {', '.join(areas)}")

    if gpa:
        parts.append(f"(GPA: {gpa})")

    return " ".join(parts) + "." if parts else "A student with a strong academic background."


_PROGRAMMING_LANGUAGES = {"python", "r", "matlab", "java", "javascript", "c++", "sql", "julia", "perl", "scala", "rust"}
_TECHNICAL_TOOLS = {"git", "linux", "docker", "github", "latex", "word", "excel", "powerpoint", "tableau",
                     "spss", "sas", "stata", "graphpad", "imagej", "seurat", "scanpy", "nextflow", "snakemake"}
_LAB_TECHNIQUES = {"pcr", "qpcr", "western blot", "elisa", "flow cytometry", "cell culture", "microscopy",
                    "confocal", "facs", "crispr", "rna extraction", "dna extraction", "protein purification"}


def interests_from_text(text):
    """Turn "genomics, machine learning" into the stored interest format."""
    topics = list(dict.fromkeys(t.strip().lower() for t in (text or "").split(",") if t.strip()))
    return [{"topic": t, "confidence": max(0.5, 1.0 - i * 0.1)} for i, t in enumerate(topics)]


def build_profile(resume_path=None, transcript_path=None):
    """Read the user's PDFs and .env into a profile dict. Returns (profile, warnings)."""
    import config
    warnings, resume, transcript = [], {}, {}
    for label, path, analyze in (("resume", resume_path or config.RESUME_PATH, analyze_resume),
                                 ("transcript", transcript_path or config.TRANSCRIPT_PATH, analyze_transcript)):
        if not os.path.isfile(path):
            continue
        result = analyze(path)
        if "error" in result:
            warnings.append(f"Could not read your {label}: {result['error']}")
        elif label == "resume":
            resume = result
        else:
            transcript = result

    skills = list(resume.get("skills", []))
    skills += [s.strip().lower() for s in config.STUDENT_SKILLS.split(",")
               if s.strip() and s.strip().lower() not in skills]
    profile = generate_student_profile({**resume, "skills": skills}, transcript, config.CONTACT_NAME)
    profile.update(email=config.CONTACT_EMAIL, resume_path=resume_path or config.RESUME_PATH,
                   transcript_path=transcript_path or config.TRANSCRIPT_PATH)
    if not skills:
        warnings.append("No skills found. Add them on the Profile page.")
    if not json.loads(profile["research_interests"]):
        warnings.append("No research interests found. Add them on the Profile page, or matching has little to go on.")
    return profile, warnings


def save_profile(profile):
    """Create the student profile, or update the existing one. Returns its id."""
    from database import get_latest_student_profile, insert_student_profile, update_student_profile
    existing = get_latest_student_profile()
    if existing:
        update_student_profile(existing["id"], **profile)
        return existing["id"]
    return insert_student_profile(profile)
