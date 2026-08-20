import re
import json
import logging
import requests
from config import (
    CONTACT_NAME, CONTACT_STUDENT_NUMBER, CONTACT_PHONE, CONTACT_EMAIL, SENDER_EMAIL,
    OLLAMA_MODEL, OLLAMA_BASE_URL,
    STUDENT_YEAR, STUDENT_MAJOR, STUDENT_PROGRAM, STUDENT_SKILLS,
)

logger = logging.getLogger(__name__)


def _student_context():
    year = (STUDENT_YEAR or "").strip()
    major = (STUDENT_MAJOR or "").strip()
    program = (STUDENT_PROGRAM or "").strip()
    skills = (STUDENT_SKILLS or "").strip()

    year_descriptor = year or "undergraduate"
    major_line = f"Major: {major}" if major else "Major: Not specified (leave generic)"
    program_generic = program or "your institution"
    interests_note = (
        f"Major/Interests: {major}. Skills: {skills}."
        if major or skills
        else "Major/Interests: Not specified. Skills: Pick 1-2 generic skills that match the PI's work."
    )
    return {
        "year": year_descriptor,
        "major_line": major_line,
        "interests_note": interests_note,
        "program": program,
        "program_generic": program_generic,
    }

_BANNED_PHRASES = [
    "i came across", "i would love to", "i am passionate", "it would be an honor",
    "i hope this email finds you", "i am reaching out", "i am writing to express",
    "as a prospective", "i am fascinated", "your groundbreaking", "prestigious lab",
    "i wanted to", "just wanted to", "checking in", "circling back",
    "i am writing to inquire", "i want to apply", "do you have any openings",
]

_GENERIC_SUBJECT_PATTERNS = [
    "research opportunity", "prospective student", "inquiry",
    "interest in your lab", "research inquiry",
]

_BOILERPLATE_PATTERNS = [
    re.compile(r"(?i)Confirmed research supervisor.*", re.DOTALL),
    re.compile(r"(?i)Research Interests?:\s*", re.DOTALL),
    re.compile(r"(?i)Research Summary:\s*", re.DOTALL),
    re.compile(r"(?i)Lab Members?:\s*", re.DOTALL),
    re.compile(r"(?i)Current Projects?:\s*", re.DOTALL),
    re.compile(r"(?i)Selected Publications?:\s*", re.DOTALL),
    re.compile(r"(?i)Education:\s*", re.DOTALL),
    re.compile(r"(?i)Contact Information?:\s*", re.DOTALL),
    re.compile(r"(?i)Biography\s*", re.DOTALL),
    re.compile(r"(?i)People\s*", re.DOTALL),
    re.compile(r"(?i)Profile\s*", re.DOTALL),
]


def _clean_text(text):
    if not text:
        return ""
    for pattern in _BOILERPLATE_PATTERNS:
        text = pattern.sub("", text)
    text = re.sub(r"[\s]+", " ", text).strip()
    text = text.strip(".,;:!?-- ")
    return text


def _get_last_name(full_name):
    if not full_name:
        return ""
    name = full_name.strip()
    if "," in name:
        parts = name.split(",", 1)
        return parts[0].strip()
    parts = name.split()
    return parts[-1] if parts else name


