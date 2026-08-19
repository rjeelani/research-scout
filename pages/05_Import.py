import streamlit as st
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from outlook_import import import_outlook_csv

st.title("📥 Import Outlook Sent Emails")
st.markdown(
    """
Upload a CSV export of your Outlook **Sent Items** to automatically mark PIs as already contacted.

### How to export from Outlook:
1. Go to **Sent Items** folder
2. **File → Open & Export → Import/Export**
3. Choose **Export to a file → Comma Separated Values (CSV)**
4. Select the **Sent Items** folder
5. Save the CSV file
    """
)

uploaded_file = st.file_uploader("Choose an Outlook CSV file", type="csv")

if uploaded_file is not None:
    content = uploaded_file.read().decode("utf-8-sig")

    st.subheader("Preview")
    lines = content.split("\n")
    preview_lines = min(5, len(lines))
    st.text("\n".join(lines[:preview_lines]))

    if st.button("🚀 Import and Mark Contacted", type="primary"):
        with st.spinner("Processing..."):
            matched, total = import_outlook_csv(content)

        if matched > 0:
            st.success(f"✅ Matched and marked **{matched}** PIs as contacted (out of {total} email entries).")
        else:
            st.warning(f"No matches found among {total} email entries. The PIs you emailed may not be in our database yet — run Discovery first and try again.")

        if matched > 0:
            st.balloons()

st.markdown("---")
st.caption("The importer matches email addresses from your sent items against the PI database. Only exact email matches are marked as contacted.")
