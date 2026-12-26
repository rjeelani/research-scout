import json
import os
import sys

import streamlit as st

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import config
from database import get_latest_student_profile, init_db
from matching import rescore_investigators
from student_analyzer import build_profile, interests_from_text, save_profile

init_db()
st.title("Profile")
st.markdown("Matching and email drafts use what is on this page, and nothing else about you.")

problem = config.identity_problem()
if problem:
    st.warning(problem)

st.markdown("### Documents")
for label, path, key in (("Resume", config.RESUME_PATH, "resume"), ("Transcript", config.TRANSCRIPT_PATH, "transcript")):
    uploaded = st.file_uploader(f"{label} (PDF)", type=["pdf"], key=f"{key}_upload")
    if uploaded and st.session_state.get(f"{key}_saved") != uploaded.file_id:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(uploaded.getvalue())
        st.session_state[f"{key}_saved"] = uploaded.file_id
    st.caption(f"{os.path.basename(path)} is saved and will be attached" if os.path.isfile(path) else f"No {label.lower()} yet")

if st.button("Read my documents", help="Fills in the fields below. You can edit them afterwards."):
    built, warnings = build_profile()
    save_profile(built)
    for key in ("skills_text", "interests_text"):
        st.session_state.pop(key, None)
    st.session_state["profile_warnings"] = warnings
    st.rerun()
for warning in st.session_state.pop("profile_warnings", []):
    st.warning(warning)

st.markdown("### Skills and interests")
profile = get_latest_student_profile() or {}
skills = ", ".join(json.loads(profile.get("skills") or "[]"))
interests = ", ".join(i["topic"] if isinstance(i, dict) else str(i)
                      for i in json.loads(profile.get("research_interests") or "[]"))
skills_text = st.text_area("Skills, separated by commas", value=skills, key="skills_text",
                           placeholder="python, r, cell culture")
interests_text = st.text_area("Research interests, most important first", value=interests, key="interests_text",
                              placeholder="genomics, neuroscience, machine learning")
if st.button("Save profile", type="primary"):
    if not profile:
        profile, _ = build_profile()
    profile = {k: v for k, v in profile.items() if k not in ("id", "created_at", "updated_at")}
    profile["skills"] = json.dumps([s.strip() for s in skills_text.split(",") if s.strip()])
    profile["research_interests"] = json.dumps(interests_from_text(interests_text))
    save_profile(profile)
    rescore_investigators()
    st.success("Profile saved. If you changed your interests, use 'Update my matches' on the Discover page.")
