import csv
import re
import io
from database import get_connection

def parse_outlook_csv(content):
    reader = csv.DictReader(io.StringIO(content))
    contacts = []

    for row in reader:
        to_field = row.get("To", "") or row.get("Recipient", "") or ""
        subject_field = row.get("Subject", "") or ""

        emails = re.findall(r'[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}', to_field)

        for email in emails:
            contacts.append({
                "email": email.lower().strip(),
                "subject": subject_field.strip(),
            })

    return contacts


def import_outlook_csv(content):
    contacts = parse_outlook_csv(content)
    conn = get_connection()
    cursor = conn.cursor()

    matched = 0
    for contact in contacts:
        cursor.execute("""
            UPDATE pipeline_status
            SET status = 'contacted', date_contacted = date('now'), notes = 'Imported from Outlook'
            WHERE investigator_id IN (
                SELECT id FROM investigators WHERE LOWER(email) = ?
            )
        """, (contact["email"],))
        matched += cursor.rowcount

    conn.commit()
    conn.close()
    return matched, len(contacts)