def _select_best_paper(publications, student_interests=None, pi_name=None):
    """Select the most representative paper for a PI.
    
    Preference order:
    1. Papers where PI is first or last author (senior/corresponding)
    2. Among those, prefer papers whose title/abstract keywords overlap with student's interests
    3. Fall back to most recent/high-impact if no author position data
    """
    if not publications:
        return None

    def get_author_position(pub):
        """Check if PI is first or last author based on author list."""
        authors = pub.get("authors", "")
        if not authors:
            return 0  # Unknown position
        
        # Parse authors string (stored as string representation of list)
        author_list = []
        if isinstance(authors, str):
            try:
                import ast
                parsed = ast.literal_eval(authors)
                if isinstance(parsed, list):
                    # Handle both [{'name': 'X'}] and ['X'] formats
                    author_list = [a.get("name", a) if isinstance(a, dict) else str(a) for a in parsed]
            except:
                # Try comma-separated
                author_list = [a.strip() for a in authors.split(",")]
        elif isinstance(authors, list):
            author_list = [a.get("name", a) if isinstance(a, dict) else str(a) for a in authors]
        
        if not author_list:
            return 0
        
        # Extract PI last name from pi_name parameter
        if not pi_name:
            return 0
        pi_name_lower = pi_name.lower()
        # Handle "Last, First" format
        if "," in pi_name:
            pi_last = pi_name.split(",")[0].strip().lower()
        else:
            parts = pi_name_lower.split()
            pi_last = parts[-1] if parts else ""
        if not pi_last:
            return 0
        
        # Check first author
        first_author = author_list[0].lower() if author_list else ""
        if pi_last and pi_last in first_author:
            return 1  # First author
        
        # Check last author
        last_author = author_list[-1].lower() if author_list else ""
        if pi_last and pi_last in last_author:
            return -1  # Last/senior author
        
        # Check any position
        for i, author in enumerate(author_list):
            if pi_last and pi_last in author.lower():
                return 0  # Middle author (recognized but not first/last)
        
        return 0  # PI not found in author list

    def keyword_overlap(pub, interests):
        """Calculate keyword overlap between publication and student interests."""
        if not interests:
            return 0
        
        title = (pub.get("title") or "").lower()
        abstract = (pub.get("abstract") or "").lower()
        text = title + " " + abstract
        
        overlap = 0
        for interest in interests:
            topic = interest.get("topic", "").lower()
            if topic and topic in text:
                overlap += interest.get("confidence", 0.5)
        
        return overlap

    scored = []
    student_interests = student_interests or []
    
    # Skip correction/retraction papers — never reference these
    skip_keywords = ["correction", "corrigendum", "retraction", "retracted", "erratum",
                     "addendum", "comment on", "reply to", "author's response"]
    
    for pub in publications:
        score = 0
        
        # Skip correction/retraction papers
        title_lower = (pub.get("title") or "").lower()
        if any(kw in title_lower for kw in skip_keywords):
            continue
        
        # Author position bonus (first/last author)
        author_pos = get_author_position(pub)
        if author_pos == 1:  # First author
            score += 15
        elif author_pos == -1:  # Last author
            score += 12
        
        # Keyword overlap with student interests
        overlap = keyword_overlap(pub, student_interests)
        score += overlap * 10  # Scale up overlap score
        
        # Year score
        year = pub.get("year") or 0
        if year >= 2024:
            score += 10
        elif year >= 2023:
            score += 7
        elif year >= 2022:
            score += 4
        elif year >= 2020:
            score += 2

        # Has abstract
        if pub.get("abstract"):
            score += 5
        
        # High-impact journal
        if pub.get("journal"):
            high_impact = ["nature", "science", "cell", "lancet", "nejm", "pnas", "genome biology",
                           "nature genetics", "nature methods", "bioinformatics", "genome research"]
            if any(j in pub["journal"].lower() for j in high_impact):
                score += 5
        
        # Citation count
        if pub.get("citation_count") and pub["citation_count"] > 50:
            score += 3

        scored.append((score, pub))

    scored.sort(key=lambda x: x[0], reverse=True)
    return scored[0][1] if scored else None


def _extract_paper_hook(paper):
    if not paper:
        return None, None

    title = paper.get("title", "")
    abstract = paper.get("abstract", "")

    if abstract:
        sentences = re.split(r'[.!?]+', abstract)
        interesting = []
        for s in sentences:
            s = s.strip()
            if len(s) > 30 and len(s) < 200:
                if any(kw in s.lower() for kw in ["we found", "we show", "we demonstrate", "our results",
                                                     "we reveal", "we identify", "we develop", "we propose",
                                                     "novel", "first time", "unexpected", "surprisingly"]):
                    interesting.append(s)

        if interesting:
            hook = interesting[0].strip()
            if len(hook) > 150:
                hook = hook[:147] + "..."
            return hook, title

    if title:
        return None, title

    return None, None


def _get_student_context(student_profile):
    if not student_profile:
        return ""

    skills = json.loads(student_profile.get("skills", "[]") or "[]")
    top_courses = json.loads(student_profile.get("top_courses", "[]") or "[]")
    research_interests = json.loads(student_profile.get("research_interests", "[]") or "[]")
    projects = json.loads(student_profile.get("projects", "[]") or "[]")

    parts = []
    if skills:
        parts.append(f"Skills: {', '.join(skills[:8])}")
    if top_courses:
        course_names = [c.get("course", "") for c in top_courses[:3]]
        parts.append(f"Key courses: {', '.join(course_names)}")
    if research_interests:
        areas = [r.get("topic", "") for r in research_interests[:2]]
        parts.append(f"Research interests: {', '.join(areas)}")
    if projects:
        proj_names = [p.get("name", "") for p in projects[:2]]
        parts.append(f"Projects: {', '.join(proj_names)}")

    return "\n".join(parts)


