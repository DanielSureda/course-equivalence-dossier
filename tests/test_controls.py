"""Core tests T-01 … T-19 from A2 Section 8.3 (stretch tests T-04, T-17, T-18 not built)."""
import pytest

from app import demo_data as D
from app import intake
from app.db import DomainError
from app.decision import record_decision
from app.dossier import approve, compose, dossiers_of, lint
from app.extraction import ExtractionUnavailable, MockExtractor, run_extraction
from app.flags import open_flags
from app.review import history_of, review_attribute
from app.validator import validate

from .conftest import accept_all, add_doc, attr, make_pair


def test_T01_registration_before_extraction(conn):
    make_pair(conn)
    events = [r["action"] for r in conn.execute("SELECT action FROM audit_log ORDER BY event_id")]
    assert events.index("register_document") < events.index("extract")
    doc = conn.execute("SELECT * FROM documents LIMIT 1").fetchone()
    assert all(doc[k] for k in ("doc_id", "source_institution", "doc_type", "retrieval_date", "pair_id"))


def test_T02_stored_original_unaltered(conn):
    pid = make_pair(conn)
    accept_all(conn, pid)
    compose(conn, "tai", pid)
    for d in intake.documents_of(conn, pid):
        assert intake.stored_hash_matches(conn, d["doc_id"])


def test_T03_spanish_guide_language_recorded(conn):
    pid = make_pair(conn, extract=False)
    langs = {d["side"]: d["language"] for d in intake.documents_of(conn, pid)}
    assert langs["uc3m"] == "es" and langs["host"] == "en"


@pytest.mark.parametrize("quote", [
    "Credits: 3 credit hours",                       # exact
    "Credits:   3\n credit   hours",                 # whitespace
])
def test_T05_validator_accepts_verbatim_quotes(quote):
    raw = {"attributes": [{"name": "credits", "value": "3", "unit": "US credit hours", "quote": quote}]}
    valid, rejected = validate(D.FAU_CYBER, raw)
    assert len(valid) == 1 and not rejected


def test_T05_validator_normalization_fixtures():
    doc = "Título: Ingeniería de la Ciberseguridad\nTopics: certiﬁcate manage-\nment and “key” rotation"
    raw = {"attributes": [
        {"name": "title", "value": "Ingeniería de la Ciberseguridad",
         "quote": "Título: Ingeniería de la Ciberseguridad"},                  # decomposed accent
        {"name": "topics", "value": "certificate management", "quote": 'certificate management and "key" rotation'},
    ]}
    valid, rejected = validate(doc, raw)
    assert len(valid) == 2 and not rejected
    assert doc[valid[1]["char_start"]:valid[1]["char_end"]].startswith("certiﬁcate")


def test_T05_mutation_fabrications_rejected():
    """Mutate every true quote; 100% of fabrications must be rejected."""
    truth = MockExtractor().extract(D.FAU_CYBER, "host")
    fabricated = 0
    for item in truth["attributes"]:
        if not item["quote"]:
            continue
        for mutate in (lambda q: q.replace("3", "4"), lambda q: q + " (honours)", lambda q: "Required: " + q):
            bad = dict(item, quote=mutate(item["quote"]))
            if bad["quote"] == item["quote"]:
                continue
            fabricated += 1
            valid, rejected = validate(D.FAU_CYBER, {"attributes": [bad]})
            assert not valid, bad
    assert fabricated >= 15


def test_T06_absent_contact_hours_never_recorded(conn):
    pid = make_pair(conn, host_text=D.FAU_CYBER_THIN)
    assert attr(conn, pid, "host", "contact_hours") is None
    assert conn.execute("SELECT COUNT(*) FROM candidates WHERE name='contact_hours' AND side='host'").fetchone()[0] == 0
    accept_all(conn, pid)
    content = compose(conn, "tai", pid)["content"]
    assert "HOST Contact hours: not stated in any readable document." in content


def test_T07_conflict_keeps_both_values_and_stays_out_of_table(conn):
    pid = make_pair(conn, extract=False)
    add_doc(conn, pid, "host", D.STUDENT_COPY_CYBER, "student_copy")
    run_extraction(conn, pid, "tai", extractor=MockExtractor(), backoff=0)
    code = attr(conn, pid, "host", "course_code")
    with pytest.raises(DomainError):                       # cannot simply 'accept' a conflict
        review_attribute(conn, "tai", code["attr_id"], "accept", code["version"])
    official = next(s for s in code["sources"] if s["value"] == "CNT 4403")
    review_attribute(conn, "tai", code["attr_id"], "correct", code["version"], "CNT 4403", official["doc_id"])
    assert not [f for f in open_flags(conn, pid) if f["attribute"] == "course_code"]


def test_T08_correction_keeps_prior_value_and_actor(conn):
    pid = make_pair(conn)
    t = attr(conn, pid, "host", "title")
    review_attribute(conn, "reviewer", t["attr_id"], "correct", t["version"], "Foundations of Cyber Security")
    h = history_of(conn, t["attr_id"])[-1]
    assert (h["actor"], h["prior_value"], h["new_value"]) == ("reviewer", "Foundations of Cybersecurity",
                                                               "Foundations of Cyber Security")
    assert h["timestamp"]


