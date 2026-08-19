from datetime import datetime
from database import get_connection


DEFAULT_TEMPLATES = [
    {
        "name": "Computational Research",
        "field": "computational",
        "subject_template": "Undergraduate researcher — {topic} — {pi_last_name} Lab",
        "body_template": """Dear Professor {pi_last_name}:

I recently read your paper "{paper_title}" and was particularly interested in {specific_finding}. As a first-year double majoring in Human Biology and Mathematics at UofT, I am eager to contribute to this line of research.

{student_skills_paragraph}

I would love to learn more about the current direction of your research and any areas where an undergraduate could contribute. I have attached my resume and transcript for your reference.

Best regards,
{contact_name}""",
    },
    {
        "name": "Wet Lab Research",
        "field": "wet_lab",
        "subject_template": "Research interest — {pi_last_name} Lab",
        "body_template": """Dear Professor {pi_last_name}:

I recently read your paper "{paper_title}" and was intrigued by {specific_finding}. As a first-year student in Human Biology, I am keen to gain hands-on research experience in this area.

{student_lab_paragraph}

I would welcome the opportunity to discuss how I might contribute to your lab's work. I have attached my resume and transcript for your reference.

Best regards,
{contact_name}""",
    },
    {
        "name": "Clinical Research",
        "field": "clinical",
        "subject_template": "Undergraduate interest — {pi_last_name} Lab",
        "body_template": """Dear Professor {pi_last_name}:

Your paper "{paper_title}" caught my attention, particularly {specific_finding}. As a first-year Human Biology student interested in translational research, I would love to learn more about your work.

{student_clinical_paragraph}

I am available to discuss how I might contribute to your research. I have attached my resume and transcript for your reference.

Best regards,
{contact_name}""",
    },
    {
        "name": "Statistics/Math Research",
        "field": "statistics",
        "subject_template": "Research opportunity — {pi_last_name} Lab",
        "body_template": """Dear Professor {pi_last_name}:

I recently read your paper "{paper_title}" and was fascinated by the methodological approach to {specific_finding}. As a first-year Mathematics and Human Biology double major, I am drawn to the quantitative aspects of your research.

{student_stats_paragraph}

I would appreciate the chance to discuss potential research opportunities. I have attached my resume and transcript for your reference.

Best regards,
{contact_name}""",
    },
    {
        "name": "General Research",
        "field": "general",
        "subject_template": "Research inquiry — {pi_last_name}",
        "body_template": """Dear Professor {pi_last_name}:

I recently came across your work and found it genuinely compelling. As a first-year student double majoring in Human Biology and Mathematics at UofT, I am eager to explore research opportunities in your lab.

{student_general_paragraph}

I would welcome the opportunity to discuss how I might contribute to your research. I have attached my resume and transcript for your reference.

Best regards,
{contact_name}""",
    },
]


def init_default_templates():
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT COUNT(*) FROM email_templates")
    count = cursor.fetchone()[0]
    conn.close()

    if count == 0:
        for template in DEFAULT_TEMPLATES:
            from database import insert_email_template
            insert_email_template(template)


def get_template_for_field(field_type):
    from database import get_email_templates
    templates = get_email_templates(field=field_type, active_only=True)
    if templates:
        return templates[0]
    templates = get_email_templates(field=None, active_only=True)
    return templates[0] if templates else None


def get_all_active_templates():
    from database import get_email_templates
    return get_email_templates(active_only=True)
