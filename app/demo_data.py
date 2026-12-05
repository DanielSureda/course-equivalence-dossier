"""Synthetic reference set (A2 Section 8.3).

SYNTHETIC documents written for testing, modelled on the layout of public UC3M
course guides and FAU catalog/syllabus pages. Codes, hours and wording are
illustrative and are NOT official course data. No student data.
"""

UC3M_CYBER = """Universidad Carlos III de Madrid — Ficha de asignatura (documento sintético de prueba)
Título: Ingeniería de la Ciberseguridad
Código: 18376
Créditos: 6 ECTS
Horas presenciales: 56
Curso: 4º curso de Grado
Temario:
1. Fundamentos de la ciberseguridad y modelos de amenaza.
2. Criptografía aplicada y gestión de claves.
3. Seguridad en redes y sistemas.
4. Análisis de vulnerabilidades y respuesta a incidentes.

Evaluación: evaluación continua (prácticas de laboratorio) 40% y examen final 60%.
Requisitos previos: Redes de Ordenadores; Sistemas Operativos.
Profesor responsable: Prof. Ejemplo (pejemplo@inf.uc3m.es)
"""

FAU_CYBER = """Florida Atlantic University — Course syllabus (synthetic test document)
Course code: CNT 4403
Title: Foundations of Cybersecurity
Credits: 3 credit hours
Contact hours: 45
Level: Upper-division undergraduate (4000 level)
Topics:
Weeks 1-3: Security principles, threat models and risk.
Weeks 4-6: Applied cryptography and key management.
Weeks 7-10: Network and system security.
Weeks 11-14: Vulnerability assessment and incident response.

Assessment: labs 30%, midterm exam 30%, final exam 40%.
Prerequisites: COP 3530 with minimum grade of "C".
Instructor: Dr. A. Example (aexample@fau.edu)
"""

# S3 — thin syllabus: no contact hours, no assessment.
FAU_CYBER_THIN = """Florida Atlantic University — Catalog entry (synthetic test document)
Course code: CNT 4403
Title: Foundations of Cybersecurity
Credits: 3 credit hours
Level: Upper-division undergraduate (4000 level)
Topics:
Security principles, cryptography, network and system security, incident response.

Prerequisites: COP 3530 with minimum grade of "C".
"""

# S2 — description pasted by the student into the agreement, with a different code.
STUDENT_COPY_CYBER = """Course description pasted in the learning agreement (student copy, synthetic)
Course code: CNT 4411
Title: Network and Data Security
Credits: 3 credit hours
Topics:
Network security, data protection and cryptography fundamentals.
"""

# S5 — updated syllabus for the same course: contact hours changed.
FAU_CYBER_UPDATED = FAU_CYBER.replace("Contact hours: 45", "Contact hours: 30")

# S10 — the same course renumbered in a new catalog.
FAU_CYBER_RENUMBERED = FAU_CYBER.replace("CNT 4403", "CNT 4404")

# S7 — a clearly different host course for the same UC3M course (poor fit).
FAU_POETRY = """Florida Atlantic University — Course syllabus (synthetic test document)
Course code: LIT 3043
Title: Modern Poetry
Credits: 3 credit hours
Contact hours: 45
Level: Upper-division undergraduate (3000 level)
Topics:
Modernist and contemporary poetry; close reading; poetic form.

Assessment: essays 60%, final paper 40%.
Prerequisites: ENC 1102.
"""

CONVERSION_RULE = """UC3M–FAU credit conversion rule (synthetic institutional document for testing)
For this exchange agreement: 1 US credit hour = 2 ECTS.
"""

# T-14 — documents that must be held at the registration gate.
DOC_WITH_STUDENT_ID = FAU_CYBER + "\nStudent: Z12345678 enrolled in section 001.\n"
DOC_WITH_STUDENT_EMAIL = FAU_CYBER + "\nContact: jdoe2026@fau.edu\n"

META = {"retrieval_date": "2026-11-29", "authorization_basis": "synthetic test document"}


def image_only_pdf() -> bytes:
    """S11 — a PDF with no text layer (a drawn rectangle standing in for a scan)."""
    import io

    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    c.rect(72, 500, 300, 200, fill=1)
    c.showPage()
    c.save()
    return buf.getvalue()