def validate_email(email_dict):
    """Validate a generated email against quality rules.

    Args:
        email_dict: dict with 'subject', 'body', 'confidence_score', 'word_count'

    Returns:
        (is_valid, list_of_failure_reasons)
    """
    failures = []
    body = email_dict.get("body", "")
    subject = email_dict.get("subject", "")
    body_lower = body.lower()

    word_count = len(body.split())
    if word_count > 210:
        failures.append(f"word_count_exceeded: {word_count} words (max 210)")

    for phrase in _BANNED_PHRASES:
        if phrase in body_lower:
            failures.append(f"banned_phrase: '{phrase}'")

    if not body.strip().endswith("?"):
        failures.append("no_question_at_end")

    for pattern in _GENERIC_SUBJECT_PATTERNS:
        if pattern in subject.lower():
            failures.append(f"generic_subject: '{pattern}'")

    if email_dict.get("confidence_score", 0) < 0.50:
        failures.append(f"low_confidence: {email_dict.get('confidence_score')}")

    return len(failures) == 0, failures


_CITATION_PATTERNS = [
    re.compile(r'[""""]([^"""]{15,})[""""]'),
    re.compile(r'"([^"]{15,})"'),
    re.compile(r'published in ([A-Z][a-z]+(?:\s+[A-Z][a-z]+)*)'),
    re.compile(r'your (?:research|paper|work|study|findings|results) on', re.I),
    re.compile(r'(?:your|the) (?:recent |latest )?(?:paper|study|work|research|findings)', re.I),
]


def _validate_paper_references(email_body, publications):
    """Validate that paper references in email text are traceable to real publications.

    Checks for:
    1. Explicit paper title mentions (quoted text)
    2. Journal name references
    3. When publications is empty: rejects any citation-like language

    Returns (is_valid, failure_reason)
    """
    if not email_body:
        return True, ""

    if not publications:
        citation_patterns_found = []
        for pattern in _CITATION_PATTERNS:
            matches = pattern.findall(email_body)
            if matches:
                citation_patterns_found.extend(matches[:2])
        if citation_patterns_found:
            fake_ref = citation_patterns_found[0][:60]
            return False, f"Citation-like language found but no publications in DB to validate against: '{fake_ref}'"
        return True, ""

    known_titles = [p.get("title", "").lower() for p in publications if p.get("title")]
    known_journals = [p.get("journal", "").lower() for p in publications if p.get("journal")]

    quoted_patterns = re.findall(r'[""""]([^"""]{15,})[""""]', email_body)
    quoted_patterns += re.findall(r'"([^"]{15,})"', email_body)

    for mentioned_title in quoted_patterns:
        mentioned_lower = mentioned_title.lower().strip()
        title_match = any(
            mentioned_lower in known or known in mentioned_lower
            for known in known_titles if known
        )
        if not title_match and len(mentioned_title) > 20:
            return False, f"Referenced title '{mentioned_title[:60]}' not found in PI publications"

    journal_mentions = re.findall(r'published in ([A-Z][a-z]+(?:\s+[A-Z][a-z]+)*)', email_body)
    for journal in journal_mentions:
        journal_lower = journal.lower()
        if journal_lower not in [j for j in known_journals if j]:
            if len(journal) > 4 and journal_lower not in ("the", "and", "for", "with"):
                return False, f"Referenced journal '{journal}' not found in PI publications"

    return True, ""


