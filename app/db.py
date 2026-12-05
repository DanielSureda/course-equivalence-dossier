"""Storage layer (fact store, document metadata, audit log) on SQLite.

Design reference: Assignment 2, Section 7.3 (information structures) and 8.2
(SQLite in the prototype). Every write in the services runs inside a
transaction together with its audit entry, so a failed audit write rolls the
action back (CP5, EX-10).
"""
import datetime
import json
import os
import sqlite3
import uuid

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    username TEXT PRIMARY KEY,
    password TEXT NOT NULL,
    roles TEXT NOT NULL              -- comma-separated: reviewer, decision, committee, admin
);
CREATE TABLE IF NOT EXISTS host_records (
    record_id TEXT PRIMARY KEY,
    institution TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS aliases (
    record_id TEXT NOT NULL REFERENCES host_records(record_id),
    code TEXT NOT NULL,
    source_doc_id TEXT,
    linked_by TEXT,
    PRIMARY KEY (record_id, code)
);
CREATE TABLE IF NOT EXISTS pairs (
    pair_id TEXT PRIMARY KEY,
    uc3m_code TEXT NOT NULL,
    uc3m_title TEXT NOT NULL,
    host_record_id TEXT NOT NULL REFERENCES host_records(record_id),
    course_type TEXT NOT NULL CHECK (course_type IN ('compulsory','elective')),
    state TEXT NOT NULL,
    UNIQUE (uc3m_code, host_record_id)
);
CREATE TABLE IF NOT EXISTS documents (
    doc_id TEXT PRIMARY KEY,
    pair_id TEXT NOT NULL REFERENCES pairs(pair_id),
    side TEXT NOT NULL CHECK (side IN ('uc3m','host','rule')),
    source_institution TEXT NOT NULL,
    doc_type TEXT NOT NULL,
    language TEXT,
    retrieval_date TEXT NOT NULL,
    authorization_basis TEXT NOT NULL,
    filename TEXT NOT NULL,
    stored_path TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    text TEXT NOT NULL,
    readable INTEGER NOT NULL,
    registered_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS extraction_runs (
    run_id TEXT PRIMARY KEY,
    pair_id TEXT NOT NULL,
    doc_id TEXT NOT NULL,
    status TEXT NOT NULL,            -- done | failed | skipped_unreadable
    attempts INTEGER NOT NULL,
    discarded INTEGER NOT NULL DEFAULT 0,
    prompt_version TEXT,
    model_version TEXT,
    detail TEXT,
    at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS candidates (
    cand_id TEXT PRIMARY KEY,
    pair_id TEXT NOT NULL,
    doc_id TEXT NOT NULL,
    run_id TEXT NOT NULL,
    side TEXT NOT NULL,
    name TEXT NOT NULL,
    value TEXT,
    unit TEXT,
    quote TEXT NOT NULL,
    char_start INTEGER NOT NULL,
    char_end INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS attributes (
    attr_id TEXT PRIMARY KEY,
    pair_id TEXT NOT NULL,
    side TEXT NOT NULL,
    name TEXT NOT NULL,
    kind TEXT NOT NULL,
    value TEXT,
    unit TEXT,
    sources TEXT NOT NULL,           -- JSON list of {doc_id, char_start, char_end, quote}
    status TEXT NOT NULL,            -- candidate | approved | corrected | rejected | unresolved
    origin TEXT NOT NULL,            -- generated | corrected
    version INTEGER NOT NULL,
    prompt_version TEXT,
    model_version TEXT,
    UNIQUE (pair_id, side, name)
);
CREATE TABLE IF NOT EXISTS flags (
    flag_id TEXT PRIMARY KEY,
    pair_id TEXT NOT NULL,
    side TEXT,
    attribute TEXT,
    type TEXT NOT NULL,              -- missing | conflict | unreadable_source | no_conversion_rule
    values_json TEXT,
    state TEXT NOT NULL              -- open | resolved
);
CREATE TABLE IF NOT EXISTS review_actions (
    action_id TEXT PRIMARY KEY,
    actor TEXT NOT NULL,
    timestamp TEXT NOT NULL,
    attr_id TEXT NOT NULL,
    action TEXT NOT NULL,
    prior_value TEXT,
    new_value TEXT
);
CREATE TABLE IF NOT EXISTS dossiers (
    dossier_id TEXT PRIMARY KEY,
    pair_id TEXT NOT NULL,
    revision INTEGER NOT NULL,
    content TEXT NOT NULL,
    created_by TEXT NOT NULL,
    created_at TEXT NOT NULL,
    approved_by TEXT,
    approved_at TEXT,
    UNIQUE (pair_id, revision)
);
CREATE TABLE IF NOT EXISTS escalations (
    escalation_id TEXT PRIMARY KEY,
    pair_id TEXT NOT NULL,
    reason TEXT NOT NULL,
    receiving_body TEXT NOT NULL,
    actor TEXT NOT NULL,
    date TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS decisions (
    decision_id TEXT PRIMARY KEY,
    pair_id TEXT NOT NULL,
    dossier_revision INTEGER,
    outcome TEXT NOT NULL,
    conditions TEXT,
    authority TEXT NOT NULL,         -- TAI | committee
    actor TEXT NOT NULL,
    date TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS precedents (
    precedent_id TEXT PRIMARY KEY,
    pair_id TEXT NOT NULL,
    decision_id TEXT NOT NULL,
    snapshot TEXT,                   -- JSON; NULL for imported precedents without one
    passages TEXT,                   -- JSON list of approved quotes behind the decision
    imported INTEGER NOT NULL,
    import_source TEXT
);
CREATE TABLE IF NOT EXISTS audit_log (
    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    object_id TEXT,
    before TEXT,
    after TEXT
);
-- Append-only audit log (NFR-04): updates and deletes are refused by the database.
CREATE TRIGGER IF NOT EXISTS audit_no_update BEFORE UPDATE ON audit_log
BEGIN SELECT RAISE(ABORT, 'audit log is append-only'); END;
CREATE TRIGGER IF NOT EXISTS audit_no_delete BEFORE DELETE ON audit_log
BEGIN SELECT RAISE(ABORT, 'audit log is append-only'); END;
"""

SEED_USERS = [
    # Seeded role accounts replace institutional SSO in the prototype (NFR-07a, CH-5).
    ("tai", "reviewer,decision"),
    ("reviewer", "reviewer"),
    ("committee", "reviewer,committee"),
    ("admin", "admin"),
]


class DomainError(Exception):
    """A request the system refuses. `status` follows the interface contracts (IF-xx)."""

    def __init__(self, status: int, reason: str):
        super().__init__(reason)
        self.status = status
        self.reason = reason


def now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


def connect(path: str | None = None) -> sqlite3.Connection:
    path = path or os.getenv("DOSSIER_DB", "data/dossier.db")
    if path != ":memory:":
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    password = os.getenv("DOSSIER_DEMO_PASSWORD", "demo")
    with conn:
        for username, roles in SEED_USERS:
            conn.execute(
                "INSERT OR IGNORE INTO users(username, password, roles) VALUES (?,?,?)",
                (username, password, roles),
            )
    return conn


def audit(conn, actor: str, action: str, object_id=None, before=None, after=None):
    conn.execute(
        "INSERT INTO audit_log(timestamp, actor, action, object_id, before, after) VALUES (?,?,?,?,?,?)",
        (now(), actor, action, object_id,
         json.dumps(before, ensure_ascii=False) if before is not None else None,
         json.dumps(after, ensure_ascii=False) if after is not None else None),
    )


def log_rejection(conn, actor: str, action: str, object_id, reason: str):
    """Rejected attempts are logged in their own transaction, then the error is raised (EX-08)."""
    with conn:
        audit(conn, actor, f"rejected:{action}", object_id, after={"reason": reason})


def roles_of(conn, username: str) -> set[str]:
    row = conn.execute("SELECT roles FROM users WHERE username=?", (username,)).fetchone()
    return set(row["roles"].split(",")) if row else set()


def require_role(conn, actor: str, role: str, action: str, object_id=None):
    if role not in roles_of(conn, actor):
        reason = f"user '{actor}' lacks the '{role}' role"
        log_rejection(conn, actor, action, object_id, reason)
        raise DomainError(403, reason)


def get_pair(conn, pair_id: str):
    row = conn.execute("SELECT * FROM pairs WHERE pair_id=?", (pair_id,)).fetchone()
    if not row:
        raise DomainError(404, f"pair {pair_id} not found")
    return row


def set_state(conn, pair_id: str, state: str):
    conn.execute("UPDATE pairs SET state=? WHERE pair_id=?", (state, pair_id))
