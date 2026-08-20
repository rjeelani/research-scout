import streamlit as st
import sys
import os
import shutil
import time
from datetime import date, datetime, timedelta
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from database import (
    get_investigators, get_publications,
    update_pipeline_status, get_email_drafts, insert_email_draft,
    update_email_draft, count_email_drafts, clear_email_drafts,
)
from email_generator import generate_email
from email_sender import (
    is_available, send_batch, send_email, send_test_email,
    send_scheduled, get_token_status,
)
from browser_email import open_browser, disconnect as sender_disconnect
from outlook_send import open_eml_folder, EML_DIR
from config import (
    USE_OLLAMA, OLLAMA_MODEL,
    RESUME_PATH, TRANSCRIPT_PATH, TEST_EMAIL,
    FOLLOWUP_INTERVAL_DAYS, FOLLOWUP_MAX,
    CONTACT_FIRST_NAME,
)
from followup_scheduler import schedule_initial_followup
from followup_config import get_followup_config
from matching import match_student_to_professors
from orchestrator import auto_generate_and_send, get_orchestrator_status

st.title("📧 Email Center")

tab_connect, tab_drafts, tab_outbox = st.tabs(["🔗 Connect", "📝 Drafts", "📨 Outbox"])


def _get_attachments():
    atts = []
    if os.path.isfile(RESUME_PATH):
        atts.append(RESUME_PATH)
    if os.path.isfile(TRANSCRIPT_PATH):
        atts.append(TRANSCRIPT_PATH)
    return atts if atts else None


def _has_attachments():
    return os.path.isfile(RESUME_PATH) and os.path.isfile(TRANSCRIPT_PATH)


with tab_connect:
    try:
        from browser_email import is_logged_in
        logged_in = is_logged_in()
    except Exception:
        logged_in = False
    account = None
    if logged_in:
        try:
            from email_sender import get_account_email
            account = get_account_email()
        except Exception:
            pass

    st.markdown("### Attachments")
    col1, col2 = st.columns(2)
    with col1:
        resume_uploaded = st.file_uploader("Resume (PDF)", type=["pdf"], key="resume_upload")
        if resume_uploaded:
            os.makedirs(os.path.dirname(RESUME_PATH), exist_ok=True)
            with open(RESUME_PATH, "wb") as f:
                f.write(resume_uploaded.read())
        if os.path.isfile(RESUME_PATH):
            st.success("Resume uploaded")
            if st.button("Remove resume", key="rm_resume"):
                os.remove(RESUME_PATH)
                st.rerun()
        else:
            st.warning("No resume uploaded")
    with col2:
        transcript_uploaded = st.file_uploader("Transcript (PDF)", type=["pdf"], key="transcript_upload")
        if transcript_uploaded:
            os.makedirs(os.path.dirname(TRANSCRIPT_PATH), exist_ok=True)
            with open(TRANSCRIPT_PATH, "wb") as f:
                f.write(transcript_uploaded.read())
        if os.path.isfile(TRANSCRIPT_PATH):
            st.success("Transcript uploaded")
            if st.button("Remove transcript", key="rm_transcript"):
                os.remove(TRANSCRIPT_PATH)
                st.rerun()
        else:
            st.warning("No transcript uploaded")

    st.markdown("---")
    st.markdown("### Test Email")
    st.caption(f"Send a test email to **{TEST_EMAIL}** with your PDFs attached")

    if not logged_in:
        st.warning("You must log in to Outlook first. Close ALL Chrome windows, then click 'Open Outlook to Login' below.")
    else:
        if st.button("Send Test Email", type="primary"):
            attachments = _get_attachments()
            body = (
                f"Hi {CONTACT_FIRST_NAME},\n\n"
                "This is a test email from ResearchScout.\n\n"
                f"Attachments: {'Yes (' + str(len(attachments)) + ' files)' if attachments else 'None'}\n\n"
                "Best regards,\nResearchScout"
            )
            with st.spinner("Sending via Outlook Web..."):
                try:
                    from browser_email import send_email as be_send
                    ok, msg = be_send(TEST_EMAIL, "ResearchScout Test", body, attachments)
                    st.write(f"**browser_email result:** ok={ok}, msg={msg}")
                except Exception as e:
                    st.error(f"browser_email exception: {e}")
                    import traceback
                    st.code(traceback.format_exc())
                    ok = False
                    msg = str(e)
            if not ok:
                with st.spinner("Saving as .eml fallback..."):
                    from outlook_send import send_email as eml_send
                    ok2, msg2 = eml_send(CONTACT_FIRST_NAME, TEST_EMAIL, "ResearchScout Test", body, attachments)
                if ok2:
                    st.warning(f"Fell back to .eml: {msg2}")
                else:
                    st.error(f"Both methods failed. Browser: {msg} | EML: {msg2}")

    st.markdown("---")
    st.markdown("### Outlook Connection")

    if logged_in and account:
        st.success(f"Connected as: **{account}**")
    elif logged_in:
        st.success("Connected (session active)")
    else:
        st.warning("Not logged in to Outlook")

    st.caption("Steps: (1) Close ALL Chrome windows (2) Click 'Open Outlook to Login' (3) Log in to OWA (4) Close that Chrome window (5) Come back here and send")

    col1, col2 = st.columns(2)
    with col1:
        if st.button("Open Outlook to Login", use_container_width=True):
            ok, msg = open_browser()
            if ok:
                st.info("Browser opened. Log in with your UofT email, then CLOSE the browser window.")
            else:
                st.error(f"Failed: {msg}")

    with col2:
        if logged_in and st.button("Disconnect", use_container_width=True):
            sender_disconnect()
            st.success("Disconnected")
            st.rerun()


