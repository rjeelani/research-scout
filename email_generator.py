"""Write the first email to a PI, using only facts the database holds.

Two writers share the same inputs: the local LLM (when Ollama is running) and
a plain template. LLM output that breaks a rule or cites a paper we do not
have is thrown away and the template is used instead.
"""
import json
import logging
import re
from datetime import date

import ollama_client
import config
from research_terms import about, find

logger = logging.getLogger(__name__)

_SKIP_PAPERS = ("correction", "corrigendum", "retraction", "retracted", "erratum", "addendum",
                "comment on", "reply to", "response to", "author's response")

_BANNED_PHRASES = (
    "i hope this email finds you", "i am passionate", "it would be an honor", "groundbreaking",
    "prestigious", "i am writing to express", "as an ai", "i have read all", "esteemed",
)

_SUFFIXES = {"phd", "md", "msc", "jr", "sr", "ii", "iii", "iv", "frcpc", "dphil", "mph", "scd", "frsc"}


def _get_last_name(full_name):
    if not full_name:
        return ""
    name = re.sub(r"\([^)]*\)", " ", full_name).strip()
    first_part, _, rest = name.partition(",")
    if rest and rest.strip().replace(".", "").split()[0].lower() not in _SUFFIXES:
        return first_part.strip()  # "Last, First"
    parts = [p for p in first_part.split() if p.replace(".", "").lower() not in _SUFFIXES]
    if len(parts) > 2 and parts[-2].lower() in ("van", "von", "de", "der", "di", "da", "del", "la", "le", "el", "al"):
        start = len(parts) - 2
        while start > 1 and parts[start - 1].lower() in ("van", "von", "de", "der"):
            start -= 1
        return " ".join(parts[start:])
    return parts[-1] if parts else name


def _load_list(value):
    if isinstance(value, list):
        return value
    try:
        loaded = json.loads(value or "[]")
        return loaded if isinstance(loaded, list) else []
    except (TypeError, ValueError):
        return []


def _interest_topics(student_profile):
    topics = []
    for item in _load_list((student_profile or {}).get("research_interests")):
        topic = item.get("topic", "") if isinstance(item, dict) else str(item)
        if topic.strip():
            topics.append(topic.strip())
    return topics


def _paper_role(paper, pi_name):
    """'lead' for first or last author, 'coauthor' for any other, '' when the authors are unknown."""
    from scraper.base import is_author
    authors = [str(a) for a in _load_list(paper.get("authors"))]
    if not authors or not pi_name:
        return ""
    return "lead" if is_author(authors[0], pi_name) or is_author(authors[-1], pi_name) else "coauthor"


def authorship_doubt(paper, investigator):
    """Why this paper might be by someone else with the same name, or ''."""
    from scraper.base import works_there
    place = paper.get("affiliation") or ""
    if works_there(place, investigator.get("department") or "", investigator.get("email") or ""):
        return ""
    return (f"The paper lists this author at \"{place[:140].strip()}\", which doesn't match where we found them. "
            "Check it's the same person, then send this one by itself.")


def paper_named_in(text, publications):
    """The stored paper an email mentions first, or None."""
    named = [(text.find(title), p) for p in publications
             if (title := (p.get("title") or "").strip().rstrip(".").replace('"', "'")) and title in text]
    return min(named, key=lambda n: n[0])[1] if named else None


def paper_is_about(topic, paper):
    """The phrase that shows this paper is on the topic, or ''."""
    headline = " ".join([paper.get("title") or "", *map(str, _load_list(paper.get("author_keywords"))),
                         *map(str, _load_list(paper.get("mesh_terms")))])
    return about(topic, headline, paper.get("abstract") or "")


def _select_best_paper(publications, topics=(), pi_name=None):
    """Pick the paper to mention: recent, led by this PI, and close to the student's interests."""
    this_year = date.today().year
    best, best_score = None, None
    for pub in publications or []:
        title = (pub.get("title") or "").strip()
        if not title or any(word in title.lower() for word in _SKIP_PAPERS):
            continue
        score = 20.0 if _paper_role(pub, pi_name) == "lead" else 0.0
        on_topic = [t for t in topics if paper_is_about(t, pub)]
        score += 25 * bool(on_topic) + sum(4 if find(t, title) else 2 for t in on_topic)
        score += max(0, 10 - 2 * (this_year - (pub.get("year") or 0)))
        score += 3 if pub.get("abstract") else 0
        score -= 15 if pub.get("doubt") else 0
        if best_score is None or score > best_score:
            best, best_score = pub, score
    return best


