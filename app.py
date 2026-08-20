import streamlit as st
import sys
import os
sys.path.insert(0, os.path.dirname(__file__))

from database import init_db
from config import CONTACT_NAME, STUDENT_PROGRAM, STUDENT_MAJOR

st.set_page_config(
    page_title="ResearchScout — Research Opportunity Pipeline",
    page_icon="🔬",
    layout="wide",
    initial_sidebar_state="expanded",
)

init_db()

st.sidebar.title("🔬 ResearchScout")
st.sidebar.markdown("PI discovery & cold email pipeline")
st.sidebar.markdown("---")
st.sidebar.markdown(f"**{CONTACT_NAME}**")
st.sidebar.markdown(f"{STUDENT_PROGRAM or 'Undergraduate'} — {STUDENT_MAJOR or 'Open to research opportunities'}")
st.sidebar.markdown("---")

st.sidebar.markdown(
    """
### Navigation
Use the sidebar pages to:
1. **🔍 Discover** — Scrape faculty directories
2. **⭐ Review** — Approve/reject PIs
3. **📧 Generate** — Create email drafts
4. **📊 Tracker** — View full pipeline
5. **📥 Import** — Import Outlook sent emails
6. **🔄 Follow-Ups** — Manage follow-up emails
7. **📈 Analytics** — Performance metrics & A/B tests
    """
)

st.sidebar.markdown("---")
st.sidebar.caption("v1.0 — ResearchScout pipeline")

st.title("🔬 ResearchScout")
st.markdown(
    """
Welcome to **ResearchScout** — your automated research opportunity finder.

This tool discovers Principal Investigators (PIs) across UofT campuses and
affiliated hospitals, scores them by relevance to your research background,
and generates personalized cold email drafts.

### Quick Start
1. **Discover** → Run scrapers to find PIs
2. **Review** → Approve/reject/mark contacted
3. **Generate** → Create email drafts (template or Ollama-powered)
4. **Tracker** → Monitor your full pipeline
5. **Import** → Upload Outlook CSV to mark already-emailed PIs

### Target Institutions
| Campus/Hospital | Focus |
|---|---|
| UTSC | Bio, CMS, Psychology |
| UTM | Bio, Math/CS, Psychology |
| UofT St. George | CSB, MolGen, EEB, Stats, Math, CS, DLS, IBBME |
| UHN | Cancer, Neuro, AI in Medicine |
| SickKids | Genomics, Single-cell, Bioinformatics |
| Sunnybrook | Medical Imaging, Neuro |
| Lunenfeld-Tanenbaum | Genomics, Systems Biology |
| CAMH | Neuroimaging, Computational Psychiatry |
| Baycrest | Neuroimaging, Aging |
| St. Michael's | Clinical Trials, Epidemiology |
| Holland Bloorview | Neurodevelopmental Data Science |
    """
)