def test_T09_reextraction_keeps_corrected_values(conn):
    pid = make_pair(conn)
    t = attr(conn, pid, "host", "title")
    review_attribute(conn, "tai", t["attr_id"], "correct", t["version"], "Corrected title")
    run_extraction(conn, pid, "tai", extractor=MockExtractor(), backoff=0)
    after = attr(conn, pid, "host", "title")
    assert (after["value"], after["status"]) == ("Corrected title", "corrected")


def test_T10_dossier_only_reviewed_values_and_lint(conn):
    pid = make_pair(conn)
    accept_all(conn, pid)
    lvl = attr(conn, pid, "host", "level")
    review_attribute(conn, "tai", lvl["attr_id"], "reject", lvl["version"])
    content = compose(conn, "tai", pid)["content"]
    table = content.split("## 3.")[1].split("## 4.")[0]
    assert "4000 level" not in table and "HOST Level: status 'rejected'" in content
    assert lint(content) == []
    assert lint("These courses are equivalent.") and lint("Affinity 75%") and not lint("«grade 40%»")


def test_T11_revision_keeps_previous_and_reopens_approval(conn):
    pid = make_pair(conn)
    accept_all(conn, pid)
    d1 = compose(conn, "tai", pid)
    approve(conn, "tai", d1["dossier_id"])
    t = attr(conn, pid, "uc3m", "title")
    review_attribute(conn, "tai", t["attr_id"], "correct", t["version"], "Ingeniería de la Ciberseguridad (rev.)")
    d2 = compose(conn, "tai", pid)
    revs = dossiers_of(conn, pid)
    assert [r["revision"] for r in revs] == [1, 2] and revs[0]["approved_by"] == "tai" and not revs[1]["approved_by"]
    with pytest.raises(DomainError):                       # approval of rev 1 does not cover rev 2
        record_decision(conn, "tai", pid, "approve", 1)
    assert d2["revision"] == 2


def test_T13_concurrent_edit_returns_409_and_writes_nothing(conn):
    pid = make_pair(conn)
    t = attr(conn, pid, "host", "title")
    review_attribute(conn, "tai", t["attr_id"], "accept", t["version"])
    with pytest.raises(DomainError) as e:
        review_attribute(conn, "reviewer", t["attr_id"], "reject", t["version"])   # stale version
    assert e.value.status == 409 and attr(conn, pid, "host", "title")["status"] == "approved"


def test_T14_student_data_held_instructor_email_accepted(conn):
    pid = make_pair(conn, extract=False)
    for text in (D.DOC_WITH_STUDENT_ID, D.DOC_WITH_STUDENT_EMAIL):
        with pytest.raises(DomainError) as e:
            add_doc(conn, pid, "host", text)
        assert e.value.status == 422
    assert conn.execute("SELECT COUNT(*) FROM documents WHERE text LIKE '%Z12345678%'").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM audit_log WHERE action='rejected:register_document'").fetchone()[0] == 2
    assert add_doc(conn, pid, "host", D.FAU_CYBER)["readable"]      # has aexample@fau.edu: accepted


def test_T15_decision_guard(conn):
    pid = make_pair(conn)
    accept_all(conn, pid)
    d = compose(conn, "tai", pid)
    with pytest.raises(DomainError):                              # no approved revision yet
        record_decision(conn, "tai", pid, "approve", d["revision"])
    with pytest.raises(DomainError) as e:                         # bundled with approval
        approve(conn, "tai", d["dossier_id"], outcome="approve")
    assert e.value.status == 422
    approve(conn, "tai", d["dossier_id"])
    with pytest.raises(DomainError) as e:                         # reviewer role alone
        record_decision(conn, "reviewer", pid, "approve", d["revision"])
    assert e.value.status == 403
    assert conn.execute("SELECT COUNT(*) FROM decisions").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM audit_log WHERE action LIKE 'rejected:%'").fetchone()[0] >= 3


def test_T16_model_failure_is_isolated(conn):
    class FlakyForHost(MockExtractor):
        def extract(self, text, side):
            if side == "host":
                raise ExtractionUnavailable("simulated 503")
            return super().extract(text, side)

    pid = make_pair(conn, extract=False)
    res = {r["status"] for r in run_extraction(conn, pid, "tai", extractor=FlakyForHost(), backoff=0)}
    assert res == {"done", "failed"}
    assert conn.execute("SELECT COUNT(*) FROM candidates WHERE side='host'").fetchone()[0] == 0
    assert attr(conn, pid, "uc3m", "credits")["value"] == "6"
    run = conn.execute("SELECT * FROM extraction_runs WHERE status='failed'").fetchone()
    assert run["attempts"] == 3                                    # 1 call + 2 retries


def test_T19_differently_worded_topics_raise_no_conflict(conn):
    pid = make_pair(conn, extract=False)
    add_doc(conn, pid, "host", D.STUDENT_COPY_CYBER, "student_copy")
    run_extraction(conn, pid, "tai", extractor=MockExtractor(), backoff=0)
    topics = attr(conn, pid, "host", "topics")
    assert len(topics["sources"]) == 2 and topics["status"] == "candidate"
    assert not [f for f in open_flags(conn, pid) if f["attribute"] == "topics"]


def test_audit_log_is_append_only(conn):
    make_pair(conn)
    with pytest.raises(Exception):
        conn.execute("DELETE FROM audit_log")
