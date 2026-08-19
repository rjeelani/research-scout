import streamlit as st
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from database import get_investigators, get_pipeline_summary, get_institution_counts, get_lab_status_summary
from components import status_badge, lab_status_badge, source_badge, followup_status_badge
from followup_scheduler import get_followup_status

st.title("📊 Pipeline Tracker")
st.markdown("Full overview of your research opportunity pipeline.")

col1, col2, col3, col4 = st.columns(4)
try:
    summary = get_pipeline_summary()
    col1.metric("🟡 Pending", summary.get("pending", 0))
    col2.metric("🔵 Approved", summary.get("approved", 0))
    col3.metric("🔴 Rejected", summary.get("rejected", 0))
    col4.metric("🟢 Contacted", summary.get("contacted", 0))
except Exception:
    pass

st.markdown("---")

col1, col2, col3 = st.columns(3)
with col1:
    status_filter = st.selectbox("Pipeline status", ["All", "pending", "approved", "rejected", "contacted"])
with col2:
    lab_filter = st.selectbox("Lab status", ["All", "accepting", "unknown", "full"])
with col3:
    source_filter = st.selectbox("Source", ["All", "department", "usra", "hospital"])

search = st.text_input("Search by name, keyword, or department")

investigators = get_investigators(
    status=None if status_filter == "All" else status_filter,
    lab_status=None if lab_filter == "All" else lab_filter,
    source=None if source_filter == "All" else source_filter,
    search=search if search else None,
)

if not investigators:
    st.info("No PIs found matching your filters.")
else:
    st.markdown(f"**Showing {len(investigators)}** investigator(s)")

    for inv in investigators:
        fu_status = get_followup_status(inv["id"])
        cols = st.columns([2, 1, 1, 1, 1, 1])
        with cols[0]:
            st.markdown(f"**{inv['name']}**")
            st.caption(f"{inv.get('institution_name', '')} — {inv.get('department', '')}")
        with cols[1]:
            st.markdown(f"Score: **{inv.get('score', 0)}**")
        with cols[2]:
            st.markdown(status_badge(inv.get("status", "pending") or "pending"), unsafe_allow_html=True)
        with cols[3]:
            st.markdown(lab_status_badge(inv.get("lab_status", "unknown")))
        with cols[4]:
            st.markdown(source_badge(inv.get("source", "department")))
        with cols[5]:
            badge = followup_status_badge(fu_status)
            if badge:
                st.markdown(badge, unsafe_allow_html=True)
        st.markdown("---")
