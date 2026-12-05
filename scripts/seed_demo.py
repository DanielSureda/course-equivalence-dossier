"""Load the demo scenarios into the local database so the workbench has something to show.

    python -m scripts.seed_demo            # mock extractor (no API key needed)
    EXTRACTOR=claude python -m scripts.seed_demo   # real extraction with Claude
"""
from app import demo_data as D
from app.db import connect
from app.extraction import get_extractor, run_extraction
from app.intake import register_document, register_pair


def doc(conn, pid, side, text, doc_type, inst):
    return register_document(conn, "tai", pid, side, f"{doc_type}.txt", text.encode("utf-8"),
                             source_institution=inst, doc_type=doc_type, **D.META)


def main():
    conn = connect()
    ex = get_extractor()
    demos = [
        ("S1 clean pair", D.FAU_CYBER, True, None),
        ("S2 code conflict (student copy)", D.FAU_CYBER, True, D.STUDENT_COPY_CYBER),
        ("S3 thin syllabus", D.FAU_CYBER_THIN, True, None),
        ("S12 no conversion rule", D.FAU_CYBER, False, None),
    ]
    for i, (label, host, rule, student_copy) in enumerate(demos, 1):
        pid = register_pair(conn, "tai", f"18376-{i}", f"Ingeniería de la Ciberseguridad [{label}]", "CNT 4403",
                            "compulsory")
        doc(conn, pid, "uc3m", D.UC3M_CYBER, "course_guide", "UC3M")
        doc(conn, pid, "host", host, "syllabus", "FAU")
        if student_copy:
            doc(conn, pid, "host", student_copy, "student_copy", "Student learning agreement")
        if rule:
            doc(conn, pid, "rule", D.CONVERSION_RULE, "conversion_rule", "UC3M")
        print(label, pid, run_extraction(conn, pid, "tai", extractor=ex))
    pid = register_pair(conn, "tai", "99999", "Optativa de ejemplo [S13 elective]", "LIT 3043", "elective")
    print("S13 elective", pid, "out_of_scope")


if __name__ == "__main__":
    main()
