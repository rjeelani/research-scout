import streamlit as st
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from datetime import date
from database import get_investigators, get_publications, update_pipeline_status
from components import render_pi_card, status_badge, lab_status_badge, source_badge
from database import get_lab_status_summary, get_source_summary

st.title("⭐ Review PIs")
st.markdown("Review each PI — approve, reject, or mark as already contacted.")

col1, col2, col3 = st.columns(3)
try:
    ls = get_lab_status_summary()
    col1.metric("🟢 Accepting", ls.get("accepting", 0))
    col2.metric("🟡 Unknown", ls.get("unknown", 0))
    col3.metric("🔴 Full", ls.get("full", 0))
except Exception:
    pass

lab_filter = st.selectbox("Filter by Lab Status", ["All", "accepting", "unknown", "full"])
source_filter = st.selectbox("Filter by Source", ["All", "department", "usra", "hospital"])

tab1, tab2, tab3, tab4 = st.tabs(["Pending", "Approved", "Contacted", "Hospital Programs"])

with tab1:
    pending = get_investigators(
        status="pending",
        lab_status=None if lab_filter == "All" else lab_filter,
        source=None if source_filter == "All" else source_filter,
    )
    if not pending:
        st.info("No pending PIs to review.")
    else:
        st.markdown(f"**{len(pending)}** PIs to review")
        for inv in pending:
            render_pi_card(inv)
            cols = st.columns(4)
            with cols[0]:
                if st.button("✅ Approve", key=f"app_{inv['id']}"):
                    update_pipeline_status(inv["id"], "approved")
                    st.rerun()
            with cols[1]:
                if st.button("❌ Reject", key=f"rej_{inv['id']}"):
                    update_pipeline_status(inv["id"], "rejected")
                    st.rerun()
            with cols[2]:
                if st.button("📨 Already Contacted", key=f"con_{inv['id']}"):
                    update_pipeline_status(inv["id"], "contacted", date_contacted=date.today().isoformat())
                    st.rerun()
            with cols[3]:
                current_notes = inv.get("notes", "") or ""
                notes = st.text_input("Notes", value=current_notes, key=f"notes_{inv['id']}", placeholder="Optional note")
                if st.button("Save Note", key=f"save_note_{inv['id']}"):
                    update_pipeline_status(inv["id"], inv.get("status", "pending"), notes=notes)
                    st.rerun()
            st.markdown("---")

with tab2:
    approved = get_investigators(
        status="approved",
        lab_status=None if lab_filter == "All" else lab_filter,
        source=None if source_filter == "All" else source_filter,
    )
    if not approved:
        st.info("No approved PIs yet.")
    else:
        for inv in approved:
            render_pi_card(inv)
            if st.button("↩️ Move to Pending", key=f"unapp_{inv['id']}"):
                update_pipeline_status(inv["id"], "pending")
                st.rerun()
            st.markdown("---")

with tab3:
    contacted = get_investigators(
        status="contacted",
        lab_status=None if lab_filter == "All" else lab_filter,
        source=None if source_filter == "All" else source_filter,
    )
    if not contacted:
        st.info("No contacted PIs yet.")
    else:
        for inv in contacted:
            render_pi_card(inv)
            if inv.get("notes"):
                st.markdown(f"**Notes:** {inv['notes']}")
            if inv.get("date_contacted"):
                st.markdown(f"**Contacted on:** {inv['date_contacted']}")
            st.markdown("---")

with tab4:
    from database import get_hospital_programs
    programs = get_hospital_programs()
    if not programs:
        st.info("No hospital programs loaded. Run Discovery first.")
    else:
        for prog in programs:
            from components import render_program_card
            render_program_card(prog)
