import streamlit as st
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from database import init_db

from database import get_investigators, get_pipeline_summary
from components import FOLLOWUP_STATUS_LABELS, fit_label
from followup_scheduler import get_followup_status

init_db()
st.title("Tracker")
summary = get_pipeline_summary()
for column, (label, key) in zip(st.columns(4), (("New", "pending"), ("Approved", "approved"),
                                                ("Emailed", "contacted"), ("Replied", "replied"))):
    column.metric(label, summary.get(key, 0))

STATUSES = {"All": "All", "pending": "New", "approved": "Approved", "contacted": "Emailed", "replied": "Replied", "rejected": "Skipped"}
LABS = {"All": "All", "accepting": "Say they take students", "unknown": "Unknown", "full": "Say they are full"}
SOURCES = {"All": "All", "department": "Directory", "usra": "USRA list", "hospital": "Hospital"}
col1, col2, col3 = st.columns(3)
status_filter = col1.selectbox("Status", list(STATUSES), format_func=STATUSES.get)
lab_filter = col2.selectbox("Openings", list(LABS), format_func=LABS.get)
source_filter = col3.selectbox("Found through", list(SOURCES), format_func=SOURCES.get)

search = st.text_input("Search by name, keyword, or department")

investigators = get_investigators(
    status=None if status_filter == "All" else status_filter,
    lab_status=None if lab_filter == "All" else lab_filter,
    source=None if source_filter == "All" else source_filter,
    search=search if search else None,
)

if not investigators:
    st.info("Nobody matches these filters.")
else:
    st.caption(f"{len(investigators)} people")

    # One table, not a row of widgets per person: with thousands of PIs those take half a minute to draw.
    st.dataframe(
        [{
            "Name": inv["name"],
            "Where": inv.get("institution_name") or "",
            "Department": inv.get("department") or "",
            "Email": inv.get("email") or "",
            "Fit": fit_label(inv.get("score")),
            "Status": STATUSES.get(inv.get("status") or "pending", inv.get("status")),
            "Openings": LABS.get(inv.get("lab_status") or "unknown", "Unknown"),
            "Follow-up": FOLLOWUP_STATUS_LABELS.get(get_followup_status(inv["id"]), "")
            if inv.get("status") in ("contacted", "replied") else "",
            "Profile": inv.get("profile_url") or None,
        } for inv in investigators],
        hide_index=True, height=600,
        column_config={"Profile": st.column_config.LinkColumn(display_text="Open")},
    )
