import zlib

import streamlit as st


DRAFT_LABELS = {"draft": "Waiting for you", "needs_review": "Check whether sent", "failed": "Failed", "bounced": "Bounced", "sent": "Sent"}

EMAIL_VERIFIED_LABELS = {
    "exact": "matches their name",
    "initials": "matches their initials",
    "partial": "partly matches their name",
    "unverified": "not verified",
}

FOLLOWUP_STATUS_LABELS = {
    "due": "Due now",
    "scheduled": "Scheduled",
    "replied": "Replied",
    "done": "Finished",
    "none": "",
}

def fit_label(score):
    """The stored score, in words. It ranks people for you; it says nothing about how good they are."""
    score = score or 0
    return "Strong fit" if score >= 50 else "Good fit" if score >= 28 else "Some overlap" if score >= 15 else "Little overlap"


def paper_link(paper):
    pmid = str(paper.get("pmid") or "")
    return f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/" if pmid.isdigit() else ""


def render_pi_card(inv, interests=()):
    from database import get_publications
    from email_generator import _select_best_paper, paper_is_about
    from research_terms import about

    papers = get_publications(inv["id"])
    left, right = st.columns([4, 1])
    left.markdown(f"**{inv['name']}**  \n" + ", ".join(
        x for x in (inv.get("title"), inv.get("department"), inv.get("institution_name")) if x))
    right.markdown(f"**{fit_label(inv.get('score'))}**")
    reasons = []
    for topic in interests:
        count = sum(1 for p in papers if paper_is_about(topic, p))
        if count:
            reasons.append(f"{topic} ({count} paper{'s' if count > 1 else ''})")
        elif about(topic, inv.get("keywords"), inv.get("research_summary")):
            reasons.append(f"{topic} (profile)")
    if reasons:
        st.markdown(f"Matches your interests: {', '.join(reasons)}")
    paper = _select_best_paper(papers, interests, inv["name"])
    if paper:
        link = paper_link(paper)
        title = paper["title"].strip().rstrip(".").replace("[", "(").replace("]", ")")
        st.markdown(f"Recent paper: {f'[{title}]({link})' if link else title} ({paper.get('year') or 'year unknown'})")
    details = [f"{inv['email']} ({EMAIL_VERIFIED_LABELS.get(inv.get('email_verified'), 'not verified').lower()})"
               if inv.get("email") else "No email address found"]
    if inv.get("lab_status") == "accepting":
        details.append(":green[Website mentions openings for students]")
    elif inv.get("lab_status") == "full":
        details.append(":red[Website says the lab is full]")
    if inv.get("source") == "usra":
        details.append("On the NSERC USRA supervisor list")
    details += [f"[{label}]({inv[key]})" for label, key in (("Profile", "profile_url"), ("Lab site", "lab_url")) if inv.get(key)]
    st.caption(" · ".join(details))


def render_program_card(program):
    st.markdown(f"**{program['program_name']}**  \n{program['hospital_name']}")
    details = [x for x in (program.get("coordinator_name"), program.get("coordinator_email")) if x]
    if program.get("program_url"):
        details.append(f"[Program page]({program['program_url']})")
    st.caption(" · ".join(details))


def _about_the_work(draft):
    """The paper behind a draft, so the student can read it and add a sentence of their own."""
    from database import get_latest_student_profile, get_publications
    from email_generator import _interest_topics, _select_best_paper, paper_named_in
    papers = get_publications(draft["recipient_id"])
    # The one the email names, even if a newer search would now pick another.
    paper = paper_named_in(draft["draft_text"], papers) or \
        _select_best_paper(papers, _interest_topics(get_latest_student_profile()), draft["recipient_name"])
    if not paper:
        st.caption("No paper found for this person, so the draft is general. Read their website and add something specific.")
        return
    with st.popover("Read about the paper"):
        st.markdown(f"**{paper['title']}**")
        st.write(paper.get("abstract") or "No abstract available.")
        if paper_link(paper):
            st.markdown(f"[Open on PubMed]({paper_link(paper)})")
    st.caption("Read the abstract, then add a sentence about what interests you. It makes the biggest difference.")


