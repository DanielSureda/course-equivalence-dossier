"""Intake + registration (IF-01, IF-02): pairs, host-course records, aliases, documents.

Control point CP1 (PR-01): a document is registered only with complete
metadata, a clean student-data scan, and either a text layer or an explicit
'unreadable' mark.
"""
import hashlib
import io
import os
import re

from .db import DomainError, audit, get_pair, log_rejection, new_id, now, require_role, set_state
from .schema import COURSE_DOC_TYPES, RULE_TYPES

STORAGE_DIR = os.getenv("DOSSIER_STORAGE", "data/documents")

# Student identifiers only (NFR-06, CH-10). Instructor contact details on a
# syllabus are part of the course document and are NOT flagged.
STUDENT_DATA_PATTERNS = {
    "FAU Z-number": re.compile(r"\bZ\d{8}\b"),
    "UC3M student ID (NIA)": re.compile(r"\b100\d{6}\b"),
    "UC3M student email": re.compile(r"[\w.+-]+@alumnos\.uc3m\.es", re.I),
    "FAU student email": re.compile(r"\b[a-z]+\d{4}@fau\.edu\b", re.I),
    "labelled student field": re.compile(
        r"(student name|student id|nombre del estudiante|nombre del alumno|grade obtained|calificaci[oó]n obtenida)\s*:",
        re.I,
    ),
}

SPANISH_HINTS = {"de", "la", "el", "los", "las", "y", "en", "créditos", "evaluación", "asignatura", "temario"}
ENGLISH_HINTS = {"the", "and", "of", "to", "in", "credits", "course", "assessment", "prerequisites"}


def scan_student_data(text: str) -> list[str]:
    return [label for label, pattern in STUDENT_DATA_PATTERNS.items() if pattern.search(text)]


def detect_language(text: str) -> str | None:
    words = re.findall(r"[a-záéíóúñ]+", text.lower())
    es = sum(w in SPANISH_HINTS for w in words)
    en = sum(w in ENGLISH_HINTS for w in words)
    if es == en == 0:
        return None
    return "es" if es > en else "en"


def extract_text_layer(filename: str, data: bytes) -> str:
    ext = os.path.splitext(filename)[1].lower()
    if ext == ".pdf":
        import pdfplumber

        with pdfplumber.open(io.BytesIO(data)) as pdf:
            return "\n".join((page.extract_text() or "") for page in pdf.pages)
    if ext in (".txt", ".md"):
        return data.decode("utf-8")
    raise DomainError(415, f"unsupported document type '{ext}' (accepted: .pdf, .txt, .md)")


def register_pair(conn, actor, uc3m_code, uc3m_title, host_code, course_type,
                  host_institution="FAU", host_record_id=None) -> str:
    """IF-01. The TAI chooses an existing host record or a new one; the system never links records itself (FR-20)."""
    require_role(conn, actor, "reviewer", "register_pair")
    if course_type not in ("compulsory", "elective"):
        raise DomainError(422, "course_type must be 'compulsory' or 'elective'")
    with conn:
        if host_record_id is None:
            host_record_id = new_id("H")
            conn.execute("INSERT INTO host_records VALUES (?,?)", (host_record_id, host_institution))
            conn.execute("INSERT INTO aliases VALUES (?,?,?,?)", (host_record_id, host_code.upper(), None, actor))
        elif not conn.execute("SELECT 1 FROM host_records WHERE record_id=?", (host_record_id,)).fetchone():
            raise DomainError(404, f"host record {host_record_id} not found")
        if conn.execute("SELECT 1 FROM pairs WHERE uc3m_code=? AND host_record_id=?",
                        (uc3m_code, host_record_id)).fetchone():
            raise DomainError(409, "pair exists")
        pair_id = new_id("P")
        # Elective pairs are out of scope for the first capability (A1 FR-05; CH-19).
        state = "out_of_scope" if course_type == "elective" else "registered"
        conn.execute("INSERT INTO pairs VALUES (?,?,?,?,?,?)",
                     (pair_id, uc3m_code, uc3m_title, host_record_id, course_type, state))
        audit(conn, actor, "register_pair", pair_id,
              after={"uc3m_code": uc3m_code, "host_record_id": host_record_id,
                     "course_type": course_type, "state": state})
    return pair_id


