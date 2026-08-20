import streamlit as st
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from database import get_institution_counts, get_lab_status_summary, get_source_summary
from scraper import run_discovery

st.title("🔍 Discover PIs")
st.markdown("Run web scrapers to find research-stream PIs and check if they accept undergraduate students.")

col1, col2 = st.columns(2)
try:
    counts = get_institution_counts()
    if counts:
        total = sum(c["count"] for c in counts)
        col1.metric("Total PIs in DB", total)
        col2.metric("Institutions", len(counts))
    else:
        col1.metric("Total PIs in DB", 0)
        col2.metric("Institutions", 0)
except Exception:
    col1.metric("Total PIs in DB", 0)
    col2.metric("Institutions", 0)

st.subheader("Lab Status Breakdown")
try:
    ls = get_lab_status_summary()
    col1, col2, col3 = st.columns(3)
    col1.metric("🟢 Accepting Students", ls.get("accepting", 0))
    col2.metric("🟡 Unknown", ls.get("unknown", 0))
    col3.metric("🔴 Full", ls.get("full", 0))
except Exception:
    pass

st.subheader("Source Breakdown")
try:
    ss = get_source_summary()
    for src, cnt in ss.items():
        label = {"department": "📋 Department Pages", "usra": "🎓 USRA Lists", "hospital": "🏥 Hospital Programs"}.get(src, src)
        st.markdown(f"- {label}: **{cnt}**")
except Exception:
    pass

st.subheader("By Institution")
try:
    counts = get_institution_counts()
    for c in counts:
        st.markdown(f"- {c['name']}: **{c['count']}** PIs")
except Exception:
    pass

st.subheader("Email Verification")
try:
    from scraper.email_verifier import get_verification_summary
    vs = get_verification_summary()
    col1, col2, col3 = st.columns(3)
    col1.metric("Emails Found", vs["total_with_email"])
    col2.metric("No Email", vs["total_no_email"])
    col3.metric("Profile URLs", vs["total_with_profile"])
    if vs["by_status"]:
        for status, count in vs["by_status"].items():
            label = {"exact": "✅ Exact match", "initials": "✅ Initials", "partial": "⚠️ Partial", "unverified": "❓ Unverified"}.get(status, status)
            st.markdown(f"- {label}: **{count}**")
except Exception:
    pass

st.markdown("---")

if st.button("🚀 Run Full Discovery", type="primary", use_container_width=True):
    progress_bar = st.progress(0, text="Starting...")
    status_text = st.empty()

    def callback(msg, progress):
        status_text.text(msg)
        progress_bar.progress(progress)

    with st.spinner("Running discovery pipeline — this may take several minutes..."):
        total = run_discovery(progress_callback=callback)
    st.success(f"Discovery complete! Found {total} investigators.")
    st.balloons()

st.markdown("---")
st.caption("Pipeline: Scrape dept pages → Filter research-stream → Enrich profiles → Verify emails against profiles → Check lab websites → Import USRA lists → Find hospital programs → PubMed enrichment")
