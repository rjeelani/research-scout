"""Try ResearchScout with made-up people: python demo.py

Uses its own database and settings in demo_data/. It never reads your .env or
config.json, never searches the web, and cannot send email.
"""
import json
import os
import subprocess
import sys

PLACES = {"U": ("Example University", "university"), "H": ("Example Children's Hospital", "hospital")}

# name, title, department, place, lab status, profile text, papers: (title, year, keywords, abstract, is lead author)
PEOPLE = [
    ("Amara Testwell", "Associate Professor", "Neuroscience", "U", "accepting",
     "The Testwell lab studies how the brain changes during sleep. We use brain imaging in children.",
     [("Sleep spindles predict memory consolidation in school-age children", 2026, ["neuroscience", "sleep spindles", "memory consolidation", "pediatrics"],
       "We recorded overnight brain activity in 84 children. Sleep spindles predicted next-day recall, and memory consolidation was strongest after early bedtimes. (Made-up study.)", True),
      ("A machine learning approach to scoring pediatric sleep", 2025, ["machine learning", "automated scoring"],
       "Machine learning models matched expert scoring. Automated scoring reduced review time. Machine learning may help small clinics. (Made-up study.)", True)]),
    ("Bruno Sampleton", "Senior Scientist", "Neurology", "H", "unknown",
     "Research on childhood epilepsy, with a focus on brain networks and seizure prediction.",
     [("Predicting seizures in children from wearable sensors with deep learning", 2026, ["deep learning", "epilepsy", "wearable sensors", "pediatrics"],
       "Deep learning on data from wearable sensors detected most seizures. Epilepsy care could move closer to home. (Made-up study.)", True)]),
    ("Chioma Mockford", "Assistant Professor", "Computer Science", "U", "accepting",
     "Machine learning for health data, with a focus on models that explain themselves.",
     [("Explainable machine learning for early warning in neonatal care", 2026, ["machine learning", "explainable models", "neonatal"],
       "Explainable models gave earlier warnings than current rules in a neonatal unit. Machine learning outputs were rated useful by nurses. (Made-up study.)", True)]),
    ("Dmitri Placehold", "Professor", "Psychology", "U", "unknown",
     "Attention and learning in adolescents. We combine classroom studies with neuroimaging.",
     [("Neuroimaging of attention in adolescents who learn a second language", 2025, ["neuroimaging", "bilingualism", "attention networks"],
       "Neuroimaging showed changes in attention networks after one school year of bilingualism training. (Made-up study.)", True)]),
    ("Elena Fictiva", "Scientist", "Child Health", "H", "unknown",
     "Follow-up care for infants born early.",
     [("Two-year outcomes of infants born preterm: a cohort study", 2024, ["pediatrics", "preterm birth", "developmental follow-up"],
       "Infants with regular developmental follow-up did better at age two. Preterm birth remained the strongest predictor. (Made-up study.)", False)]),
    ("Farid Notreal", "Associate Professor", "Biology", "U", "full",
     "How fruit fly neurons find their targets.",
     [("Axon guidance in fruit fly neurons", 2025, ["neuron", "axon guidance"], "Neurons use two signals for axon guidance. (Made-up study.)", True)]),
    ("Grace Invented", "Professor", "Ecology", "U", "unknown", "Pond ecosystems and climate change.",
     [("Pond biodiversity after warm winters", 2025, ["biodiversity", "climate change"], "Warm winters reduced pond biodiversity. (Made-up study.)", True)]),
    ("Hiro Demoson", "Scientist", "Medical Imaging", "H", "accepting",
     "Faster magnetic resonance imaging for children, using neural networks.",
     [("Neural networks shorten pediatric brain MRI", 2026, ["neural network", "brain", "motion correction", "pediatrics"],
       "A neural network cut scan time in half. Motion correction made sedation unnecessary for most children. (Made-up study.)", True)]),
    ("Ines Pretendia", "Assistant Professor", "Statistics", "U", "unknown", "Bayesian methods for small clinical trials.",
     [("Bayesian designs for small pediatric trials", 2025, ["bayesian", "clinical trials", "pediatrics"],
       "Bayesian designs needed fewer children per trial. (Made-up study.)", True)]),
    ("Jonas Fauxmann", "Professor", "Public Health", "U", "unknown", "School programs that support mental health.", []),
]


def seed():
    """Fill the demo database once. Everyone in it is invented."""
    import config
    from database import (
        get_investigators, get_or_create_institution, init_db, init_pipeline_status, insert_investigator,
        insert_publications, update_investigator, update_pipeline_status,
    )
    if not config.DEMO:
        raise RuntimeError("The demo may only be filled in demo mode")
    init_db()
    if get_investigators():
        return
    from datetime import date
    from email_generator import draft_for_investigator
    from matching import rescore_investigators
    from student_analyzer import interests_from_text, save_profile

    config.save_settings(
        contact_name="Sam Example", contact_email="sam@example.edu", sender_email="sam@example.edu",
        test_email="sam@example.edu", student_year="second-year", student_major="neuroscience",
        student_program="Example University", student_about="I currently volunteer in a sleep lab, where I help label recordings")
    student = {"name": "Sam Example", "skills": json.dumps(["python", "r", "statistical analysis"]),
               "research_interests": json.dumps(interests_from_text("neuroscience, pediatrics, machine learning"))}
    save_profile(student)
    today = date.today().isoformat()
    ids = {}
    for name, title, department, place, lab, summary, papers in PEOPLE:
        first, last = name.lower().split()
        inv_id = insert_investigator({
            "name": name, "title": title, "department": department, "institution_id": get_or_create_institution(*PLACES[place]),
            "email": f"{first}.{last}@example.edu", "email_verified": "exact", "lab_status": lab, "research_summary": summary})
        init_pipeline_status(inv_id)
        update_investigator(inv_id, pubmed_checked=today, profile_checked=today)
        insert_publications(inv_id, [
            {"title": t, "year": year, "author_keywords": keywords, "abstract": abstract, "pmid": f"demo-{inv_id}-{i}",
             "journal": "Journal of Made-up Results",
             "authors": ["Alex Student", name] if lead else ["Alex Student", name, "Robin Colleague"]}
            for i, (t, year, keywords, abstract, lead) in enumerate(papers)])
        ids[name] = inv_id
    rescore_investigators()
    update_pipeline_status(ids["Jonas Fauxmann"], "contacted", date_contacted=today)
    from database import get_investigator
    for name in ("Amara Testwell", "Bruno Sampleton", "Elena Fictiva"):
        draft_for_investigator(get_investigator(ids[name]), student, use_ollama=False)


if __name__ == "__main__":
    here = os.path.dirname(os.path.abspath(__file__))
    sys.exit(subprocess.call([sys.executable, "-m", "streamlit", "run", os.path.join(here, "app.py"), *sys.argv[1:]],
                             cwd=here, env={**os.environ, "RESEARCHSCOUT_DEMO": "1"}))