def candidate_host_records(conn, code: str) -> list[str]:
    """Records that share a code: listed for the TAI, never linked automatically (FR-20)."""
    rows = conn.execute("SELECT DISTINCT record_id FROM aliases WHERE code=?",
                        (re.sub(r"\s+", " ", code.strip().upper()),)).fetchall()
    return [r["record_id"] for r in rows]


def link_alias(conn, actor, record_id, code, source_doc_id=None):
    """TAI-only action: store a new code seen for the same host course (FR-20, S10)."""
    require_role(conn, actor, "reviewer", "link_alias", record_id)
    with conn:
        conn.execute("INSERT OR IGNORE INTO aliases VALUES (?,?,?,?)",
                     (record_id, code.strip().upper(), source_doc_id, actor))
        audit(conn, actor, "link_alias", record_id, after={"code": code, "source_doc_id": source_doc_id})


def register_document(conn, actor, pair_id, side, filename, data: bytes, *, source_institution,
                      doc_type, retrieval_date, authorization_basis) -> dict:
    """IF-02 with the CP1 registration gate."""
    require_role(conn, actor, "reviewer", "register_document", pair_id)
    pair = get_pair(conn, pair_id)
    missing = [k for k, v in {"source_institution": source_institution, "doc_type": doc_type,
                              "retrieval_date": retrieval_date,
                              "authorization_basis": authorization_basis}.items() if not v]
    if missing:
        raise DomainError(422, f"missing metadata: {', '.join(missing)}")
    if doc_type in RULE_TYPES:
        side = "rule"
    elif doc_type not in COURSE_DOC_TYPES:
        raise DomainError(422, f"unknown doc_type '{doc_type}'")
    elif side not in ("uc3m", "host"):
        raise DomainError(422, "side must be 'uc3m' or 'host'")

    text = extract_text_layer(filename, data)
    found = scan_student_data(text)
    if found:  # EX-04: held, not stored.
        reason = f"student personal data detected ({', '.join(found)}); redact and resubmit"
        log_rejection(conn, actor, "register_document", pair_id, reason)
        raise DomainError(422, reason)

    doc_id = new_id("D")
    readable = bool(text.strip())  # image-only PDFs have no text layer (FR-22)
    sha = hashlib.sha256(data).hexdigest()
    os.makedirs(STORAGE_DIR, exist_ok=True)
    stored_path = os.path.join(STORAGE_DIR, doc_id + os.path.splitext(filename)[1].lower())
    with open(stored_path, "wb") as fh:
        fh.write(data)
    record = {
        "doc_id": doc_id, "pair_id": pair_id, "side": side, "source_institution": source_institution,
        "doc_type": doc_type, "language": detect_language(text) if readable else None,
        "retrieval_date": retrieval_date, "authorization_basis": authorization_basis,
        "filename": filename, "stored_path": stored_path, "sha256": sha, "text": text,
        "readable": int(readable), "registered_at": now(),
    }
    with conn:
        conn.execute(f"INSERT INTO documents({','.join(record)}) VALUES ({','.join('?' * len(record))})",
                     tuple(record.values()))
        # EX-09: a new document after a decision opens a new review cycle.
        if pair["state"] in ("decided", "dossier_ready", "dossier_approved"):
            set_state(conn, pair_id, "in_review")
        audit(conn, actor, "register_document", doc_id,
              after={k: record[k] for k in ("pair_id", "side", "doc_type", "language", "sha256", "readable")})
    return {"doc_id": doc_id, "language": record["language"], "readable": readable, "sha256": sha}


def documents_of(conn, pair_id):
    return conn.execute("SELECT * FROM documents WHERE pair_id=? ORDER BY registered_at, doc_id",
                        (pair_id,)).fetchall()


def aliases_of(conn, record_id):
    return [dict(r) for r in conn.execute("SELECT * FROM aliases WHERE record_id=?", (record_id,))]


def stored_hash_matches(conn, doc_id) -> bool:
    """FR-02 / T-02: the stored original is unaltered."""
    row = conn.execute("SELECT stored_path, sha256 FROM documents WHERE doc_id=?", (doc_id,)).fetchone()
    with open(row["stored_path"], "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest() == row["sha256"]


__all__ = ["register_pair", "register_document", "link_alias", "candidate_host_records",
           "documents_of", "aliases_of", "stored_hash_matches", "scan_student_data"]
