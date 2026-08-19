import streamlit as st
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from datetime import date, datetime, timedelta
from database import get_investigators, update_email_draft, get_email_drafts, count_email_drafts
from components import followup_status_badge
from followup_config import get_followup_config, update_followup_config
from followup_scheduler import (
    get_due_followups, get_scheduled_followups, get_replied_followups,
    mark_replied, cancel_followups,
)
from followup_sender import send_single_followup, send_due_followups, send_single_followup_scheduled, send_due_followups_scheduled
from followup_generator import generate_followup
from email_sender import is_available, send_email, send_scheduled, get_token_status
from config import RESUME_PATH, TRANSCRIPT_PATH

st.title("🔄 Follow-Ups")

tab_dashboard, tab_settings, tab_outbox = st.tabs(["📅 Dashboard", "⚙️ Settings", "📨 Outbox"])


def _get_attachments():
    atts = []
    if os.path.isfile(RESUME_PATH):
        atts.append(RESUME_PATH)
    if os.path.isfile(TRANSCRIPT_PATH):
        atts.append(TRANSCRIPT_PATH)
    return atts if atts else None


with tab_dashboard:
    due = get_due_followups()
    scheduled = get_scheduled_followups()
    replied = get_replied_followups()
    cfg = get_followup_config()

    token_ok, token_msg = get_token_status()

    col1, col2, col3, col4, col5 = st.columns(5)
    col1.metric("🔴 Due Now", len(due))
    col2.metric("🟡 Scheduled", len(scheduled))
    col3.metric("🟢 Replied", len(replied))
    done_count = len([s for s in scheduled if (s.get("followup_count") or 0) >= cfg["max_followups"]])
    col4.metric("✅ Done", done_count)
    col5.metric("🔑 API Token", "✅ Active" if token_ok else "❌ None")

    st.markdown("---")

    if due:
        st.markdown("### Follow-Ups Due")
        attachments = _get_attachments()

        default_time = datetime.now().replace(hour=8, minute=0, second=0, microsecond=0) + timedelta(days=1)

        for inv in due:
            with st.expander(f"🔴 {inv['name']} — {inv.get('institution_name', '')}", expanded=False):
                st.markdown(f"**Email:** `{inv['email']}`")
                st.markdown(f"**Department:** {inv.get('department', '')}")
                st.markdown(f"**Initial email sent:** {inv.get('date_contacted', '—')}")
                st.markdown(f"**Follow-ups sent:** {inv.get('followup_count', 0)}")
                st.markdown(f"**Next follow-up due:** {inv.get('next_followup_date', '—')}")

                col1, col2, col3, col4 = st.columns(4)
                with col1:
                    if st.button("Send Now", key=f"due_send_{inv['id']}", type="primary"):
                        with st.spinner("Sending follow-up..."):
                            ok, msg = send_single_followup(inv["id"], attachments)
                        if ok:
                            st.success(msg)
                            st.rerun()
                        else:
                            st.error(msg)
                with col2:
                    if token_ok:
                        schedule_time = st.time_input(
                            "Schedule time",
                            value=default_time.time(),
                            key=f"due_time_{inv['id']}",
                            label_visibility="collapsed",
                        )
                        if st.button("📅 Schedule", key=f"due_sched_{inv['id']}"):
                            send_at = datetime.combine(default_time.date(), schedule_time)
                            with st.spinner("Scheduling..."):
                                ok, msg = send_single_followup_scheduled(inv["id"], send_at, attachments)
                            if ok:
                                st.success(msg)
                                st.rerun()
                            else:
                                st.error(msg)
                    else:
                        st.button("📅 Schedule (login required)", key=f"due_sched_{inv['id']}", disabled=True)
                with col3:
                    if st.button("Mark Replied", key=f"due_replied_{inv['id']}"):
                        mark_replied(inv["id"])
                        st.success("Marked as replied — no more follow-ups")
                        st.rerun()
                with col4:
                    if st.button("Cancel", key=f"due_cancel_{inv['id']}"):
                        cancel_followups(inv["id"])
                        st.success("Follow-ups cancelled")
                        st.rerun()

        st.markdown("---")

    if scheduled:
        st.markdown("### Scheduled Follow-Ups")
        for inv in scheduled:
            count = inv.get("followup_count") or 0
            next_date = inv.get("next_followup_date", "")
            is_due = next_date and next_date <= date.today().isoformat()
            status = "due" if is_due else "scheduled"

            with st.expander(f"{followup_status_badge(status)} {inv['name']} — {inv.get('institution_name', '')}", expanded=False):
                st.markdown(f"**Email:** `{inv['email']}`")
                st.markdown(f"**Follow-ups sent:** {count}/{cfg['max_followups']}")
                st.markdown(f"**Next follow-up:** {next_date}")

                col1, col2, col3 = st.columns(3)
                with col1:
                    if st.button("Send Now", key=f"sch_send_{inv['id']}"):
                        with st.spinner("Sending..."):
                            ok, msg = send_single_followup(inv["id"], _get_attachments())
                        if ok:
                            st.success(msg)
                            st.rerun()
                        else:
                            st.error(msg)
                with col2:
                    if st.button("Mark Replied", key=f"sch_replied_{inv['id']}"):
                        mark_replied(inv["id"])
                        st.success("Marked as replied")
                        st.rerun()
                with col3:
                    if st.button("Cancel", key=f"sch_cancel_{inv['id']}"):
                        cancel_followups(inv["id"])
                        st.success("Cancelled")
                        st.rerun()

    if replied:
        st.markdown("### Replied")
        for inv in replied:
            with st.expander(f"💬 {inv['name']} — {inv.get('institution_name', '')}", expanded=False):
                st.markdown(f"**Email:** `{inv['email']}`")
                st.markdown(f"**Follow-ups sent before reply:** {inv.get('followup_count', 0)}")

    if not due and not scheduled and not replied:
        st.info("No follow-ups yet. Send some initial emails first, then follow-ups will appear here.")

    st.markdown("---")
    st.markdown("### Bulk Actions")
    if due:
        attachments = _get_attachments()
        col1, col2 = st.columns(2)
        with col1:
            if st.button(f"Send All {len(due)} Due Follow-Ups Now", type="primary"):
                progress_bar = st.progress(0, text="Sending...")
                status_text = st.empty()

                def progress(i, total, name):
                    progress_bar.progress(i / total)
                    status_text.text(f"[{i}/{total}] {name}")

                sent, failed, skipped = send_due_followups(attachments, progress)
                st.success(f"Sent {sent}, failed {failed}, skipped {skipped}")
                st.rerun()
        with col2:
            if token_ok:
                bulk_time = st.time_input(
                    "Schedule all for",
                    value=default_time.time(),
                    key="bulk_sched_time",
                )
                if st.button(f"📅 Schedule All {len(due)} for Tomorrow"):
                    send_at = datetime.combine(default_time.date(), bulk_time)
                    progress_bar = st.progress(0, text="Scheduling...")
                    status_text = st.empty()

                    def progress2(i, total, name):
                        progress_bar.progress(i / total)
                        status_text.text(f"[{i}/{total}] {name}")

                    sent, failed, skipped = send_due_followups_scheduled(send_at, attachments, progress2)
                    st.success(f"Scheduled {sent}, failed {failed}, skipped {skipped}")
                    st.rerun()
            else:
                st.info("🔑 Login to Outlook to enable scheduled send")


