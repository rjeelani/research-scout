import csv
import re
import io
from database import mark_contacted_by_email

def parse_outlook_csv(content):
    reader = csv.DictReader(io.StringIO(content))
    contacts = []

    for row in reader:
        to_field = next((row[k] for k in ("To", "To: (Address)", "To: (Name)", "Recipient") if row.get(k) and "@" in row[k]), "")
        subject_field = row.get("Subject", "") or ""

        emails = re.findall(r'[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}', to_field)

        for email in emails:
            contacts.append({
                "email": email.lower().strip(),
                "subject": subject_field.strip(),
            })

    return contacts


def import_outlook_csv(content):
    """Mark every PI you already emailed as contacted. Returns (PIs marked, addresses read)."""
    contacts = parse_outlook_csv(content)
    addresses = {c["email"] for c in contacts}
    matched = sum(mark_contacted_by_email(email, "Imported from Outlook") for email in sorted(addresses))
    return matched, len(contacts)


def _entries(text):
    """Split a pasted list into addresses and names."""
    from scraper.base import EMAIL_RE
    for line in re.split(r"[\n;]", text or ""):
        addresses = EMAIL_RE.findall(line)
        if addresses:
            yield from (a.lower() for a in addresses)
        elif line.strip(" ,\t"):
            yield line.strip(" ,\t")


def mark_already_emailed(text, remember=lambda entry: True):
    """Mark people from pasted names or addresses. Returns (names marked, entries nobody matched yet).

    Entries are kept, so someone who is only found by a later search is marked then.
    """
    from datetime import date
    from database import get_connection
    entries = list(dict.fromkeys(_entries(text)))
    conn = get_connection()
    try:
        conn.executemany("INSERT OR IGNORE INTO already_emailed (entry, added) VALUES (?, ?)",
                         [(e, date.today().isoformat()) for e in entries if remember(e)])
        conn.commit()
    finally:
        conn.close()
    return _mark(entries)


def apply_already_emailed():
    """Check the kept list against everyone known now. Returns (names marked, entries nobody matched yet)."""
    from database import get_connection
    conn = get_connection()
    try:
        entries = [r["entry"] for r in conn.execute("SELECT entry FROM already_emailed ORDER BY entry")]
    finally:
        conn.close()
    return _mark(entries) if entries else ([], [])


def _mark(entries):
    from datetime import date
    from database import get_investigators, update_pipeline_status
    from scraper.base import match_email_to_name, name_parts
    people, marked, unknown = get_investigators(), [], []
    for entry in entries:
        if "@" in entry:
            # The same person may be stored with another address, so a full name in the address counts too.
            found = [p for p in people if (p.get("email") or "").lower() == entry
                     or match_email_to_name(p["name"], entry) == "exact"]
        else:
            wanted = name_parts(entry)
            found = [p for p in people if wanted[0] and name_parts(p["name"]) == wanted]
        if not found:
            unknown.append(entry)
        for person in found:
            if person.get("status") not in ("contacted", "replied"):
                update_pipeline_status(person["id"], "contacted", date_contacted=date.today().isoformat())
                person["status"] = "contacted"
            if person["name"] not in marked:
                marked.append(person["name"])
    return marked, unknown