def _generate_ollama_email(pi_name, department, research_summary, publications, student_profile,
                           research_hook, paper_title, field_type="general", pi_title="",
                           accepting_students="", lab_members="", lab_projects="",
                           grant_funding="", match_score=0, strongest_overlap="",
                           best_paper=None):
    """Generate email using Ollama with cold email specialist prompt. Returns (body, confidence_score) or (None, 0)."""
    student_context = _get_student_context(student_profile)

    pub_context = ""
    best_paper = best_paper or (publications[0] if publications else {})
    
    # Only include the best paper to prevent hallucination from mixing papers
    if best_paper:
        line = f"- Title: {best_paper.get('title', '')}"
        if best_paper.get("journal"):
            line += f"\n  Journal: {best_paper['journal']}"
        if best_paper.get("year"):
            line += f" ({best_paper['year']})"
        if best_paper.get("abstract"):
            line += f"\n  Abstract: {best_paper['abstract'][:500]}"
        pub_context = line
    paper_hook_text = research_hook or "Not available"
    relevance = f"Student has background in {field_type} research" if field_type != "general" else "General match"

    field_injections = {
        "computational": "Lead with a specific algorithm or analytical method from the paper. Research question should be methodological — propose a variant or extension. Reference at least one tool/language the student knows that matches the lab's stack.",
        "wet_lab": "Lead with a specific experimental observation or unexpected result. Research question should be mechanistic — what happens when X is perturbed? Reference hands-on techniques that match the lab's assays.",
        "clinical": "Lead with a patient population insight or clinical gap from the paper. Research question should bridge bench and bedside. If student has clinical exposure, include it in one sentence.",
        "statistics": "Lead with a modeling assumption, limitation, or novel estimator. Research question should be statistical — where does the method break down, or how does it extend to new data types?",
        "general": "Lead with the most surprising or counterintuitive finding in the abstract. Research question should challenge an assumption the paper makes.",
    }
    field_injection = field_injections.get(field_type, field_injections["general"])

    ctx = _student_context()
    ctx_year = ctx["year"]
    major_line_ctx = ctx["major_line"]
    interests_note = ctx["interests_note"]

    prompt = f"""You are writing a cold email from an undergraduate student to a research professor. The student is genuinely interested in the professor's work but is NOT an expert. Write like a real student — curious, concise, slightly informal, but respectful.

WRITING STYLE (non-negotiable):
- Write like an undergrad, NOT like a professor or graduate student
- Use simple, direct language — no academic jargon or formal phrases
- Sound genuinely curious, not overly enthusiastic or desperate
- Keep it short — professors skim emails in 8-12 seconds
- The email should feel like a human wrote it, not a template

RULES YOU NEVER BREAK:
1. Hard 150-word limit. Shorter is better. Professors delete long emails.
2. Never open with "I", "My name is", "I am a", "I came across", "I hope this email finds you well"
3. Never use these phrases: "I would love to", "I am passionate about", "I am fascinated by", "it would be an honor", "I am reaching out", "I am writing to express", "as a prospective", "I have been following this area closely" (sounds fake)
4. Never mention the PI's university name in the opening
5. Never summarize the resume — it is attached
6. Reference ONE specific paper with a concrete detail from the abstract — not just the title
7. End with ONE question that an undergrad would actually ask — something they're genuinely curious about after reading the paper
8. The subject line should be specific and short — never "Research Opportunity Inquiry" or "Interest in Your Lab"
9. Write at a high school reading level — simple words, short sentences
10. Never ask for a meeting in the first email
11. Address the PI directly — "your paper", "your work" — never "Dr. X's research"
12. EMAIL STRUCTURE (exactly 3-4 sentences):
    Sentence 1 (Hook): Reference the paper and why it caught your attention. Be specific but simple. Example: "I read your paper on [topic] and the part about [specific finding] was really interesting to me because [simple reason]." Use "your" not their name.
    Sentence 2 (Bridge): One sentence about yourself. Keep it real — don't list every skill. Pick 1-2 relevant things. Example: "I'm a {year_descriptor} studying [topic] and I've been working with [1-2 tools/languages]."
    Sentence 3 (Question): Ask something you'd actually want to know. Not a trick question, not a hypothetical — something practical. What would happen if...? How did you...? Why did you...? Keep it simple and genuine.
    Sentence 4 (Ask): Directly ask if they have any research positions available for an undergraduate student. Example: "Do you have any openings for an undergrad like me to get involved?" or "Are there any opportunities for a {year_descriptor} to join your lab?" Keep it casual and direct.
13. QUESTION GROUNDING: The question must come from something specific in the paper — a method, result, or limitation. But phrase it like a curious student, not an expert. "How did you handle X?" is better than "What methodological approach did you employ to address X?"
14. PAPER TITLE INTEGRITY: Use the EXACT paper title from the section below. Copy it character-for-character. Do NOT abbreviate or truncate.
15. DO NOT HALLUCINATE: Never invent author names, journal names, or paper titles. Only use information explicitly provided in the data below. If you reference a paper, use the exact title provided. Do not make up details about who wrote the paper or where it was published.
{f"15. This PI has NO publications in our database. Do NOT reference any specific paper. Focus ONLY on their stated research interests." if not publications else ""}

YOUR MENTAL MODEL: You are an undergraduate student who found an interesting paper and wants to learn more. You're not begging for a position — you're genuinely curious about their work and want to ask a question. The professor should feel like "this student actually read my paper" not "this student used ChatGPT."

Write a cold email from an undergraduate student to a research PI. Use ALL of the data below. Every field must influence the output.

=== PI PROFILE ===
Name: {pi_name}
Title: {pi_title or 'Professor'}
Department: {department}
Research Summary: {(research_summary or 'Not available')[:500]}
Active Keywords: {(research_summary or 'Not available')[:300]}
Lab Members: {lab_members or 'Not available'}
Current Projects: {lab_projects or 'Not available'}
Funding Status: {grant_funding or 'Not available'}
Accepting Students Signal: {accepting_students or 'Unknown'}

=== BEST PAPER TO REFERENCE ===
CRITICAL: Use the EXACT paper title below word-for-word. Do NOT abbreviate, truncate, or modify it in any way.
Title: {best_paper.get('title') or paper_title or 'Not available'}
Journal: {best_paper.get('journal') or 'Not available'}
Year: {best_paper.get('year') or 'Not available'}
Abstract: {(best_paper.get('abstract') or 'Not available')[:500]}
Key Finding: {paper_hook_text}
Why Relevant to Student: {relevance}

=== STUDENT PROFILE ===
Name: {student_profile.get('name', CONTACT_NAME) if student_profile else CONTACT_NAME}
Year: {ctx_year}
{major_line_ctx}
{interests_note}
Skills: Pick 1-2 most relevant to this PI's work. Do NOT list all skills.
Research Experience: {ctx_year} student, no prior lab experience (be honest)
Availability: Can start immediately, flexible schedule

=== MATCHING CONTEXT ===
Match Score: {match_score}/100
Field Type: {field_type}
Strongest Overlap: {strongest_overlap or field_type}

=== FIELD-SPECIFIC INSTRUCTION ===
{field_injection}

=== OUTPUT ===
Return ONLY valid JSON. No preamble. No markdown fences. No explanation.

{{
  "subject": "string — 6 words max, specific and natural",
  "body": "string — 80-120 words, plain text, sounds like a real student wrote it",
  "research_question": "string — the question at the end",
  "personalization_elements": ["specific", "things", "referenced", "from", "PI", "data"],
  "word_count": integer,
  "confidence_score": float between 0.0 and 1.0
}}

If word_count exceeds 200, rewrite the body shorter. Do not truncate — rewrite."""

    for attempt in range(3):
        try:
            resp = requests.post(
                f"{OLLAMA_BASE_URL}/api/generate",
                json={
                    "model": OLLAMA_MODEL,
                    "prompt": prompt,
                    "stream": False,
                    "options": {
                        "temperature": 0.7,
                        "top_p": 0.9,
                        "num_predict": 500,
                    },
                },
                timeout=90,
            )
            if resp.status_code == 200:
                raw = resp.json().get("response", "").strip()
                raw = re.sub(r'^```(?:json)?\s*', '', raw)
                raw = re.sub(r'\s*```$', '', raw)
                raw = re.sub(r'^["\']+', "", raw)
                raw = re.sub(r'["\']+$', "", raw)

                # Extract JSON from response that may have preamble text
                json_start = raw.find('{')
                json_end = raw.rfind('}')
                if json_start != -1 and json_end != -1 and json_end > json_start:
                    raw = raw[json_start:json_end + 1]

                try:
                    parsed = json.loads(raw)
                    body = parsed.get("body", "")
                    confidence = float(parsed.get("confidence_score", 0.5))
                    subject = parsed.get("subject", "")
                    word_count = len(body.split())

                    if not body or len(body) < 50:
                        confidence *= 0.5
                    if not subject or len(subject) < 5:
                        confidence *= 0.7
                    if not research_hook and confidence > 0.6:
                        confidence = min(confidence, 0.6)

                    if word_count > 210:
                        prompt += f"\n\nYour last response had {word_count} words. Rewrite shorter. Under 200 words."
                        continue

                    is_valid, failures = validate_email({
                        "subject": subject,
                        "body": body,
                        "confidence_score": confidence,
                        "word_count": word_count,
                    })

                    if is_valid:
                        return body, confidence
                    else:
                        prompt += f"\n\nYour last response failed validation: {'; '.join(failures)}. Fix these issues."
                        continue

                except (json.JSONDecodeError, ValueError):
                    prompt += "\n\nYour last response was not valid JSON. Return ONLY a JSON object."
                    continue

        except requests.Timeout:
            logger.warning(f"Ollama timeout on attempt {attempt + 1}")
            continue
        except Exception as e:
            logger.warning(f"Ollama generation failed on attempt {attempt + 1}: {e}")
            continue

    return None, 0