with tab_settings:
    cfg = get_followup_config()

    st.markdown("### Follow-Up Settings")
    col1, col2 = st.columns(2)
    with col1:
        interval = st.number_input(
            "Days between follow-ups",
            min_value=3, max_value=30,
            value=cfg["interval_days"],
        )
    with col2:
        max_fu = st.number_input(
            "Max follow-ups per PI",
            min_value=1, max_value=5,
            value=cfg["max_followups"],
        )

    auto_send = st.checkbox("Auto-send follow-ups on app load", value=cfg["auto_send"])

    if st.button("Save Settings", type="primary"):
        update_followup_config(interval, max_fu, auto_send)
        st.success("Settings saved")


with tab_outbox:
    st.markdown("### Follow-Up Outbox")

    drafts = get_email_drafts()
    followup_drafts = [d for d in drafts if (d.get("followup_number") or 0) > 0]

    total = len(followup_drafts)
    pending = len([d for d in followup_drafts if d["status"] == "draft"])
    sent = len([d for d in followup_drafts if d["status"] == "sent"])
    failed = len([d for d in followup_drafts if d["status"] == "failed"])

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Total", total)
    col2.metric("Pending", pending)
    col3.metric("Sent", sent)
    col4.metric("Failed", failed)

    status_filter = st.selectbox("Filter", ["all", "draft", "sent", "failed"], key="fu_outbox_filter")
    filtered = followup_drafts if status_filter == "all" else [d for d in followup_drafts if d["status"] == status_filter]

    if not filtered:
        st.info("No follow-up drafts yet.")
    else:
        for d in filtered:
            status_icon = {"draft": "PENDING", "sent": "SENT", "failed": "FAIL"}.get(d["status"], "?")
            fu_num = d.get("followup_number", 0)
            with st.expander(f"[{status_icon}] FU#{fu_num} {d['recipient_name']} -> {d['recipient_email']}", expanded=False):
                st.markdown(f"**Status:** {d['status']}")
                st.markdown(f"**Subject:** {d.get('subject', '—')}")
                st.markdown(f"**Created:** {d.get('created_date', '—')}")
                if d.get("sent_date"):
                    st.markdown(f"**Sent:** {d['sent_date']}")
                st.text_area("Draft", d["draft_text"], height=250, key=f"fu_view_{d['id']}", disabled=True)

                if d["status"] == "draft":
                    col1, col2 = st.columns(2)
                    with col1:
                        if st.button("Send Now", key=f"fu_send_{d['id']}"):
                            attachments = _get_attachments()
                            with st.spinner("Sending..."):
                                ok, msg = send_email(
                                    d["recipient_name"], d["recipient_email"],
                                    d.get("subject", "Follow-up"),
                                    d["draft_text"], attachments,
                                )
                            if ok:
                                update_email_draft(d["id"], "sent", sent_date=date.today().isoformat())
                                st.success(f"Sent! {msg}")
                                st.rerun()
                            else:
                                st.error(f"Failed: {msg}")
                    with col2:
                        if st.button("Discard", key=f"fu_disc_{d['id']}"):
                            st.info("Discarded")
