"""Phase 3: Full pipeline run against real database in safe mode."""
import sys, os, json, time
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from database import init_db, get_connection, get_publications, get_investigator
from config import (
    DRY_RUN, TEST_MODE, TEST_EMAIL, SAFE_MODE,
    AUTO_APPROVE_THRESHOLD, MIN_EMAIL_CONFIDENCE_SCORE,
    HUMAN_APPROVAL_REQUIRED_FIRST_N, USE_OLLAMA,
)

print("=" * 70)
print("PHASE 3: FULL PIPELINE RUN (safe mode)")
print(f"Timestamp: {datetime.now().isoformat()}")
print(f"DRY_RUN={DRY_RUN} | TEST_MODE={TEST_MODE} | SAFE_MODE={SAFE_MODE}")
print(f"TEST_EMAIL={TEST_EMAIL}")
print(f"AUTO_APPROVE={AUTO_APPROVE_THRESHOLD} | MIN_CONF={MIN_EMAIL_CONFIDENCE_SCORE}")
print(f"HUMAN_APPROVAL_FIRST_N={HUMAN_APPROVAL_REQUIRED_FIRST_N}")
print("=" * 70)

# Step 1: Matching
print("\n[1/4] MATCHING...")
init_db()

from matching import match_student_to_professors
from database import get_student_profile

conn = get_connection()
c = conn.cursor()
c.execute("SELECT id FROM student_profiles ORDER BY id DESC LIMIT 1")
row = c.fetchone()
student_profile_id = row["id"]
conn.close()

matches = match_student_to_professors(student_profile_id, top_n=50)
print(f"  Matched {len(matches)} PIs")

# Step 2: Email generation
print("\n[2/4] EMAIL GENERATION...")
from email_generator import generate_email, _validate_paper_references
from orchestrator import _classify_field

generated = []
stats = {
    "ollama": 0, "template": 0,
    "would_send": 0, "draft_only": 0,
    "unverified": 0, "low_conf": 0,
    "validation_failed": 0, "failed": 0,
}

for i, match in enumerate(matches):
    print(f"  [{i+1}/{len(matches)}] {match.name} (score={match.score:.0f})...", end=" ", flush=True)
    
    pubs = get_publications(match.investigator_id)
    field_type = _classify_field(match.department, match.matched_keywords)
    
    inv_record = get_investigator(match.investigator_id)
    research_summary = (inv_record or {}).get("research_summary", "") or ""
    lab_members = (inv_record or {}).get("lab_members", "") or ""
    lab_projects = (inv_record or {}).get("lab_projects", "") or ""
    grant_funding = (inv_record or {}).get("grant_funding", "") or ""
    lab_status = (inv_record or {}).get("lab_status", "") or ""
    email_source = (inv_record or {}).get("email_source", "") or ""
    
    try:
        t0 = time.time()
        subject, body, confidence = generate_email(
            pi_name=match.name, pi_title=match.title, keywords="",
            research_summary=research_summary, publications=pubs,
            department=match.department, student_profile=None,
            use_ollama=USE_OLLAMA, has_attachments=True,
            field_type=field_type, match_score=match.score,
            strongest_overlap=", ".join(match.matched_keywords[:3]),
            lab_members=lab_members,
            lab_projects=lab_projects,
            grant_funding=grant_funding,
            accepting_students=lab_status,
        )
        elapsed = time.time() - t0
        
        is_unverified = email_source in ("institutional_pattern",)
        was_ollama = confidence > 0.5
        validation_passed = True
        
        # Check factual validation
        if pubs and was_ollama:
            is_valid, reason = _validate_paper_references(body, pubs)
            if not is_valid:
                validation_passed = False
                stats["validation_failed"] += 1
        
        should_send = (
            match.score >= AUTO_APPROVE_THRESHOLD
            and confidence >= MIN_EMAIL_CONFIDENCE_SCORE
            and not is_unverified
        )
        
        if was_ollama: stats["ollama"] += 1
        else: stats["template"] += 1
        if should_send: stats["would_send"] += 1
        else: stats["draft_only"] += 1
        if is_unverified: stats["unverified"] += 1
        if confidence < MIN_EMAIL_CONFIDENCE_SCORE: stats["low_conf"] += 1
        
        ollama_tag = "OLLAMA" if was_ollama else "TEMPLATE"
        send_tag = "SEND" if should_send else "DRAFT"
        verified_tag = "UNVERIFIED" if is_unverified else "verified"
        valid_tag = "FAIL" if not validation_passed else "ok"
        
        print(f"conf={confidence:.2f} {ollama_tag} {send_tag} {verified_tag} valid={valid_tag} ({elapsed:.1f}s)")
        
        # Store for sample
        generated.append({
            "draft_id": len(generated) + 1,
            "investigator_id": match.investigator_id,
            "name": match.name,
            "title": match.title,
            "department": match.department,
            "institution": match.institution,
            "email": match.email,
            "score": match.score,
            "breakdown": match.breakdown,
            "confidence": confidence,
            "subject": subject,
            "body": body,
            "publications": pubs[:5],
            "email_source": email_source,
            "field_type": field_type,
            "was_ollama": was_ollama,
            "should_send": should_send,
            "validation_passed": validation_passed,
            "matched_keywords": match.matched_keywords[:5],
            "research_summary": research_summary[:300],
            "profile_url": match.profile_url,
        })
        
    except Exception as e:
        stats["failed"] += 1
        print(f"FAILED: {e}")

# Step 3: Stats
print(f"\n[3/4] PIPELINE STATS")
print(f"  Total matched: {len(matches)}")
print(f"  Generated: {len(generated)}")
print(f"  Ollama: {stats['ollama']} | Template: {stats['template']}")
print(f"  Would auto-send: {stats['would_send']} | Draft-only: {stats['draft_only']}")
print(f"  Low confidence: {stats['low_conf']} | Unverified email: {stats['unverified']}")
print(f"  Validation failed: {stats['validation_failed']} | Failed: {stats['failed']}")

from orchestrator import _is_in_human_approval_queue
queue = _is_in_human_approval_queue()
print(f"  Human-approval queue active: {queue}")

# Step 4: Save full output
with open("data/phase3_full_output.json", "w") as f:
    json.dump(generated, f, indent=2, default=str)
print(f"\n[4/4] Full output saved to data/phase3_full_output.json")
print("DONE.")
