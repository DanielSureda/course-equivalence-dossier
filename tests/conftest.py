import pytest

from app import intake
from app.db import connect
from app.demo_data import CONVERSION_RULE, FAU_CYBER, META, UC3M_CYBER
from app.extraction import MockExtractor, run_extraction
from app.review import attributes_of, review_attribute


@pytest.fixture
def conn(tmp_path, monkeypatch):
    monkeypatch.setattr(intake, "STORAGE_DIR", str(tmp_path / "docs"))
    return connect(":memory:")


def add_doc(conn, pair_id, side, text, doc_type="syllabus", filename=None, data=None, actor="tai"):
    inst = {"uc3m": "UC3M", "host": "FAU"}.get(side, "UC3M")
    return intake.register_document(
        conn, actor, pair_id, side, filename or f"{doc_type}.txt",
        data if data is not None else text.encode("utf-8"),
        source_institution=inst, doc_type=doc_type, **META)


def make_pair(conn, host_text=FAU_CYBER, uc3m_text=UC3M_CYBER, rule=True, extract=True,
              host_code="CNT 4403", course_type="compulsory"):
    pid = intake.register_pair(conn, "tai", "18376", "Ingeniería de la Ciberseguridad", host_code, course_type)
    if course_type == "elective":
        return pid
    add_doc(conn, pid, "uc3m", uc3m_text, "course_guide")
    if host_text is not None:
        add_doc(conn, pid, "host", host_text, "syllabus")
    if rule:
        add_doc(conn, pid, "rule", CONVERSION_RULE, "conversion_rule")
    if extract:
        run_extraction(conn, pid, "tai", extractor=MockExtractor(), backoff=0)
    return pid


def accept_all(conn, pair_id, actor="tai"):
    for a in attributes_of(conn, pair_id):
        if a["status"] == "candidate":
            review_attribute(conn, actor, a["attr_id"], "accept", a["version"])


def attr(conn, pair_id, side, name):
    return next((a for a in attributes_of(conn, pair_id) if a["side"] == side and a["name"] == name), None)