def _generate_template_email(pi_name, department, research_summary, publications,
                             student_profile, research_hook, paper_title, field_type="general",
                             best_paper=None):
    last_name = _get_last_name(pi_name)

    # Simple template that sounds like a student
    if paper_title:
        body = f"I read your paper on {paper_title} and it caught my attention."
    elif research_summary:
        body = f"I came across your research in {department or 'your department'} and it caught my attention."
    else:
        body = f"Your research in {department or 'your field'} caught my attention."

    # Add a simple bridge
    ctx = _student_context()
    skills = (STUDENT_SKILLS or "Python and R").strip()
    major = (STUDENT_MAJOR or "").strip()
    year = (STUDENT_YEAR or "undergraduate").strip()
    studying = f" studying {major}" if major else ""
    bridge = f"I'm a {year} student{studying}, and I've been working with {skills}."

    # Add a direct ask
    ask = "Do you have any openings for an undergrad like me to get involved?"

    return f"{body} {bridge} {ask}", 0.5


def _generate_opening(last_name, research_summary, publications, research_hook, paper_title, department=None):
    if research_hook:
        hook = re.sub(r'^(?:we |our )(?:found|show|demonstrate|reveal|identify|develop|propose|discovered|observed)\s+', '', research_hook, flags=re.IGNORECASE).strip()
        if hook and hook[0].islower():
            hook = hook[0].upper() + hook[1:]
        return f"Your work on {hook[:150]}" if hook else "Your recent research caught my attention"

    if paper_title:
        return f"Your recent paper \"{paper_title}\" caught my attention"

    if publications:
        recent = publications[0]
        journal = recent.get("journal", "")
        year = recent.get("year", "")
        journal_part = f" in {journal}" if journal else ""
        year_part = f" ({year})" if year else ""
        return f"Your paper{journal_part}{year_part} caught my attention"

    summary = _clean_text(research_summary or "")
    if summary:
        first_sentence = re.split(r'[.!?]+', summary)[0].strip()
        if len(first_sentence) > 20:
            return f"Your research on {first_sentence[:120]}"

    return f"Your research in {department or 'your department'}"


