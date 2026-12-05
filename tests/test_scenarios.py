"""Reference scenarios S1–S13 (A2 Section 8.3; S13 restored from A1, CH-19). Run with the mock extractor."""
import pytest

from app import demo_data as D
from app.db import DomainError
from app.decision import escalate, record_decision
from app.dossier import approve, compose, lint
from app.extraction import MockExtractor, run_extraction
from app.flags import open_flags
from app.intake import link_alias
from app.precedents import import_precedent, precedents_for
from app.review import attributes_of, review_attribute

from .conftest import accept_all, add_doc, attr, make_pair


def decide(conn, pid, actor="tai", outcome="approve"):
    accept_all(conn, pid)
    d = compose(conn, "tai", pid)
    approve(conn, "tai", d["dossier_id"])
    return record_decision(conn, actor, pid, outcome, d["revision"]), d


def test_S1_clean_pair(conn):
    pid = make_pair(conn)
    attrs = attributes_of(conn, pid)
    assert len(attrs) == 16 and all(a["status"] == "candidate" for a in attrs)
    assert all(a["sources"] and a["sources"][0]["quote"] for a in attrs)          # every value has a passage
    assert open_flags(conn, pid) == []
    accept_all(conn, pid)
    d = compose(conn, "tai", pid)
    assert lint(d["content"]) == []
    assert "6 ECTS" in d["content"] and "3 US credit hours -> 6 ECTS" in d["content"]


def test_S2_code_conflict_student_copy(conn):
    pid = make_pair(conn, extract=False)
    add_doc(conn, pid, "host", D.STUDENT_COPY_CYBER, "student_copy")
    run_extraction(conn, pid, "tai", extractor=MockExtractor(), backoff=0)
    code = attr(conn, pid, "host", "course_code")
    assert code["status"] == "unresolved" and code["value"] is None
    conflict = [f for f in open_flags(conn, pid) if f["type"] == "conflict" and f["attribute"] == "course_code"]
    assert {v["value"] for v in conflict[0]["values"]} == {"CNT 4403", "CNT 4411"}
    accept_all(conn, pid)
    content = compose(conn, "tai", pid)["content"]
    assert "sources disagree" in content and "| Course code |" in content
    assert "**CNT 4403**" not in content.split("## 3.")[1].split("## 4.")[0]     # neither code shown as settled


def test_S3_thin_syllabus_then_requested_document(conn):
    pid = make_pair(conn, host_text=D.FAU_CYBER_THIN)
    missing = {f["attribute"] for f in open_flags(conn, pid) if f["type"] == "missing" and f["side"] == "host"}
    assert missing == {"contact_hours", "assessment"}
    assert attr(conn, pid, "host", "contact_hours") is None                      # no inferred value
    title = attr(conn, pid, "host", "title")
    review_attribute(conn, "tai", title["attr_id"], "correct", title["version"], "Foundations of Cybersecurity (FAU)")
    accept_all(conn, pid)
    # The requested full syllabus arrives: only that document is extracted (FR-18).
    new = add_doc(conn, pid, "host", D.FAU_CYBER, "syllabus")
    run_extraction(conn, pid, "tai", extractor=MockExtractor(), doc_ids=[new["doc_id"]], backoff=0)
    assert attr(conn, pid, "host", "contact_hours")["value"] == "45"
    assert attr(conn, pid, "host", "title")["value"] == "Foundations of Cybersecurity (FAU)"   # PR-07


def test_S4_known_pair_surfaces_prior_decision(conn):
    pid = make_pair(conn)
    decide(conn, pid)
    p = precedents_for(conn, pid)[0]
    assert (p["outcome"], p["authority"], p["applicable"]) == ("approve", "TAI", True)
    assert p["date"] and p["passages"]                                            # all four elements


def test_S5_stale_precedent_names_changed_attribute(conn):
    pid = make_pair(conn)
    decide(conn, pid)
    new = add_doc(conn, pid, "host", D.FAU_CYBER_UPDATED, "syllabus")
    run_extraction(conn, pid, "tai", extractor=MockExtractor(), doc_ids=[new["doc_id"]], backoff=0)
    p = precedents_for(conn, pid)[0]
    assert p["stale"] == ["host:contact_hours"] and not p["applicable"]


def test_S5b_reextracting_same_document_is_not_stale(conn):
    pid = make_pair(conn)
    decide(conn, pid)
    add_doc(conn, pid, "uc3m", D.UC3M_CYBER, "course_guide")      # identical text, new registration
    run_extraction(conn, pid, "tai", extractor=MockExtractor(), backoff=0)
    assert precedents_for(conn, pid)[0]["stale"] == []


