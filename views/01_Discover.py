import os
import sys

import streamlit as st

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import config
import jobs
from database import get_institution_counts, get_lab_status_summary, get_latest_student_profile, init_db
from orchestrator import get_orchestrator_status

init_db()
st.title("Discover")
st.markdown("Reads public university and hospital directories, then looks up recent papers on your interests.")

interests = (get_latest_student_profile() or {}).get("research_interests")
if not interests or interests == "[]":
    st.warning("Add your interests on the Profile page first. The search reads the best matches in detail, "
               "and without interests it can't tell who those are.")

if config.DEMO:
    st.info("The demo comes with made-up people, so searching is switched off.")
running = jobs.status().get("state") == "running"


@st.fragment(run_every=3 if running else None)
def progress():
    job = jobs.status()
    if job.get("state") == "running":
        st.progress(job["progress"], text=job["message"])
        st.caption("This keeps going if you leave the page or close the browser. Keep the black window open.")
        return
    if running:
        st.rerun()  # it just ended: redraw the whole page
    if job.get("state") == "stopped":
        st.warning("The last search stopped before it finished. Run it again; what it found is kept.")
    elif job.get("state") == "finished":
        st.success(f"Last search finished {job.get('ended', '').replace('T', ' at ')[:19]}")
    for problem in job.get("problems", []):
        st.warning(problem)


progress()
status = get_orchestrator_status()
full, quick = st.columns(2)
if full.button("Search everything", type="primary", disabled=running or config.DEMO, width="stretch",
               help="About 20 minutes. Do this the first time, and again each term."):
    jobs.start("discover")
    st.rerun()
if quick.button("Update my matches", disabled=running or config.DEMO or not status["total_investigators"], width="stretch",
                help="A few minutes. Looks up your current interests and reads more of the best matches."):
    jobs.start("enrich")
    st.rerun()

a, b, c, d = st.columns(4)
a.metric("People", status["total_investigators"])
b.metric("With an email address", status["total_emails"])
c.metric("Papers read", status["total_publications"])
d.metric("Say they take students", get_lab_status_summary().get("accepting", 0))
counts = get_institution_counts()
if counts:
    st.subheader("Where they work")
    st.dataframe([{"Place": c["name"], "People": c["count"]} for c in counts], hide_index=True, width="stretch")
