"""Home: what is done, and the one thing to do next."""
import json

import streamlit as st

import config
import email_sender
import jobs
from database import get_latest_student_profile, init_db
from orchestrator import get_orchestrator_status

init_db()
st.title("ResearchScout")
st.markdown("Find researchers who work on what you care about, and write to them about their actual work.")

status = get_orchestrator_status()
connected = email_sender.is_available()
profile = get_latest_student_profile() or {}
search = jobs.status()
interests = json.loads(profile.get("research_interests") or "[]")
missing = [label for label, value in (("your name", not config.identity_problem()), ("your email", config.SENDER_EMAIL),
                                      ("your year", config.STUDENT_YEAR), ("your major", config.STUDENT_MAJOR)) if not value]
people = status["total_investigators"]
searched = bool(search.get("last_full_search")) or config.DEMO
discover_note = ("A search is running now" if search.get("state") == "running" else
                 f"{people} people found, but no full search has finished yet" if people and not searched else
                 f"{people} people found" if people else "Takes about 20 minutes. You can leave the page.")

steps = [
    (not missing, "Add your details", f"Still needed: {', '.join(missing)}" if missing else "Your emails will be signed correctly",
     "views/08_Settings.py"),
    (bool(interests), "Add your resume and interests",
     f"{len(interests)} interests saved" if interests else "Interests decide who you are matched with", "views/00_Profile.py"),
    (bool(people and searched and search.get("state") != "running"), "Search for researchers", discover_note, "views/01_Discover.py"),
    (status["contacted"] > 0, "Mark who you've already emailed",
     f"{status['contacted']} marked" if status["contacted"] else "So nobody hears from you twice. Skip this if you haven't emailed anyone.",
     "views/05_Import.py"),
    (status["pending_drafts"] + status["sent_emails"] > 0, "Write and read your drafts",
     f"{status['pending_drafts']} waiting for you" if status["pending_drafts"] else "Up to 10 at a time works well", "views/03_Generate.py"),
    (connected, "Connect your email account",
     "Connected" if connected else email_sender.SIGN_IN_AGAIN if email_sender.sign_in_expired() else "Then send yourself a test before anyone else", "views/03_Generate.py"),
]
done = sum(s[0] for s in steps)
st.progress(done / len(steps), text=f"{done} of {len(steps)} steps done")
next_step = next((i for i, s in enumerate(steps) if not s[0]), None)
for i, (finished, title, note, target) in enumerate(steps):
    with st.container(border=i == next_step):
        text, link = st.columns([5, 1], vertical_alignment="center")
        icon = ":green[:material/check_circle:]" if finished else ":material/radio_button_unchecked:"
        text.markdown(f"{icon} **{title}**  \n{note}")
        link.page_link(target, label="Open", icon=":material/arrow_forward:")

if status["needs_review"]:
    st.warning(f"{status['needs_review']} emails may or may not have been sent. Check them under Emails, in the Outbox.")
if status["bounced"]:
    st.warning(f"Bounced emails: {status['bounced']}. Enter another address under Emails, in the Outbox.")
if status["contacted"]:
    st.subheader("So far")
    a, b, c = st.columns(3)
    a.metric("Emailed", status["contacted"])
    b.metric("Replied", status["replied"])
    c.metric("Reply rate", f"{status['conversion_rate']}%")