def _generate_interest(research_summary, publications, student_profile, field_type):
    skills = json.loads(student_profile.get("skills", "[]") or "[]") if student_profile else []
    top_courses = json.loads(student_profile.get("top_courses", "[]") or "[]") if student_profile else []

    major = (STUDENT_MAJOR or "").strip() or "my field of study"
    skill_str = ", ".join(skills[:5]) if skills else (STUDENT_SKILLS.strip() or "computational and analytical skills")
    course_str = ", ".join([c.get("course", "") for c in top_courses[:2]]) if top_courses else "relevant coursework"

    field_interests = {
        "computational": f"My coursework in {course_str} and experience with {skill_str} have prepared me to contribute to computational research in this area.",
        "wet_lab": f"My laboratory training and coursework in {course_str} have given me a strong foundation in the experimental approaches used in this field.",
        "clinical": f"My background in {major} and exposure to clinical research through {course_str} has sparked my interest in translational research.",
        "statistics": f"My mathematical training in {course_str} and experience with {skill_str} align well with the quantitative approaches in your research.",
    }

    return field_interests.get(field_type,
        f"My background in {major}, combined with experience in {skill_str}, has prepared me to contribute to research in this area."
    )


def _generate_question(research_summary, publications, field_type, best_paper=None):
    # Use best_paper abstract for specificity
    paper = best_paper or (publications[0] if publications else None)
    if paper and paper.get("abstract"):
        abstract = paper["abstract"]
        sentences = re.split(r'[.!?]+', abstract)
        
        # Pass 1: look for explicit findings/results
        for s in sentences:
            s = s.strip()
            if 30 < len(s) < 250:
                sl = s.lower()
                if any(kw in sl for kw in ["we found", "we show", "results suggest", "our data",
                                           "we demonstrate", "we identify", "we observe",
                                           "we reveal", "we develop", "we propose", "we mine",
                                           "we resolve", "we characterize", "implicating",
                                           "our results", "here we"]):
                    clean = re.sub(r'^(Here,?\s*|Here\s+)', '', s.strip(), flags=re.IGNORECASE).rstrip('.')
                    if any(kw in sl for kw in ["we found", "we show", "we demonstrate", "we observe", "we reveal"]):
                        return f"I was struck by the finding that {clean}. What are the main challenges in extending this to other contexts?"
                    elif any(kw in sl for kw in ["we develop", "we propose", "we identify", "we mine", "we resolve"]):
                        return f"Your approach to {clean} is compelling - what limitations have you encountered with this method?"
                    elif "implicating" in sl:
                        return f"The implication that {clean} raises interesting questions. What downstream effects are you most interested in exploring?"
                    else:
                        return f"I found the result that {clean} particularly interesting. What open questions remain in this direction?"
        
        # Pass 2: look for limitations/challenges (good hooks for questions)
        for s in sentences:
            s = s.strip()
            if 30 < len(s) < 250:
                sl = s.lower()
                if any(kw in sl for kw in ["outpaced", "lack", "challenge", "limitation",
                                           "remain unclear", "poorly understood", "unknown",
                                           "difficult", "gap", "missing", "elusive"]):
                    # Clean up leading conjunctions
                    clean = re.sub(r'^(However|But|Although|Despite|Yet|And)\s+', '', s.strip(), flags=re.IGNORECASE)
                    clean = clean.rstrip('.')
                    return f"I found the challenge that {clean} particularly relevant. How is your team approaching this?"
        
        # Pass 3: use the most interesting sentence as a hook
        for s in sentences:
            s = s.strip()
            if 40 < len(s) < 200:
                # Pick sentences that introduce key findings
                if any(kw in s.lower() for kw in ["however", "but", "although", "despite", "yet"]):
                    clean = re.sub(r'^(However|But|Although|Despite|Yet)\s*[,\s]+', '', s.strip(), flags=re.IGNORECASE).rstrip('.')
                    return f"Your work on {clean} is very relevant to my interests. What are the most promising directions you see for this research?"

    if publications:
        return "I am curious about the next steps for this line of research - are there particular challenges you are currently focused on?"

    return "I would love to learn more about the current direction of your research and any areas where an undergraduate could contribute."


