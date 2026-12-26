import json
import os
import sys
from datetime import date

import streamlit as st

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from components import render_pi_card, render_program_card
from database import get_hospital_programs, get_investigators, get_latest_student_profile, init_db, update_pipeline_status

init_db()
st.title("Browse people")
st.markdown("Best fits first. Approve people you'd like to write to, or skip the ones you wouldn't.")

PER_PAGE = 15
LAB = {"Any": None, "Say they take students": "accepting", "Unknown": "unknown", "Say they are full": "full"}
a, b = st.columns([3, 1])
search = a.text_input("Search by name, department or keyword")
lab_status = LAB[b.selectbox("Openings", list(LAB))]
profile = get_latest_student_profile() or {}
interests = [i["topic"] for i in json.loads(profile.get("research_interests") or "[]") if isinstance(i, dict) and i.get("topic")]


def set_status(inv, status, **extra):
    update_pipeline_status(inv["id"], status, **extra)
    st.rerun()


def people(status, key):
    found = get_investigators(status=status, lab_status=lab_status, search=search or None)
    if not found:
        st.info("Nobody here.")
        return []
    pages = -(-len(found) // PER_PAGE)
    st.caption(f"{len(found)} people")
    page = st.number_input("Page", 1, pages, 1, key=f"{key}_page") if pages > 1 else 1
    return found[(page - 1) * PER_PAGE:page * PER_PAGE]


tab_new, tab_approved, tab_contacted, tab_programs = st.tabs(["New", "Approved", "Already emailed", "Hospital programs"])

with tab_new:
    for inv in people("pending", "new"):
        with st.container(border=True):
            render_pi_card(inv, interests)
            one, two, three, _ = st.columns([1, 1, 1.4, 2])
            if one.button("Approve", key=f"app_{inv['id']}", type="primary", width="stretch"):
                set_status(inv, "approved")
            if two.button("Skip", key=f"rej_{inv['id']}", width="stretch"):
                set_status(inv, "rejected")
            if three.button("Already emailed", key=f"con_{inv['id']}", width="stretch"):
                set_status(inv, "contacted", date_contacted=date.today().isoformat())

with tab_approved:
    for inv in people("approved", "approved"):
        with st.container(border=True):
            render_pi_card(inv, interests)
            if st.button("Move back to New", key=f"unapp_{inv['id']}"):
                set_status(inv, "pending")

with tab_contacted:
    for inv in people("contacted", "contacted"):
        with st.container(border=True):
            render_pi_card(inv, interests)
            notes = st.text_input("Notes", inv.get("notes") or "", key=f"notes_{inv['id']}")
            if notes != (inv.get("notes") or ""):
                update_pipeline_status(inv["id"], "contacted", notes=notes)
                st.caption("Note saved")

with tab_programs:
    programs = get_hospital_programs()
    if not programs:
        st.info("Run a search on the Discover page to find these.")
    for program in programs:
        with st.container(border=True):
            render_program_card(program)