_VAGUE_TERMS = {"human", "humans", "review", "canada", "ontario", "toronto", "study", "model", "models", "treatment",
                "outcomes", "patients", "methods", "analysis", "research", "health", "disease", "adult", "children",
                "survey", "guidelines", "variation", "adaptation", "evolution", "temperature", "hydrogen", "carbon", "water",
                "bacteria", "protein", "proteins", "genes", "brain", "tumor", "tumour", "therapy", "diagnosis", "systematic review", "meta-analysis", "mice", "mouse", "quality of life"}


def _paper_terms(paper, limit=2):
    """The authors' own keywords, spelled the way the abstract uses them. Nothing the paper does not say itself."""
    title, abstract = paper.get("title") or "", paper.get("abstract") or ""
    chosen = []
    for keyword in map(str, _load_list(paper.get("author_keywords"))):
        keyword = " ".join(keyword.split()).strip(" .;")
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9 \-]{3,38}", keyword) or len(keyword.split()) > 4 \
                or not _is_specific(keyword):
            continue
        if keyword.lower() in title.lower():
            continue  # the title is already quoted in the email
        seen = [(m[0], bool(re.search(r"(?:^|[.:?!]\s+)$", abstract[:m.start()])))
                for m in re.finditer(rf"(?<![\w-]){re.escape(keyword)}(?![\w-])", abstract, re.I)]
        if not seen or any(keyword.lower() in c.lower() or c.lower() in keyword.lower() for c in chosen):
            continue
        term, starts_sentence = min(seen, key=lambda s: sum(c.isupper() for c in s[0]))
        if starts_sentence and term[1:].split(" ")[0].islower():
            term = term[0].lower() + term[1:]
        chosen.append(term)
    chosen.sort(key=lambda t: " " not in t and "-" not in t)  # "soil carbon storage" says more than "soil"
    return chosen[:limit]


def _is_specific(keyword):
    """Whether "your work on X" says something. "Access" and "cohort study" do not; "neurogenesis" does."""
    word = keyword.lower()
    if word in _VAGUE_TERMS or re.search(r"\b(?:stud(?:y|ies)|reviews?|trials?|surveys?|analys[ei]s|methods?|reliability|guidelines?"
                                         r"|outcomes?|linkage|quality|risk factors?|public health|health care|healthcare)$", word):
        return False
    return " " in word or "-" in word or bool(re.search(r"(?:graphy|genesis|osis|itis|emia|oma|omas|ology|omics|lepsy|plasticity|lingualism"
                                                        r"|trophy|phagy|ptosis|pathy|cytes|therapy)$", word))


def _second_paper(publications, paper, topics, pi_name):
    """Another recent paper they led on the student's interests, when its title is short enough to quote."""
    if not paper or _paper_role(paper, pi_name) != "lead":
        return None
    words = set(re.findall(r"[a-z]{4,}", paper["title"].lower()))
    for pub in sorted(publications or [], key=lambda p: p.get("year") or 0, reverse=True):
        title = (pub.get("title") or "").strip()
        other = set(re.findall(r"[a-z]{4,}", title.lower()))
        if (pub.get("doubt") or not title or len(title.split()) > 16 or any(w in title.lower() for w in _SKIP_PAPERS)
                or (pub.get("year") or 0) < date.today().year - 4 or _paper_role(pub, pi_name) != "lead"
                or len(words & other) > len(words | other) * 0.4):  # a preprint or part two of the same work
            continue
        if any(paper_is_about(t, pub) for t in topics):
            return pub
    return None


def _known_topics(keywords, topics, strongest_overlap=""):
    """Research terms from the PI's own profile, with the student's interests first."""
    from scraper.profiles import RESEARCH_KEYWORDS
    allowed = {k.lower(): k for k in RESEARCH_KEYWORDS if len(k) > 3}
    found = [k.strip() for k in (keywords or "").split(",") if k.strip().lower() in allowed]
    wanted = [t.lower() for t in topics] + [t.strip().lower() for t in strongest_overlap.split(",") if t.strip()]
    found.sort(key=lambda k: k.lower() not in wanted)
    return found[:2]