def _generate_value_proposition(student_profile, research_summary, field_type):
    if not student_profile:
        return "I am eager to learn and contribute in any way I can, and I am comfortable with scripting, data management, and learning new tools quickly."

    skills = json.loads(student_profile.get("skills", "[]") or "[]")
    projects = json.loads(student_profile.get("projects", "[]") or "[]")

    tech_skills = [s for s in skills if s.lower() in _TECHNICAL_SKILLS]
    lab_skills = [s for s in skills if s.lower() in _LAB_SKILLS]

    parts = []
    if tech_skills:
        parts.append(f"I have experience with {', '.join(tech_skills[:4])}")
    if lab_skills:
        parts.append(f"and laboratory techniques including {', '.join(lab_skills[:3])}")
    if projects:
        parts.append(f"I have worked on projects involving {projects[0].get('name', 'research')}")

    if parts:
        return " ".join(parts) + ", and I am eager to apply these skills to your research."

    return "I am comfortable with scripting, data management, and learning new tools quickly, and I am eager to apply these skills to your research."


def _wrap_with_greeting_signature(body, last_name, has_attachments):
    """Add greeting and signature to email body if missing."""
    if not body:
        return body

    body = body.strip()

    # Skip if already has greeting
    if body.startswith("Dear ") or body.startswith("Hi ") or body.startswith("Hello "):
        return body

    greeting = f"Dear Dr. {last_name},\n\n"
    signature = f"\n\nBest,\n{CONTACT_NAME}\n{SENDER_EMAIL}"

    return greeting + body + signature


def _clean_research_summary(summary):
    """Clean research_summary field — strip HTML, emojis, navigation junk.
    
    Returns a clean, short phrase suitable for email body (max ~80 chars).
    Truncates at word boundaries, never mid-word.
    """
    if not summary:
        return ""
    
    # Strip HTML tags
    clean = re.sub(r'<[^>]+>', ' ', summary)
    
    # Strip common navigation junk and contact info
    junk_patterns = [
        r'Breadcrumb', r'Our People', r'Title/Position', r'Accepting.*?Students',
        r'E-mail:', r'Mailing Address:', r'Phone:', r'Fax:', r'Office:',
        r'Department of.*', r'University of.*', r'Campus.*',
        r'✅', r'❌', r'📍', r'📧', r'📞', r'🔗',
        r'\d{3}[-.]?\d{3}[-.]?\d{4}',  # phone numbers
        r'\d{5,}',  # room numbers, postal codes
        r'[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}',  # emails
        r'Mississauga', r'UTSC', r'UTM', r'St\. George',
    ]
    for pattern in junk_patterns:
        clean = re.sub(pattern, '', clean, flags=re.IGNORECASE)
    
    # Collapse whitespace
    clean = re.sub(r'\s+', ' ', clean).strip()
    
    # Take first sentence that looks like real content
    sentences = re.split(r'(?<=[.!?])\s+', clean)
    for sentence in sentences:
        sentence = sentence.strip()
        # Skip short or junk sentences
        if len(sentence) < 20:
            continue
        if any(junk in sentence.lower() for junk in ['breadcrumb', 'our people', 'title/', 'accepting', 'assistant professor', 'professor']):
            continue
        # Truncate at word boundary (max 80 chars)
        if len(sentence) > 80:
            truncated = sentence[:80]
            last_space = truncated.rfind(' ')
            if last_space > 60:
                truncated = truncated[:last_space]
            sentence = truncated + "..."
        return sentence
    
    return ""