with tab_drafts:
    use_llm = st.checkbox("Use Ollama for personalized questions", value=USE_OLLAMA, key="draft_llm")
    if use_llm:
        st.caption(f"Using model: {OLLAMA_MODEL}")
    else:
        st.caption("Using template-based questions")

    approved = get_investigators(status="approved")

    if not approved:
        st.info("No approved PIs. Go to Review page and approve some PIs first.")
    else:
        col1, col2, col3 = st.columns([3, 1, 1])
        with col1:
            st.markdown(f"**{len(approved)}** PIs ready for email generation")
        with col2:
            has_att = _has_attachments()
            if st.button("Generate for All", type="primary"):
                skipped = 0
                for inv in approved:
                    if inv.get("email"):
                        pubs = get_publications(inv["id"])
                        subject, body, _confidence = generate_email(
                            inv["name"], inv.get("title"),
                            inv.get("keywords"), inv.get("research_summary"),
                            pubs, department=inv.get("department", ""),
                            use_ollama=use_llm,
                            has_attachments=has_att,
                        )
                        update_pipeline_status(inv["id"], "approved", email_draft=body)
                        insert_email_draft({
                            "recipient_type": "investigator",
                            "recipient_id": inv["id"],
                            "recipient_name": inv["name"],
                            "recipient_email": inv.get("email", ""),
                            "draft_text": body,
                            "subject": subject,
                            "status": "draft",
                        })
                    else:
                        skipped += 1
                st.success(f"Generated drafts for {len(approved) - skipped} PIs ({skipped} skipped, no email)")
                st.rerun()
        with col3:
            if count_email_drafts() > 0:
                if st.button("Clear All Drafts"):
                    clear_email_drafts()
                    emails_dir = EML_DIR
                    if os.path.exists(emails_dir):
                        for f in os.listdir(emails_dir):
                            if f.endswith(".eml"):
                                os.remove(os.path.join(emails_dir, f))
                    st.success("All drafts cleared")
                    st.rerun()

        for inv in approved:
            label = f"{inv['name']} — {inv.get('institution_name', '')}"
            if not inv.get("email"):
                label += " (no email)"
            with st.expander(label, expanded=False):
                st.markdown(f"**Department:** {inv.get('department', '')}")
                st.markdown(f"**Email:** `{inv.get('email', '') or '—'}`")
                ls = inv.get("lab_status", "unknown")
                src = inv.get("source", "department")
                st.markdown(f"**Lab:** {ls} | **Source:** {src}")

                pubs = get_publications(inv["id"])

                if st.button(f"Generate", key=f"gen_{inv['id']}"):
                    with st.spinner("Generating email..."):
                        pubs = get_publications(inv["id"])
                        subject, body, _confidence = generate_email(
                            inv["name"], inv.get("title"),
                            inv.get("keywords"), inv.get("research_summary"),
                            pubs, department=inv.get("department", ""),
                            use_ollama=use_llm,
                            has_attachments=has_att,
                        )
                        st.session_state[f"draft_{inv['id']}"] = body
                        st.session_state[f"subject_{inv['id']}"] = subject
                        update_pipeline_status(inv["id"], "approved", email_draft=body)

                draft_key = f"draft_{inv['id']}"
                if draft_key in st.session_state:
                    draft = st.session_state[draft_key]
                    edited = st.text_area("Edit draft:", draft, height=300, key=f"edit_{inv['id']}")

                    token_ok, token_msg = get_token_status()

                    col1, col2, col3, col4, col5 = st.columns([1, 1, 1, 1, 1])
                    with col1:
                        if st.button("Save .eml", key=f"save_{inv['id']}"):
                            attachments = _get_attachments()
                            subject = st.session_state.get(f"subject_{inv['id']}", "Research inquiry")
                            update_pipeline_status(inv["id"], "approved", email_draft=edited)
                            insert_email_draft({
                                "recipient_type": "investigator",
                                "recipient_id": inv["id"],
                                "recipient_name": inv["name"],
                                "recipient_email": inv.get("email", ""),
                                "draft_text": edited,
                                "subject": subject,
                                "status": "draft",
                            })
                            st.success("Saved!")
                            del st.session_state[draft_key]
                            st.rerun()
                    with col2:
                        if st.button("Send Now", key=f"sendnow_{inv['id']}", type="primary"):
                            attachments = _get_attachments()
                            subject = st.session_state.get(f"subject_{inv['id']}", "Research inquiry")
                            with st.spinner("Sending via Outlook Web..."):
                                ok, msg = send_email(
                                    inv["name"], inv.get("email", ""),
                                    subject, edited, attachments,
                                )
                            if ok:
                                update_pipeline_status(inv["id"], "contacted", date_contacted=date.today().isoformat(), email_draft=edited)
                                insert_email_draft({
                                    "recipient_type": "investigator",
                                    "recipient_id": inv["id"],
                                    "recipient_name": inv["name"],
                                    "recipient_email": inv.get("email", ""),
                                    "draft_text": edited,
                                    "status": "sent",
                                })
                                cfg = get_followup_config()
                                schedule_initial_followup(inv["id"], date.today().isoformat(), cfg["interval_days"], cfg["max_followups"])
                                st.success(f"Sent! {msg}")
                                del st.session_state[draft_key]
                                st.rerun()
                            else:
                                st.error(f"Failed: {msg}")
                    with col3:
                        if token_ok:
                            default_sched = datetime.now().replace(hour=8, minute=0, second=0, microsecond=0) + timedelta(days=1)
                            sched_time = st.time_input(
                                "Schedule",
                                value=default_sched.time(),
                                key=f"sched_time_{inv['id']}",
                                label_visibility="collapsed",
                            )
                            if st.button("📅 Schedule", key=f"sched_{inv['id']}"):
                                send_at = datetime.combine(default_sched.date(), sched_time)
                                attachments = _get_attachments()
                                subject = st.session_state.get(f"subject_{inv['id']}", "Research inquiry")
                                with st.spinner("Scheduling..."):
                                    ok, msg = send_scheduled(
                                        inv["name"], inv.get("email", ""),
                                        subject, edited, send_at, attachments,
                                    )
                                if ok:
                                    update_pipeline_status(inv["id"], "contacted", date_contacted=date.today().isoformat(), email_draft=edited)
                                    insert_email_draft({
                                        "recipient_type": "investigator",
                                        "recipient_id": inv["id"],
                                        "recipient_name": inv["name"],
                                        "recipient_email": inv.get("email", ""),
                                        "draft_text": edited,
                                        "status": "sent",
                                    })
                                    cfg = get_followup_config()
                                    schedule_initial_followup(inv["id"], date.today().isoformat(), cfg["interval_days"], cfg["max_followups"])
                                    st.success(f"Scheduled! {msg}")
                                    del st.session_state[draft_key]
                                    st.rerun()
                                else:
                                    st.error(f"Failed: {msg}")
                        else:
                            st.button("📅 Schedule (login required)", key=f"sched_{inv['id']}", disabled=True)
                    with col4:
                        st.caption("⚠️ Does NOT send email")
                        if st.button("✓ Mark Sent", key=f"sent_{inv['id']}"):
                            subject = st.session_state.get(f"subject_{inv['id']}", "Research inquiry")
                            update_pipeline_status(inv["id"], "contacted", date_contacted=date.today().isoformat(), email_draft=edited)
                            insert_email_draft({
                                "recipient_type": "investigator",
                                "recipient_id": inv["id"],
                                "recipient_name": inv["name"],
                                "recipient_email": inv.get("email", ""),
                                "draft_text": edited,
                                "subject": subject,
                                "status": "sent",
                            })
                            cfg = get_followup_config()
                            schedule_initial_followup(inv["id"], date.today().isoformat(), cfg["interval_days"], cfg["max_followups"])
                            st.success("Marked as sent!")
                            del st.session_state[draft_key]
                            st.rerun()
                    with col5:
                        if st.button("Discard", key=f"disc_{inv['id']}"):
                            del st.session_state[draft_key]
                            st.rerun()