def _student_facts(student_profile):
    skills = [str(s) for s in _load_list((student_profile or {}).get("skills"))]
    if not skills:
        skills = [s.strip() for s in config.STUDENT_SKILLS.split(",") if s.strip()]
    experience = [str(e.get("role", "")) for e in _load_list((student_profile or {}).get("experience"))
                  if isinstance(e, dict) and e.get("role")]
    return {"skills": skills, "experience": experience, "topics": _interest_topics(student_profile)}


def _relevant_skills(skills, pi_text, limit=3):
    text = pi_text.lower()
    ordered = sorted(skills, key=lambda s: not re.search(rf"\b{re.escape(s.lower())}\b", text))
    return [_display_skill(s) for s in ordered[:limit]]


def _display_skill(skill):
    special = {"r": "R", "python": "Python", "sql": "SQL", "matlab": "MATLAB", "java": "Java", "julia": "Julia",
               "javascript": "JavaScript", "linux": "Linux", "git": "Git", "pcr": "PCR", "qpcr": "qPCR",
               "elisa": "ELISA", "facs": "FACS", "crispr": "CRISPR", "excel": "Excel", "docker": "Docker", "spss": "SPSS", "sas": "SAS",
               "stata": "Stata", "github": "GitHub", "latex": "LaTeX", "imagej": "ImageJ", "tableau": "Tableau",
               "graphpad": "GraphPad", "flowjo": "FlowJo", "rna extraction": "RNA extraction", "dna extraction": "DNA extraction",
               "western blot": "Western blots"}
    return special.get(skill.lower(), skill)


def _join(items):
    items = list(items)
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} and {items[-1]}" if items else ""


def _introduction():
    year = config.STUDENT_YEAR.strip() or "undergraduate"
    article = "an" if year[0].lower() in "aeiou" else "a"
    school = config.STUDENT_PROGRAM.strip()
    where = f" at {'the ' if school.lower().startswith('university of') else ''}{school}" if school else ""
    major = f" studying {config.STUDENT_MAJOR}" if config.STUDENT_MAJOR else ""
    return f"I'm {article} {year} student{where}{major}"


def _paper_label(paper, pi_name=""):
    """'your 2025 paper "Title" (Journal)', or how they are really connected to it."""
    this_year = date.today().year
    year = "" if not paper.get("year") else "recent " if paper["year"] > this_year else f"{paper['year']} "
    title = paper["title"].strip().rstrip(".").replace('"', "'")
    if _paper_role(paper, pi_name) == "coauthor":
        return f'the {year}paper "{title}", which you co-authored'
    return f'your {year}paper "{title}"'


def _confidence(paper, topics, facts):
    """How specific the email can be, from the evidence behind it. Never the model's own opinion."""
    score = 0.35
    score += 0.25 if paper else 0
    score += 0.05 if paper and paper.get("abstract") else 0
    score += 0.15 if topics else 0
    score += 0.10 if facts["skills"] else 0
    score += 0.05 if config.STUDENT_MAJOR or facts["topics"] else 0
    return round(score, 2)


def _shared(paper, profile_text, facts, keywords=""):
    """Which of the student's own listed interests show up in this person's work: [(interest, phrase found)]."""
    found = [(t, paper_is_about(t, paper) if paper else find(t, keywords) or about(t, "", profile_text)) for t in facts["topics"]]
    return [(t, phrase) for t, phrase in found if phrase][:2]


def _opening(paper, topics, department, facts, profile_text, pi_name, keywords="", second=None):
    """Say why this person, using the strongest evidence there is."""
    shared = _shared(paper, profile_text, facts, keywords)
    interests = _join(t for t, _ in shared)
    if paper:
        label = _paper_label(paper, pi_name)
        # A co-author phrase ends in a clause of its own, so what follows needs a new sentence.
        coauthored = label.endswith("co-authored")
        terms = [t for t in _paper_terms(paper) if t.lower() not in interests.lower()]
        opening = f"I'm interested in {interests}, and I'm writing because of {label}." if shared else f"I'm writing about {label}."
        # Say one more specific thing, or nothing. A filler sentence reads like a form letter.
        if terms and not coauthored:
            return f"{opening} I'd like to learn more about your work on {_join(terms)}."
        return f"{opening} I also came across {_paper_label(second, pi_name)}." if second else opening
    if shared:
        # Only nouns read well after "mentions": "stem cells" yes, "genomic" no.
        named = [p for t, p in shared if p.lower().rstrip("s") != t.lower().rstrip("s")
                 and (" " in p or p.lower().endswith(("ics", "logy", "ment", "tion", "sis")))]
        extra = f", and your profile mentions {_join(dict.fromkeys(p if p.isupper() else p[0].lower() + p[1:] for p in named))}" if named else ""
        return f"I'm interested in {interests}{extra}. I'd like to learn more about your lab's research."
    if topics:
        return f"I came across your lab's work on {_join(topics)}, and I'd like to learn more about it."
    return f"I'm looking for undergraduate research experience in {department or 'your field'} and came across your lab."