def render_draft(draft, blocked=""):
    """One draft with every action allowed in its current state."""
    from database import discard_draft, edit_draft, resolve_needs_review, retry_draft
    from sending import needs_individual_review, recipient_block, record_manual_send, send_draft

    did, status = draft["id"], draft["status"]
    number = f"Follow-up {draft['followup_number']}: " if draft["followup_number"] else ""
    caution = needs_individual_review(draft) if status == "draft" else ""
    with st.expander(f"{'⚠️ ' if caution else ''}{number}{draft['recipient_name']} ({draft['recipient_email']})"):
        note = st.session_state.pop(f"note_{did}", None)
        if note:
            st.warning(note)
        if caution:
            st.warning(caution)
        editable = status == "draft"
        # New text gets a new widget key, so a rewritten draft never shows (or sends) the old words.
        version = zlib.crc32(f"{draft['subject']}|{draft['draft_text']}".encode())
        subject = st.text_input("Subject", draft["subject"] or "", key=f"subject_{did}_{version}", disabled=not editable)
        body = st.text_area("Email", draft["draft_text"], height=280, key=f"body_{did}_{version}", disabled=not editable)

        if not draft["followup_number"] and draft.get("recipient_id"):
            _about_the_work(draft)
        if status == "sent":
            st.caption(f"Sent {draft.get('sent_date') or ''}")
            if not draft["followup_number"] and st.button("It bounced", key=f"bounced_{did}",
                                                          help="Only if you got a message saying it could not be delivered."):
                from reply_detector import process_bounce
                process_bounce(draft["recipient_id"], "Marked by you", draft_id=did)
                st.rerun()
            return
        if draft.get("last_error"):
            st.error(draft["last_error"])

        if status == "bounced":
            address = st.text_input("Another address for this person", key=f"address_{did}",
                                    help="Look on their lab page or a recent paper.")
            if st.button("Write a draft to this address", key=f"redraft_{did}", disabled=not address):
                from sending import redraft_to_new_address
                new_id, message = redraft_to_new_address(did, address)
                st.success(message) if new_id else st.error(message)
            return

        columns = st.columns(4)
        if status == "draft":
            problem = recipient_block(draft)
            if problem:
                st.info(problem)
            if columns[0].button("Send", key=f"send_{did}", type="primary", disabled=bool(blocked or problem)):
                if (subject, body) != (draft["subject"], draft["draft_text"]):
                    edit_draft(did, subject, body)
                with st.spinner("Sending..."):
                    outcome = send_draft(did)
                st.toast(outcome.message)
                if not outcome.ok:
                    st.session_state[f"note_{did}"] = outcome.message
                st.rerun()
            if columns[1].button("Save changes", key=f"save_{did}"):
                edit_draft(did, subject, body)
                st.rerun()
        elif status == "failed":
            if columns[0].button("Try again", key=f"retry_{did}"):
                retry_draft(did)
                st.rerun()
        elif status == "needs_review":
            st.warning("The connection dropped while sending. Look in your Sent folder, then choose:")
            if columns[0].button("It was not sent", key=f"resolve_{did}"):
                resolve_needs_review(did)
                st.rerun()
        if columns[2].button("I sent it myself" if status != "needs_review" else "It was sent", key=f"manual_{did}"):
            record_manual_send(did)
            st.rerun()
        if status != "needs_review" and columns[3].button("Discard", key=f"discard_{did}"):
            discard_draft(did)
            st.rerun()
        if status == "draft" and st.button("Save as an email file (.eml)", key=f"eml_{did}"):
            from config import get_attachments
            from outlook_send import EML_DIR, save_email
            ok, message = save_email(draft["recipient_name"], draft["recipient_email"], subject, body,
                                     [] if draft["followup_number"] else get_attachments())
            st.info(f"{message} in {EML_DIR}. This did not send it.") if ok else st.error(message)
