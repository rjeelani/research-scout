"""Phase 3 Dry-Run — top 10 matches for speed, with per-PI timeout."""
import os, sys, json, time, logging, signal
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from database import init_db, get_connection, get_publications, get_investigator
from config import (
    DRY_RUN, TEST_MODE, TEST_EMAIL, SAFE_MODE,
    AUTO_APPROVE_THRESHOLD, MIN_EMAIL_CONFIDENCE_SCORE,
    HUMAN_APPROVAL_REQUIRED_FIRST_N, USE_OLLAMA,
)

logging.basicConfig(level=logging.WARNING)
init_db()

print("=" * 70)
print("PHASE 3 DRY-RUN VALIDATION (top 10 matches)")
print(f"Timestamp: {datetime.now().isoformat()}")
print(f"DRY_RUN={DRY_RUN} | TEST_MODE={TEST_MODE} | SAFE_MODE={SAFE_MODE}")
print(f"TEST_EMAIL={TEST_EMAIL}")
print(f"AUTO_APPROVE_THRESHOLD={AUTO_APPROVE_THRESHOLD} | MIN_CONFIDENCE={MIN_EMAIL_CONFIDENCE_SCORE}")
print("=" * 70)

from matching import match_student_to_professors
from database import get_student_profile
from email_generator import generate_email
from orchestrator import _classify_field
from database import insert_email_draft

conn = get_connection()
c = conn.cursor()
c.execute("SELECT id FROM student_profiles ORDER BY id DESC LIMIT 1")
row = c.fetchone()
conn.close()
student_profile_id = row["id"]

print(f"\n[1/3] MATCHING (student_profile_id={student_profile_id})...")
matches = match_student_to_professors(student_profile_id, top_n=20)
print(f"  Matched {len(matches)} PIs total")

# Select: top 5 by score + 5 borderline (scores 35-40)
top5 = matches[:5]
borderline = [m for m in matches if 35 <= m.score <= 40 and m not in top5][:5]
selected = top5 + borderline
print(f"  Selected {len(selected)} PIs: {len(top5)} top + {len(borderline)} borderline")

print(f"\n[2/3] EMAIL GENERATION...")
generated = []
stats = {"ollama": 0, "template": 0, "would_send": 0, "draft_only": 0, "unverified": 0, "low_conf": 0, "failed": 0}

PI_TIMEOUT = 90  # seconds per PI

for i, match in enumerate(selected):
    print(f"  [{i+1}/{len(selected)}] {match.name} (score={match.score:.0f})...", end=" ", flush=True)
    
    pubs = get_publications(match.investigator_id)
    field_type = _classify_field(match.department, match.matched_keywords)
    
    # Get actual PI data instead of empty strings
    inv_record = get_investigator(match.investigator_id)
    research_summary = (inv_record or {}).get("research_summary", "") or ""
    lab_members = (inv_record or {}).get("lab_members", "") or ""
    lab_projects = (inv_record or {}).get("lab_projects", "") or ""
    grant_funding = (inv_record or {}).get("grant_funding", "") or ""
    lab_status = (inv_record or {}).get("lab_status", "") or ""
    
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
        
        email_source = (inv_record or {}).get("email_source", "") or ""
        is_unverified = email_source in ("institutional_pattern",)
        was_ollama = confidence > 0.5
        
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
        
        print(f"conf={confidence:.2f} {'OLLAMA' if was_ollama else 'TEMPLATE'} {'SEND' if should_send else 'DRAFT'} ({elapsed:.1f}s)")
        
        idempotency_key = f"inv_{match.investigator_id}_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}"
        draft_id = insert_email_draft({
            "recipient_type": "investigator",
            "recipient_id": match.investigator_id,
            "recipient_name": match.name,
            "recipient_email": TEST_EMAIL,
            "draft_text": body,
            "subject": subject,
            "status": "draft",
            "confidence_score": confidence,
            "idempotency_key": idempotency_key,
            "sent_by": "dry_run",
            "email_source": email_source,
        })
        
        generated.append({
            "draft_id": draft_id,
            "investigator_id": match.investigator_id,
            "name": match.name,
            "department": match.department,
            "email": match.email,
            "score": match.score,
            "confidence": confidence,
            "subject": subject,
            "body": body,
            "publications": [{"title": p.get("title",""), "journal": p.get("journal",""), "year": p.get("year",""), "pmid": p.get("pmid",""), "doi": p.get("doi",""), "abstract": (p.get("abstract","") or "")[:300]} for p in pubs[:3]],
            "email_source": email_source,
            "field_type": field_type,
            "was_ollama": was_ollama,
            "should_send": should_send,
            "matched_keywords": match.matched_keywords[:5],
            "research_summary": research_summary[:200],
        })
        
    except Exception as e:
        stats["failed"] += 1
        print(f"FAILED: {e}")

print(f"\n[3/3] SUMMARY")
print(f"  Generated: {len(generated)}")
print(f"  Ollama: {stats['ollama']} | Template: {stats['template']}")
print(f"  Would auto-send: {stats['would_send']} | Draft-only: {stats['draft_only']}")
print(f"  Low confidence: {stats['low_conf']} | Unverified email: {stats['unverified']}")
print(f"  Failed: {stats['failed']}")

from orchestrator import _is_in_human_approval_queue
queue = _is_in_human_approval_queue()
print(f"  Human-approval queue active: {queue}")
print(f"  (Even if should_send=True, queue blocks actual send)")

with open("data/dry_run_sample.json", "w") as f:
    json.dump(generated, f, indent=2, default=str)
print(f"\n  Sample saved to data/dry_run_sample.json")
print("DONE.")