def _template_body(paper, topics, department, facts, pi_text, has_attachments, profile_text="", pi_name="", source="", keywords="", second=None):
    intro = _introduction()
    skills = _relevant_skills(facts["skills"], pi_text)
    intro += f", and I have experience with {_join(skills)}." if skills else "."
    if config.STUDENT_ABOUT:
        intro += f" {config.STUDENT_ABOUT.strip().rstrip('.')}."
    if has_attachments:
        intro += " I've attached my resume in case it's useful."
    if source == "usra":
        ask = "You're listed as an NSERC USRA supervisor, so I wanted to ask: do you expect to have room for an undergraduate this year?"
    else:
        ask = "Do you have any openings for an undergraduate this year, or could you suggest someone who might?"
    return f"{_opening(paper, topics, department, facts, profile_text, pi_name, keywords, second)}\n\n{intro}\n\n{ask}"


def _subject(paper, topics, last_name, facts, profile_text="", keywords="", pi_name=""):
    shared = [t for t, _ in _shared(paper, profile_text, facts, keywords)]
    terms = _paper_terms(paper, 1) if paper and _paper_role(paper, pi_name) != "coauthor" else []
    if terms:
        return f"Undergraduate question about your work on {terms[0]}"
    if shared:
        return f"Undergraduate interested in {_join(shared)}"
    if topics:
        return f"Question about your work on {_join(topics)}"
    if paper:
        words = paper["title"].strip().rstrip(".").split()
        short = " ".join(words[:7]) + ("..." if len(words) > 7 else "")
        return f"Question about {'the' if _paper_role(paper, pi_name) == 'coauthor' else 'your'} paper: {short}"
    return f"Undergraduate research in the {last_name} lab"


def _validate_paper_references(text, paper):
    """Reject text that quotes a title, names a journal, or cites a paper we did not supply."""
    known = (paper or {}).get("title", "").lower().strip().rstrip(".")
    for quoted in re.findall(r'["\u201c]([^"\u201d]{12,})["\u201d]', text):
        if not known or quoted.lower().strip().rstrip(".,") != known:
            return False, f"quotes a title that is not in the database: {quoted[:60]}"
    if not paper and re.search(r"\byour (?:\w+ )?(?:paper|study|article|publication)\b", text, re.I):
        return False, "mentions a paper although none is known"
    journal = ((paper or {}).get("journal") or "").lower()
    for name in re.findall(r"published in (?:the )?([A-Z][\w&]*(?: [A-Z&][\w&]*)*)", text):
        if name.lower() not in journal:
            return False, f"names an unknown journal: {name}"
    return True, ""


def validate_body(body, paper):
    """Return the list of rules an LLM-written body breaks."""
    failures = []
    words = len(body.split())
    if not 40 <= words <= 170:
        failures.append(f"must be 40 to 170 words, was {words}")
    lowered = body.lower()
    failures += [f"remove the phrase '{p}'" for p in _BANNED_PHRASES if p in lowered]
    if re.search(r"[\[\]{}<>]", body):
        failures.append("remove placeholders and brackets")
    if "?" not in body:
        failures.append("ask whether there is an opening")
    if lowered.startswith(("dear", "hi ", "hello")) or "\nbest," in lowered or "sincerely" in lowered:
        failures.append("leave out the greeting and sign-off")
    ok, reason = _validate_paper_references(body, paper)
    if not ok:
        failures.append(reason)
    return failures


