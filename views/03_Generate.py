import os
import sys

import streamlit as st

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import config
import email_sender
import ollama_client
from components import DRAFT_LABELS, render_draft
from database import (
    clear_email_drafts, count_email_drafts, get_email_drafts, get_investigators, get_latest_student_profile, has_existing_draft,
    init_db,
)
from email_generator import draft_for_investigator
from orchestrator import auto_generate_and_send
from sending import global_block, needs_individual_review, recipient_block, send_many

init_db()
st.title("Emails")

blocked = global_block()
if blocked:
    st.info(f"Sending is off: {blocked}")
if config.TEST_MODE:
    st.warning(f"Test mode: every email goes to {config.TEST_EMAIL or '(no test_email set)'} instead of the professor.")

tab_drafts, tab_outbox, tab_connect = st.tabs(["Write drafts", "Outbox", "Email account"])

with tab_drafts:
    # Only worth showing to someone who has it.
    use_llm = ollama_client.is_available() and st.checkbox("Write with the local AI model (Ollama)", value=config.USE_OLLAMA)
    profile = get_latest_student_profile()
    if not profile:
        st.warning("Fill in the Profile page first, so drafts can mention your skills and interests.")

    st.markdown("### Best matches")
    how_many = st.number_input("How many new drafts", min_value=1, max_value=50, value=10)
    if st.button("Draft emails to my best matches", type="primary", disabled=not profile):
        with st.spinner("Writing drafts..."):
            result = auto_generate_and_send(max_emails=how_many, use_ollama=use_llm, dry_run=True)
        if "error" in result:
            st.error(result["error"])
        else:
            st.success(f"{result['generated']} drafts written. Read them in the Outbox tab.")
            if result["generated"] < how_many:
                st.info("That's everyone who fits your interests and has an email address so far. "
                        "'Update my matches' on the Discover page looks for more.")

    st.markdown("### People you approved")
    approved = get_investigators(status="approved")
    with_email = [inv for inv in approved if inv.get("email")]
    st.caption(f"{len(approved)} approved, {len(approved) - len(with_email)} without an email address")
    undrafted = [inv for inv in with_email if not has_existing_draft(inv["id"])]
    if undrafted and st.button(f"Draft emails to the {len(undrafted)} without one"):
        with st.spinner("Writing drafts..."):
            written = sum(bool(draft_for_investigator(inv, profile, use_llm)) for inv in undrafted)
        st.success(f"{written} drafts ready in the Outbox tab")
    for inv in with_email[:50]:
        col1, col2 = st.columns([4, 1])
        col1.markdown(f"**{inv['name']}**, {inv.get('department') or ''} (`{inv['email']}`)")
        if col2.button("Write draft" if inv in undrafted else "Rewrite draft", key=f"gen_{inv['id']}"):
            draft_id = draft_for_investigator(inv, profile, use_llm)
            st.success("Draft ready in the Outbox tab") if draft_id else st.info("Already emailed")

with tab_outbox:
    columns = st.columns(4)
    for column, (label, status) in zip(columns, (("Waiting", "draft"), ("Sent", "sent"), ("Failed", "failed"),
                                                 ("Check whether sent", "needs_review"))):
        column.metric(label, count_email_drafts(status))

    choice = st.selectbox("Show", list(DRAFT_LABELS), format_func=DRAFT_LABELS.get, key="outbox_filter")
    drafts = [d for d in get_email_drafts(choice) if not d["followup_number"]]

    if choice == "draft" and drafts:
        ready = [d["id"] for d in drafts if not recipient_block(d) and not needs_individual_review(d)]
        if len(ready) < len(drafts):
            st.caption(f"{len(drafts) - len(ready)} of these need a closer look (⚠️) and are left out of the bulk button.")
        confirm = st.checkbox(f"I have read and saved these {len(ready)} drafts and want to send them", key="confirm_all")
        if st.button(f"Send {len(ready)} emails", disabled=not confirm or bool(blocked) or not ready):
            bar = st.progress(0.0)
            results = send_many(ready, progress=lambda i, total, r: bar.progress(i / total, text=r.message))
            st.session_state["send_report"] = [r.message for r in results.values() if not r.ok]
            st.session_state["send_count"] = sum(r.ok for r in results.values())
            st.rerun()
        if st.button("Delete unsent drafts"):
            clear_email_drafts()
            st.rerun()
    if "send_count" in st.session_state:
        st.success(f"{st.session_state.pop('send_count')} sent")
        for message in dict.fromkeys(st.session_state.pop("send_report", [])):
            st.warning(message)

    if choice != "bounced" and count_email_drafts("bounced"):
        st.warning(f"Bounced emails: {count_email_drafts('bounced')}. Choose Bounced above to enter another address.")
    if not drafts:
        st.info("Nothing here.")
    per_page = 20
    page = st.number_input("Page", 1, max(1, -(-len(drafts) // per_page)), 1) if len(drafts) > per_page else 1
    for draft in drafts[(page - 1) * per_page:page * per_page]:
        render_draft(draft, blocked)

with tab_connect:
    if config.DEMO:
        st.info("Connecting an email account is switched off in the demo.")
        st.stop()
    st.markdown(f"**Sending through:** {email_sender.describe_transport()}")
    if email_sender.is_available():
        st.success("Set up")
    elif email_sender.sign_in_expired():
        st.error("Google signed you out, which happens every 7 days while your Google project is in Testing. "
                 "Sign in again below. The Settings page explains how to avoid it.")
    else:
        st.warning("Not connected yet")
    if config.EMAIL_TRANSPORT == "outlook_browser":
        st.caption("Opens a separate Chrome profile. Sign in, wait for your inbox, then close that window.")
        if st.button("Sign in to Outlook"):
            from browser_email import open_browser
            ok, message = open_browser()
            st.info(message) if ok else st.error(message)
    else:
        if not os.path.isfile(config.GMAIL_CREDENTIALS_PATH):
            st.info("First add your Google sign-in file on the Settings page.")
        if st.button("Sign in to Gmail", disabled=not os.path.isfile(config.GMAIL_CREDENTIALS_PATH)):
            from gmail_sender import setup_oauth
            outcome = setup_oauth()
            ok, message = outcome if isinstance(outcome, tuple) else (bool(outcome), "")
            st.success("Connected") if ok else st.error(message or "Sign-in did not finish")

    st.markdown("### Test email")
    if not config.TEST_EMAIL:
        st.info("Add your address for test emails on the Settings page first.")
    elif st.button(f"Send a test to {config.TEST_EMAIL}", disabled=not email_sender.is_available()):
        with st.spinner("Sending..."):
            ok, message = email_sender.send_email(
                config.CONTACT_NAME, config.TEST_EMAIL, "ResearchScout test",
                "This is a test from ResearchScout. Your attachments should be included.", config.get_attachments())
        st.success(message) if ok else st.error(message)