with tab_outbox:
    st.markdown("### Email Outbox")

    draft_count = count_email_drafts()
    pending_count = count_email_drafts("draft")
    sent_count = count_email_drafts("sent")
    failed_count = count_email_drafts("failed")

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Total", draft_count)
    col2.metric("Pending", pending_count)
    col3.metric("Sent", sent_count)
    col4.metric("Failed", failed_count)

    status_filter = st.selectbox("Filter", ["all", "draft", "sent", "failed"], key="outbox_filter")
    drafts = get_email_drafts(status=None if status_filter == "all" else status_filter)

    if pending_count > 0 and status_filter in ("all", "draft"):
        attachments = _get_attachments()
        col1, col2 = st.columns(2)
        with col1:
            if st.button("Send All via Browser", type="primary"):
                pending_ids = [d["id"] for d in drafts if d["status"] == "draft"]
                if not pending_ids:
                    st.info("No pending drafts")
                else:
                    progress_bar = st.progress(0, text="Sending...")
                    status_text = st.empty()

                    def progress(i, total, name, ok):
                        progress_bar.progress(i / total)
                        status_text.text(f"[{i}/{total}] {'OK' if ok else 'FAIL'} {name}")

                    sent, failed, remaining = send_batch(pending_ids, progress, attachments)
                    st.success(f"Sent {sent} emails ({failed} failed, {remaining} remaining)")
                    st.rerun()
        with col2:
            if st.button("Save All as .eml Files"):
                from outlook_send import send_batch as eml_batch
                pending_ids = [d["id"] for d in drafts if d["status"] == "draft"]
                if not pending_ids:
                    st.info("No pending drafts")
                else:
                    progress_bar = st.progress(0, text="Saving...")
                    status_text = st.empty()

                    def progress2(i, total, name, ok):
                        progress_bar.progress(i / total)
                        status_text.text(f"[{i}/{total}] {'OK' if ok else 'FAIL'} {name}")

                    sent, failed, remaining = eml_batch(pending_ids, progress2, attachments)
                    st.success(f"Saved {sent} .eml files ({failed} failed)")
                    st.rerun()

    if not drafts:
        st.info("No drafts in outbox yet. Generate some from the Drafts tab.")
    else:
        for d in drafts:
            status_icon = {"draft": "PENDING", "sent": "SENT", "failed": "FAIL"}.get(d["status"], "?")
            with st.expander(f"[{status_icon}] {d['recipient_name']} -> {d['recipient_email']}", expanded=False):
                st.markdown(f"**Status:** {d['status']}")
                st.markdown(f"**Created:** {d.get('created_date', '—')}")
                if d.get("sent_date"):
                    st.markdown(f"**Sent:** {d['sent_date']}")
                st.text_area("Draft", d["draft_text"], height=250, key=f"view_{d['id']}", disabled=True)
                if d["status"] == "draft":
                    col1, col2 = st.columns(2)
                    with col1:
                        if st.button("Send Now", key=f"send_{d['id']}"):
                            attachments = _get_attachments()
                            with st.spinner("Sending via Outlook Web..."):
                                ok, msg = send_email(
                                    d["recipient_name"], d["recipient_email"],
                                    "Research opportunity inquiry",
                                    d["draft_text"],
                                    attachments,
                                )
                            if ok:
                                update_email_draft(d["id"], "sent", sent_date=time.strftime("%Y-%m-%d %H:%M:%S"))
                                st.success(f"Sent! {msg}")
                                st.rerun()
                            else:
                                st.error(f"Failed: {msg}")
                    with col2:
                        if st.button("Save .eml", key=f"eml_{d['id']}"):
                            attachments = _get_attachments()
                            from outlook_send import send_email as eml_send
                            ok, msg = eml_send(
                                d["recipient_name"], d["recipient_email"],
                                "Research opportunity inquiry",
                                d["draft_text"],
                                attachments,
                            )
                            if ok:
                                update_email_draft(d["id"], "sent")
                                st.success(f"Saved! {msg}")
                                st.rerun()
                            else:
                                st.error(f"Failed: {msg}")
                elif d["status"] == "sent":
                    if st.button("⚠️ Mark as Failed (didn't actually send)", key=f"fail_{d['id']}"):
                        update_email_draft(d["id"], "failed")
                        st.success("Marked as failed")
                        st.rerun()