def _ollama_email(pi_name, department, paper, topics, facts, pi_text, has_attachments):
    """Return (subject, body) or None."""
    if not ollama_client.is_available():
        return None
    paper_block = "No paper is known. Do not mention any paper."
    if paper:
        paper_block = (f"Title: {paper['title']}\nJournal: {paper.get('journal') or 'unknown'}\n"
                       f"Year: {paper.get('year') or 'unknown'}\nAbstract: {(paper.get('abstract') or 'not available')[:1200]}")
    base = f"""Write a short, plain email from an undergraduate student asking a professor about joining their lab.

PROFESSOR: {pi_name}, {department or 'department unknown'}
RESEARCH TERMS: {_join(topics) or 'unknown'}
PAPER ({'the professor is one of several co-authors, not the lead' if paper and _paper_role(paper, pi_name) == 'coauthor' else 'led by the professor' if paper else 'none'}):
{paper_block}

STUDENT (the only facts you may state about them):
{_introduction()}. {config.STUDENT_ABOUT}
Skills: {', '.join(_relevant_skills(facts['skills'], pi_text, 5)) or 'none listed'}
Experience: {'; '.join(facts['experience'][:2]) or 'none listed'}
Resume attached: {'yes' if has_attachments else 'no'}

RULES
- 60 to 130 words, 2 or 3 short paragraphs, simple words.
- If a paper is given, mention one concrete detail from its abstract. If you quote the title, copy it exactly.
- Use only facts given above. Never invent experience, courses, papers, names or results.
- Name 1 or 2 relevant skills, not the whole list.
- End by asking whether there is an opening for an undergraduate.
- No greeting, no sign-off, no flattery, no placeholders.

Return only JSON: {{"subject": "specific, at most 9 words", "body": "..."}}"""
    prompt = base
    for _ in range(2):
        result = ollama_client.generate_json(prompt)
        if not result:
            return None
        body = str(result.get("body", "")).strip()
        subject = " ".join(str(result.get("subject", "")).split())
        failures = validate_body(body, paper)
        if not 3 <= len(subject.split()) <= 12:
            failures.append("subject must be 3 to 12 words")
        if not failures:
            return subject, body
        prompt = f"{base}\n\nYour last answer broke these rules: {'; '.join(failures)}. Fix them."
    logger.info("LLM draft for %s kept breaking rules; using the template", pi_name)
    return None


def generate_email(pi_name, pi_title=None, keywords="", research_summary="", publications=None,
                   department="", student_profile=None, use_ollama=True, has_attachments=False,
                   strongest_overlap="", source=""):
    """Write an email to a PI. Returns (subject, body, confidence)."""
    last_name = _get_last_name(pi_name)
    facts = _student_facts(student_profile)
    paper = _select_best_paper(publications, facts["topics"], pi_name)
    topics = _known_topics(keywords, facts["topics"], strongest_overlap)
    pi_text = " ".join(filter(None, [keywords, research_summary, (paper or {}).get("title"),
                                     (paper or {}).get("abstract")]))
    profile_text = " ".join(filter(None, [keywords, research_summary]))
    written = None
    if use_ollama:
        written = _ollama_email(pi_name, department, paper, topics, facts, pi_text, has_attachments)
    subject, text = written or (
        _subject(paper, topics, last_name, facts, profile_text, keywords, pi_name),
        _template_body(paper, topics, department, facts, pi_text, has_attachments, profile_text, pi_name, source, keywords,
                       _second_paper(publications, paper, facts["topics"], pi_name)),
    )
    signature = "\n".join(x for x in ("Best,", config.CONTACT_NAME, config.SENDER_EMAIL) if x)
    return subject, f"Dear Dr. {last_name},\n\n{text}\n\n{signature}", _confidence(paper, topics, facts)


def papers_by(investigator):
    """Stored papers that really list this person as an author."""
    from database import get_publications
    from scraper.base import is_author
    papers = get_publications(investigator["id"])
    return [p for p in papers if not _load_list(p.get("authors"))
            or any(is_author(str(a), investigator["name"]) for a in _load_list(p["authors"]))]


def draft_for_investigator(investigator, student_profile=None, use_ollama=True, strongest_overlap=""):
    """Write and save a draft for a PI. Returns the draft id, or None if they were already emailed."""
    from config import get_attachments
    from database import save_draft
    if not investigator.get("pubmed_checked"):
        from scraper.pubmed import look_up_papers
        look_up_papers(investigator["id"], investigator["name"])  # an email about a real paper beats a vague one
    papers = [{**p, "doubt": authorship_doubt(p, investigator)} for p in papers_by(investigator)]
    subject, body, confidence = generate_email(
        investigator["name"], investigator.get("title"), investigator.get("keywords") or "",
        investigator.get("research_summary") or "", papers,
        department=investigator.get("department") or "", student_profile=student_profile,
        use_ollama=use_ollama, has_attachments=bool(get_attachments()), strongest_overlap=strongest_overlap,
        source=investigator.get("source") or "",
    )
    return save_draft(investigator, subject, body, confidence)
