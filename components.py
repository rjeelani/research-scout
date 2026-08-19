import streamlit as st
from database import get_pipeline_summary

STATUS_COLORS = {
    "pending": "#f0ad4e",
    "approved": "#5bc0de",
    "rejected": "#d9534f",
    "contacted": "#5cb85c",
}

LAB_STATUS_COLORS = {
    "accepting": "#5cb85c",
    "unknown": "#f0ad4e",
    "full": "#d9534f",
    "none": "#999",
}

LAB_STATUS_ICONS = {
    "accepting": "🟢",
    "unknown": "🟡",
    "full": "🔴",
    "none": "⚪",
}

SOURCE_LABELS = {
    "department": "📋 Dept Page",
    "usra": "🎓 USRA List",
    "hospital": "🏥 Hospital",
}

EMAIL_VERIFIED_LABELS = {
    "exact": "✅ Exact match",
    "initials": "✅ Initials match",
    "partial": "⚠️ Partial match",
    "unverified": "❓ Not verified",
}

FOLLOWUP_STATUS_COLORS = {
    "due": "#d9534f",
    "scheduled": "#f0ad4e",
    "replied": "#5cb85c",
    "done": "#5bc0de",
    "none": "#999",
}

FOLLOWUP_STATUS_LABELS = {
    "due": "🔴 Follow-up due",
    "scheduled": "⏰ Scheduled",
    "replied": "💬 Replied",
    "done": "✅ Follow-ups done",
    "none": "",
}

def status_badge(status):
    color = STATUS_COLORS.get(status, "#999")
    return f'<span style="background:{color};color:white;padding:2px 8px;border-radius:10px;font-size:0.8em">{status}</span>'

def lab_status_badge(status):
    icon = LAB_STATUS_ICONS.get(status, "❓")
    label = status.capitalize() if status else "Unknown"
    return f'{icon} Lab: {label}'

def source_badge(source):
    return SOURCE_LABELS.get(source, f"📄 {source}")

def email_verified_badge(status):
    return EMAIL_VERIFIED_LABELS.get(status, "❓ Not verified")

def followup_status_badge(status):
    label = FOLLOWUP_STATUS_LABELS.get(status, "")
    if not label:
        return ""
    color = FOLLOWUP_STATUS_COLORS.get(status, "#999")
    return f'<span style="color:{color};font-size:0.9em;font-weight:600">{label}</span>'

def render_pi_card(inv, key_prefix=""):
    status = inv.get("status", "pending") or "pending"
    score = inv.get("score", 0) or 0
    lab_status = inv.get("lab_status", "unknown") or "unknown"
    source = inv.get("source", "department") or "department"

    col1, col2 = st.columns([3, 1])
    with col1:
        st.markdown(f"### {inv['name']}")
        if inv.get("title"):
            st.markdown(f"_{inv['title']}_")
        st.markdown(f"**{inv.get('institution_name', '')}** — {inv.get('department', '')}")
    if inv.get("email"):
        verified = inv.get("email_verified", "")
        badge = email_verified_badge(verified)
        st.markdown(f"✉️ `{inv['email']}` {badge}")

    with col2:
        st.markdown(f"**Score:** {score}/100")
        st.markdown(status_badge(status), unsafe_allow_html=True)
        st.markdown(f"**{lab_status_badge(lab_status)}**")
        st.markdown(f"**{source_badge(source)}**")

    if inv.get("keywords"):
        st.markdown(f"**Keywords:** {inv['keywords']}")

    if inv.get("research_summary"):
        with st.expander("Research Summary"):
            st.write(inv["research_summary"])

    if inv.get("lab_url"):
        st.markdown(f"[Lab Website]({inv['lab_url']})")

    if inv.get("profile_url"):
        st.markdown(f"[Profile Page]({inv['profile_url']})")

    if inv.get("lab_status") == "accepting":
        st.success("✅ This PI is confirmed to take undergraduate researchers")
    elif inv.get("source") == "usra":
        st.success("✅ Confirmed NSERC USRA supervisor")

    st.markdown("---")

def render_program_card(program):
    st.markdown(f"### {program['program_name']}")
    st.markdown(f"**{program['hospital_name']}**")
    if program.get("coordinator_name"):
        st.markdown(f"**Contact:** {program['coordinator_name']}")
    if program.get("coordinator_email"):
        st.markdown(f"**Email:** `{program['coordinator_email']}`")
    if program.get("program_url"):
        st.markdown(f"[Program Page]({program['program_url']})")
    st.markdown("---")

def get_status_counts():
    return get_pipeline_summary()