def test_S6_conversion_with_registered_rule(conn):
    pid = make_pair(conn, rule=True)
    accept_all(conn, pid)
    content = compose(conn, "tai", pid)["content"]
    assert "UC3M 6 ECTS; host 3 US credit hours" in content and "registered rule" in content


def test_S7_close_and_poor_pairs_get_the_same_neutral_structure(conn):
    close = make_pair(conn)
    poor = make_pair(conn, host_text=D.FAU_POETRY, host_code="LIT 3043")
    out = []
    for pid in (close, poor):
        accept_all(conn, pid)
        content = compose(conn, "tai", pid)["content"]
        assert lint(content) == []
        out.append([l for l in content.splitlines() if l.startswith("## ")])
    assert out[0] == out[1]


def test_S8_approving_the_dossier_records_no_decision(conn):
    pid = make_pair(conn)
    accept_all(conn, pid)
    d = compose(conn, "tai", pid)
    approve(conn, "tai", d["dossier_id"])
    assert conn.execute("SELECT COUNT(*) n FROM decisions").fetchone()["n"] == 0
    record_decision(conn, "tai", pid, "approve", d["revision"])
    assert conn.execute("SELECT COUNT(*) n FROM decisions").fetchone()["n"] == 1


def test_S9_escalation_only_committee_decides(conn):
    pid = make_pair(conn)
    accept_all(conn, pid)
    d = compose(conn, "tai", pid)
    approve(conn, "tai", d["dossier_id"])
    escalate(conn, "tai", pid, "topic overlap needs a content judgement", "EPS degree committee")
    with pytest.raises(DomainError) as e:
        record_decision(conn, "tai", pid, "approve", d["revision"])
    assert e.value.status == 403
    record_decision(conn, "committee", pid, "condition", d["revision"], conditions="complete lab 3 at UC3M")
    assert precedents_for(conn, pid)[0]["authority"] == "committee"


def test_S10_renumbered_course_keeps_precedent_and_flags_code(conn):
    pid = make_pair(conn)
    decide(conn, pid)
    record_id = conn.execute("SELECT host_record_id FROM pairs WHERE pair_id=?", (pid,)).fetchone()[0]
    new = add_doc(conn, pid, "host", D.FAU_CYBER_RENUMBERED, "catalog")
    link_alias(conn, "tai", record_id, "CNT 4404", new["doc_id"])                 # TAI links it, not the system
    run_extraction(conn, pid, "tai", extractor=MockExtractor(), doc_ids=[new["doc_id"]], backoff=0)
    p = precedents_for(conn, pid)[0]
    assert p["outcome"] == "approve" and "host:course_code" in p["stale"]
    assert any(f["type"] == "conflict" and f["attribute"] == "course_code" for f in open_flags(conn, pid))
    codes = {r[0] for r in conn.execute("SELECT code FROM aliases WHERE record_id=?", (record_id,))}
    assert codes == {"CNT 4403", "CNT 4404"}


def test_S11_scanned_syllabus_is_unreadable(conn):
    pid = make_pair(conn, host_text=None, extract=False)
    info = add_doc(conn, pid, "host", None, "syllabus", filename="scan.pdf", data=D.image_only_pdf())
    assert info["readable"] is False
    res = run_extraction(conn, pid, "tai", extractor=MockExtractor(), backoff=0)
    assert {"doc_id": info["doc_id"], "status": "skipped_unreadable"} in res
    host_flags = {f["type"] for f in open_flags(conn, pid) if f["side"] == "host"}
    assert host_flags == {"unreadable_source"}


def test_S12_no_conversion_rule(conn):
    pid = make_pair(conn, rule=False)
    assert any(f["type"] == "no_conversion_rule" for f in open_flags(conn, pid))
    accept_all(conn, pid)
    content = compose(conn, "tai", pid)["content"]
    assert "shown unconverted" in content and "-> 6 ECTS" not in content


def test_S13_elective_pair_is_out_of_scope(conn):
    pid = make_pair(conn, course_type="elective")
    with pytest.raises(DomainError) as e:
        run_extraction(conn, pid, "tai", extractor=MockExtractor(), backoff=0)
    assert e.value.status == 409 and "out of scope" in e.value.reason


def test_imported_precedent_shows_staleness_unknown(conn):
    pid = make_pair(conn)
    import_precedent(conn, "tai", pid, "approve", "2025-05-20", "TAI")
    p = precedents_for(conn, pid)[0]
    assert p["imported"] and p["stale"] == "unknown" and not p["applicable"]
