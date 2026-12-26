import json
import os
import sys

import streamlit as st

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import config
from database import init_db

init_db()
st.title("Settings")
if config.CONFIG_ERROR:
    st.error(f"{config.CONFIG_ERROR} Fix or delete the file, then restart.")
    st.stop()
if st.session_state.pop("settings_saved", False):
    st.success("Saved. New drafts use this straight away. Drafts you already have keep their old text.")


def save(**changes):
    config.save_settings(**changes)
    st.session_state["settings_saved"] = True
    st.rerun()


st.subheader("About you")
with st.form("details"):
    left, right = st.columns(2)
    values = {
        "contact_name": left.text_input("Full name", "" if config.identity_problem() else config.CONTACT_NAME),
        "contact_email": right.text_input("School email", config.CONTACT_EMAIL),
        "sender_email": left.text_input("Email you will send from", config.SENDER_EMAIL),
        "test_email": right.text_input("Address for test emails", config.TEST_EMAIL,
                                       help="One of your own. A different one from your sending address lets you test replies too."),
        "student_year": left.text_input("Year", config.STUDENT_YEAR, placeholder="second-year"),
        "student_major": right.text_input("Major", config.STUDENT_MAJOR, placeholder="neuroscience"),
        "student_program": left.text_input("University", config.STUDENT_PROGRAM),
    }
    values["student_about"] = st.text_area(
        "One sentence about you, in your own words", config.STUDENT_ABOUT,
        placeholder="I currently volunteer in a hospital lab, where I help with data entry and literature searches.",
        help="Goes into every email exactly as you write it. This is what makes the email sound like you.")
    values["attach_transcript"] = st.checkbox("Attach my transcript as well as my resume", config.ATTACH_TRANSCRIPT,
                                              help="It shows your grades, so most people wait until someone asks for it.")
    if st.form_submit_button("Save details", type="primary"):
        bad = [v for k, v in values.items() if k.endswith("_email") and v.strip() and ("@" not in v or " " in v.strip())]
        if not values["contact_name"].strip():
            st.error("Your name is needed to sign the emails.")
        elif bad:
            st.error(f"This doesn't look like an email address: {bad[0]}")
        else:
            save(**values)

if config.DEMO:
    st.info("Email settings are switched off in the demo.")
    st.stop()

st.subheader("Email account")
transports = {"gmail": "Gmail", "outlook_browser": "Outlook on the web"}
choice = st.radio("Send with", list(transports), format_func=transports.get, horizontal=True,
                  index=list(transports).index(config.EMAIL_TRANSPORT) if config.EMAIL_TRANSPORT in transports else 0)
if choice != config.EMAIL_TRANSPORT and st.button("Use this account"):
    save(email_transport=choice)
if config.EMAIL_TRANSPORT == "gmail":
    have_file = os.path.isfile(config.GMAIL_CREDENTIALS_PATH)
    st.markdown(":green[:material/check_circle:] Google sign-in file added" if have_file else "Gmail needs a sign-in file from Google, once.")
    with st.expander("How to get the file (about 10 minutes)", expanded=False):
        st.markdown(
            "1. Open [Google Cloud](https://console.cloud.google.com) with the Gmail account you will send from.\n"
            "2. Create a project called ResearchScout and select it.\n"
            "3. Search for **Gmail API** and enable it.\n"
            "4. Search for **Google Auth Platform**, click **Get started**, and choose **External**.\n"
            "5. Under **Audience**, add your own Gmail address as a test user.\n"
            "6. Under **Clients**, create a client of type **Desktop app** and download its JSON file.\n"
            "7. Add that file below.\n\n"
            "Google signs you out every 7 days while the project is in **Testing**, so you would sign in again each week. "
            "To avoid that, open **Audience** and click **Publish app**, then sign in once more. Google will warn that the app is "
            "unverified. That is expected, because it is your own copy. If the button is greyed out, the weekly sign-in is fine.")
    upload = st.file_uploader("Google sign-in file (JSON)", type=["json"], key="google_file")
    if upload and st.session_state.get("google_saved") != upload.file_id:
        try:
            client = json.loads(upload.getvalue().decode("utf-8-sig"))
            valid = {"client_id", "client_secret"} <= set(client["installed"])
        except (ValueError, KeyError, TypeError):
            valid = False
        if not valid:
            st.error("This isn't a Desktop app sign-in file. In step 6, choose Desktop app and download the JSON again.")
        else:
            os.makedirs(os.path.dirname(config.GMAIL_CREDENTIALS_PATH), exist_ok=True)
            with open(config.GMAIL_CREDENTIALS_PATH, "wb") as f:
                f.write(upload.getvalue())
            st.session_state["google_saved"] = upload.file_id
            st.rerun()
    if have_file:
        st.caption("Next: open Emails, then the Email account tab, and sign in.")

st.subheader("Sending")
modes = {"practice": "Practice: nothing is sent", "test": "Test: every email goes to me instead", "live": "On: emails go to researchers"}
current = "practice" if config.DRY_RUN else "test" if config.TEST_MODE else "live"
mode = st.radio("When I press Send", list(modes), format_func=modes.get, index=list(modes).index(current))
sure = True
if mode == "live" and current != "live":
    st.warning("Emails will reach real people and can't be unsent. Mark everyone you've already emailed first.")
    sure = st.checkbox("I've sent myself a test, and I'm ready to email researchers")
if mode == "test" and not config.TEST_EMAIL:
    st.warning("Add your address for test emails above first.")
    sure = False
if mode != current and st.button("Change sending mode", type="primary", disabled=not sure):
    save(dry_run=mode == "practice", test_mode=mode == "test")
left, right = st.columns(2)
per_day = left.number_input("Most emails per day", 1, 50, min(50, max(1, int(config.MAX_EMAILS_PER_DAY))))
per_hour = right.number_input("Most emails per hour", 1, 20, min(20, max(1, int(config.MAX_EMAILS_PER_HOUR))))
if (per_day, per_hour) != (config.MAX_EMAILS_PER_DAY, config.MAX_EMAILS_PER_HOUR) and st.button("Save limits"):
    save(max_emails_per_day=int(per_day), max_emails_per_hour=int(per_hour))
