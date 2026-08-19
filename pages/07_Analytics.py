import streamlit as st
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from learning_loop import (
    get_send_stats, get_response_rate_by_department,
    get_response_rate_by_seniority
)
from orchestrator import get_orchestrator_status
from ab_testing import analyze_all_running_tests

st.title("📊 Analytics")

tab_overview, tab_performance, tab_ab = st.tabs(["Overview", "Performance", "A/B Tests"])

with tab_overview:
    st.markdown("### Pipeline Overview")
    status = get_orchestrator_status()

    col1, col2, col3, col4, col5 = st.columns(5)
    col1.metric("Total PIs", status["total_investigators"])
    col2.metric("Contacted", status["contacted"])
    col3.metric("Replied", status["replied"])
    col4.metric("Pending Drafts", status["pending_drafts"])
    col5.metric("Reply Rate", f"{status['conversion_rate']}%")

    st.markdown("---")
    st.markdown("### Email Activity")

    stats = get_send_stats()
    summary = stats.get("summary", {})

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Total Sent", stats.get("total_sent", 0))
    col2.metric("Total Replied", stats.get("total_replied", 0))
    col3.metric("Reply Rate", f"{stats.get('reply_rate', 0)}%")
    col4.metric("Bounced", summary.get("bounced", 0))

    daily = stats.get("daily", [])
    if daily:
        st.markdown("### Daily Sends")
        st.bar_chart({d["date"]: d["count"] for d in daily[:14]})

with tab_performance:
    st.markdown("### Response Rate by Department")
    dept_stats = get_response_rate_by_department()
    if dept_stats:
        for dept in dept_stats[:10]:
            col1, col2, col3 = st.columns([3, 1, 1])
            with col1:
                st.write(dept["department"] or "Unknown")
            with col2:
                st.write(f"{dept['contacted']} contacted")
            with col3:
                st.write(f"**{dept['reply_rate']}%** reply rate")
    else:
        st.info("No department data available yet")

    st.markdown("---")
    st.markdown("### Response Rate by Seniority")
    seniority_stats = get_response_rate_by_seniority()
    if seniority_stats:
        for s in seniority_stats[:10]:
            col1, col2, col3 = st.columns([3, 1, 1])
            with col1:
                st.write(s["title"] or "Unknown")
            with col2:
                st.write(f"{s['contacted']} contacted")
            with col3:
                st.write(f"**{s['reply_rate']}%** reply rate")
    else:
        st.info("No seniority data available yet")

    st.markdown("---")
    st.markdown("### Email Variant Performance")
    variants = stats.get("variants", [])
    if variants:
        for v in variants:
            col1, col2, col3, col4 = st.columns([2, 1, 1, 1])
            with col1:
                st.write(f"Variant {v['variant']}")
            with col2:
                st.write(f"{v['sent']} sent")
            with col3:
                st.write(f"{v['replied']} replied")
            with col4:
                st.write(f"**{v['reply_rate']}%** reply rate")
    else:
        st.info("No A/B variant data yet")

with tab_ab:
    st.markdown("### Running A/B Tests")
    tests = analyze_all_running_tests()
    if tests:
        for test in tests:
            with st.expander(f"Test: {test['test_name']}", expanded=True):
                col1, col2, col3, col4 = st.columns(4)
                col1.metric("Variant A", f"{test.get('a_rate', 0)}%")
                col2.metric("Variant B", f"{test.get('b_rate', 0)}%")
                col3.metric("Confidence", f"{test.get('confidence', 0):.1%}")
                col4.metric("Status", test.get("status", "unknown"))

                if test.get("winner"):
                    st.success(f"Winner: Variant {test['winner']}")
                elif test.get("status") == "insufficient_data":
                    st.info("Need at least 10 sends per variant for statistical significance")
    else:
        st.info("No A/B tests running. Create one from the email templates page.")

    st.markdown("---")
    st.markdown("### Create A/B Test")
    with st.form("ab_test_form"):
        test_name = st.text_input("Test Name", placeholder="e.g., Opening line test")
        variant_a = st.text_area("Variant A (template)", height=150)
        variant_b = st.text_area("Variant B (template)", height=150)

        if st.form_submit_button("Create Test"):
            if test_name and variant_a and variant_b:
                from ab_testing import start_ab_test
                test_id = start_ab_test(test_name, variant_a, variant_b)
                st.success(f"Created A/B test '{test_name}' (ID: {test_id})")
                st.rerun()
            else:
                st.error("Please fill in all fields")
