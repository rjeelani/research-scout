import os
import sys

import streamlit as st

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from database import get_connection, init_db
from email_discovery import _is_institutional_email
from outlook_import import import_outlook_csv, mark_already_emailed, parse_outlook_csv

init_db()
st.title("Already emailed")
st.markdown("Add everyone you've contacted outside this app. They will never be drafted or emailed as a new contact.")

pasted = st.text_area("Names or email addresses, one per line", height=180,
                      placeholder="jane.smith@sickkids.ca\nDr. Ahmed Khan")
if st.button("Mark as already emailed", type="primary", disabled=not pasted.strip()):
    marked, unknown = mark_already_emailed(pasted)
    if marked:
        st.success(f"Marked: {', '.join(marked)}")
    if unknown:
        st.info(f"Not in your list yet: {', '.join(unknown)}. These are saved and checked again after every search. "
                "If you only pasted an address, add the person's full name too, so they can be recognised either way.")

with st.expander("Import a CSV from the Outlook desktop app"):
    st.markdown("In Outlook: **File**, **Open & Export**, **Import/Export**, **Export to a file**, "
                "**Comma Separated Values**, then choose **Sent Items**.")
    uploaded = st.file_uploader("Outlook CSV", type="csv")
    if uploaded and st.button("Import this file"):
        content = uploaded.getvalue().decode("utf-8-sig", errors="replace")
        matched, total = import_outlook_csv(content)
        # Also by name, and keep university and hospital addresses for people a later search finds.
        addresses = "\n".join(c["email"] for c in parse_outlook_csv(content) if _is_institutional_email(c["email"]))
        matched = max(matched, len(mark_already_emailed(addresses)[0]))
        st.success(f"{matched} people marked, from {total} emails") if matched else \
            st.warning(f"None of the {total} emails went to someone in your list.")

conn = get_connection()
rows = conn.execute("""SELECT i.name, inst.name AS place, p.date_contacted FROM pipeline_status p
    JOIN investigators i ON i.id = p.investigator_id LEFT JOIN institutions inst ON inst.id = i.institution_id
    WHERE p.status IN ('contacted', 'replied') ORDER BY p.date_contacted DESC""").fetchall()
conn.close()
if rows:
    st.subheader(f"{len(rows)} people marked as emailed")
    st.dataframe([{"Name": r["name"], "Where": r["place"], "Date recorded": r["date_contacted"]} for r in rows],
                 hide_index=True, width="stretch")
