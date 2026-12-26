"""Entry point: page setup and navigation. Each page also runs on its own."""
import os
import sys

import streamlit as st

sys.path.insert(0, os.path.dirname(__file__))

import config
from database import init_db

st.set_page_config(page_title="ResearchScout", page_icon=":material/biotech:", layout="wide")
init_db()
if config.DEMO:
    from demo import seed
    seed()

page = st.navigation({
    "": [st.Page("home.py", title="Home", icon=":material/home:", default=True)],
    "Set up": [
        st.Page("views/08_Settings.py", title="Settings", icon=":material/settings:"),
        st.Page("views/00_Profile.py", title="Profile", icon=":material/badge:"),
        st.Page("views/01_Discover.py", title="Discover", icon=":material/travel_explore:"),
        st.Page("views/05_Import.py", title="Already emailed", icon=":material/mark_email_read:"),
    ],
    "Reach out": [
        st.Page("views/02_Review.py", title="Browse people", icon=":material/groups:"),
        st.Page("views/03_Generate.py", title="Emails", icon=":material/edit_note:"),
        st.Page("views/06_FollowUps.py", title="Follow-ups", icon=":material/schedule_send:"),
    ],
    "Records": [
        st.Page("views/04_Tracker.py", title="Tracker", icon=":material/table:"),
        st.Page("views/07_Analytics.py", title="Results", icon=":material/bar_chart:"),
    ],
})
with st.sidebar:
    if config.DEMO:
        st.caption(":material/theater_comedy: Demo. Everyone here is made up, and nothing can be sent.")
    elif config.DRY_RUN:
        st.caption(":material/lock: Practice mode. No email can be sent.")
    elif config.TEST_MODE:
        st.caption(":material/science: Test mode. Every email goes to you.")
    else:
        st.caption(":material/send: Sending is on.")
page.run()
