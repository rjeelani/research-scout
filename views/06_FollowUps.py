import os
import sys

import streamlit as st

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import email_sender
from components import DRAFT_LABELS, render_draft
from database import get_email_drafts, init_db
from followup_config import get_followup_config, update_followup_config
from followup_scheduler import (
    cancel_followups, get_due_followups, get_replied_followups, get_scheduled_followups, mark_replied,
)
from followup_sender import prepare_followup
from reply_detector import check_inbox
from sending import global_block

init_db()
st.title("Follow-ups")
blocked = global_block()
if blocked:
    st.info(f"Sending is off: {blocked}")

tab_dashboard, tab_outbox, tab_settings = st.tabs(["People", "Outbox", "Settings"])


def _person(inv, key):
    st.markdown(f"**Email:** `{inv['email']}`")
    st.markdown(f"**First email:** {inv.get('date_contacted') or '-'}")
    st.markdown(f"**Follow-ups sent:** {inv.get('followup_count') or 0}")
    st.markdown(f"**Next follow-up:** {inv.get('next_followup_date') or '-'}")
    col1, col2 = st.columns(2)
    if col1.button("They replied", key=f"{key}_replied_{inv['id']}"):
        mark_replied(inv["id"])
        st.rerun()
    if col2.button("Stop follow-ups", key=f"{key}_cancel_{inv['id']}"):
        cancel_followups(inv["id"])
        st.rerun()


with tab_dashboard:
    due, replied = get_due_followups(), get_replied_followups()
    due_ids = {inv["id"] for inv in due}
    scheduled = [inv for inv in get_scheduled_followups() if inv["id"] not in due_ids]
    col1, col2, col3 = st.columns(3)
    col1.metric("Due now", len(due))
    col2.metric("Scheduled", len(scheduled))
    col3.metric("Replied", len(replied))

    if st.button("Check for replies"):
        with st.spinner("Checking your inbox..."):
            found, complete = check_inbox()
        if email_sender.sign_in_expired():
            st.error(email_sender.SIGN_IN_AGAIN)
        elif complete:
            st.success(f"{len(found)} new replies")
        else:
            st.warning("Your inbox could not be fully checked. With Outlook, or before Gmail is connected, "
                       "mark replies yourself.")

    if due and st.button(f"Write drafts for all {len(due)} due", type="primary"):
        notes = [f"{inv['name']}: {message}" for inv in due
                 for draft_id, message in [prepare_followup(inv["id"])] if not draft_id]
        st.success(f"{len(due) - len(notes)} drafts ready in the Outbox tab")
        for note in notes:
            st.warning(note)
    for title, people, key in (("Due", due, "due"), ("Scheduled", scheduled, "sch")):
        if people:
            st.markdown(f"### {title}")
        for inv in people:
            with st.expander(f"{inv['name']}, {inv.get('institution_name') or ''}"):
                _person(inv, key)
    if replied:
        st.markdown("### Replied")
        for inv in replied:
            st.markdown(f"**{inv['name']}** (`{inv['email']}`)")
    if not (due or scheduled or replied):
        st.info("No follow-ups yet. They appear here after you send a first email.")

with tab_outbox:
    choice = st.selectbox("Show", list(DRAFT_LABELS), format_func=DRAFT_LABELS.get, key="fu_filter")
    drafts = [d for d in get_email_drafts(choice) if d["followup_number"]]
    if not drafts:
        st.info("Nothing here.")
    for draft in drafts:
        render_draft(draft, blocked)

with tab_settings:
    cfg = get_followup_config()
    interval = st.number_input("Days between follow-ups", min_value=3, max_value=30, value=cfg["interval_days"])
    maximum = st.number_input("Most follow-ups per person", min_value=0, max_value=5, value=cfg["max_followups"])
    auto_send = st.checkbox("Let the background automation send due follow-ups by itself", value=cfg["auto_send"],
                            help="Gmail only, and only right after a successful check for replies. Otherwise it writes "
                                 "drafts for you. Dry-run, safe mode and limits always apply.")
    if st.button("Save settings", type="primary"):
        update_followup_config(interval, maximum, auto_send)
        st.success("Settings saved")
