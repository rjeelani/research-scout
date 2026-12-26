import os
import sys

import streamlit as st

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from database import init_db
from learning_loop import get_response_rate_by_department, get_response_rate_by_seniority, get_send_stats
from orchestrator import get_orchestrator_status

init_db()
st.title("Results")
status = get_orchestrator_status()
if not status["contacted"]:
    st.info("Results appear here after your first emails.")
    st.stop()

a, b, c = st.columns(3)
a.metric("Emailed", status["contacted"])
b.metric("Replied", status["replied"])
c.metric("Reply rate", f"{status['conversion_rate']}%")
if status["contacted"] < 20:
    st.caption("With fewer than about 20 emails, these rates can change a lot with a single reply.")

daily = get_send_stats().get("daily", [])
if daily:
    st.subheader("Emails sent per day")
    st.bar_chart({d["date"]: d["count"] for d in daily[:14]})

for title, rows, key in (("By department", get_response_rate_by_department(), "department"),
                         ("By position", get_response_rate_by_seniority(), "title")):
    if rows:
        st.subheader(title)
        st.dataframe([{title[3:].capitalize(): r[key] or "Unknown", "Emailed": r["contacted"],
                       "Reply rate": f"{r['reply_rate']}%"} for r in rows[:15]], hide_index=True, width="stretch")