def generate_email(pi_name, pi_title, keywords, research_summary, publications,
                   department="", student_profile=None, use_ollama=True,
                   has_attachments=False, field_type="general", match_score=0,
                   strongest_overlap="", lab_members="", lab_projects="",
                   grant_funding="", accepting_students=""):
    """Generate a cold email using a fixed template.

    Returns: (subject, body, confidence_score)
    """
    last_name = _get_last_name(pi_name)

    # Get research summary line (cleaned, first sentence, word-boundary truncated)
    research_line = "computational biology and genomics"
    cleaned = _clean_research_summary(research_summary)
    if cleaned:
        research_line = cleaned

    # Avoid "in In..." or "in The..." redundancy
    if research_line and research_line[0].isupper() and not research_line.startswith(("A ", "An ", "The ")):
        research_prep = "on"
    else:
        research_prep = "in"

    # Subject
    subject = f"Undergraduate Research Position Inquiry - {last_name} Lab"

    ctx = _student_context()
    year = (STUDENT_YEAR or "undergraduate").strip()
    major = (STUDENT_MAJOR or "").strip()
    program = (STUDENT_PROGRAM or "").strip()
    skills = (STUDENT_SKILLS or "Python and R").strip()

    studies = f" studying {major}" if major else ""
    at_program = f" at {program}" if program else ""

    # Body
    body = f"""Dear Dr. {last_name},

I'm a {year} student{at_program}{studies}, with hands-on experience in {skills}. I'm actively looking for a research position and your lab's work {research_prep} {research_line} caught my attention.

Would you have any openings for an undergraduate researcher? I'm happy to discuss how my skills might be useful to your team.

Best,
{CONTACT_NAME}
{SENDER_EMAIL}"""

    return subject, body, 0.9


def _generate_subject_line(pi_name, paper, department):
    last_name = _get_last_name(pi_name)

    if paper:
        title = paper.get("title", "")
        if title:
            # Extract key topic from title (first 5-8 words)
            words = title.split()
            if len(words) > 8:
                topic = " ".join(words[:8]) + "..."
            else:
                topic = title
            # Clean up encoding issues
            topic = topic.replace("\u2014", "-").replace("\u2013", "-").replace("\ufffd", "")
            return f"Question about {topic} - {last_name}"

    if department:
        return f"Undergraduate researcher - {department} - {last_name}"

    return f"Research inquiry - {last_name}"


def generate_email_with_variant(pi_name, pi_title, keywords, research_summary, publications,
                                department="", student_profile=None, use_ollama=True,
                                has_attachments=False, field_type="general", variant="A",
                                match_score=0, strongest_overlap="", lab_members="",
                                lab_projects="", grant_funding="", accepting_students=""):
    subject, body, confidence = generate_email(
        pi_name, pi_title, keywords, research_summary, publications,
        department, student_profile, use_ollama, has_attachments, field_type,
        match_score, strongest_overlap, lab_members, lab_projects,
        grant_funding, accepting_students,
    )

    return subject, body, variant, confidence


_TECHNICAL_SKILLS = {
    "python", "r", "matlab", "java", "javascript", "c++", "sql", "julia",
    "git", "linux", "docker", "machine learning", "deep learning",
    "bioinformatics", "data analysis", "statistical analysis",
    "seurat", "scanpy", "cellranger", "nextflow", "snakemake",
}

_LAB_SKILLS = {
    "pcr", "qpcr", "western blot", "elisa", "flow cytometry", "cell culture",
    "microscopy", "confocal", "facs", "crispr", "rna extraction", "dna extraction",
    "immunofluorescence", "immunohistochemistry", "protein purification",
}
