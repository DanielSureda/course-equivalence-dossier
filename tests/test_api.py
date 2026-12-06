"""End-to-end through the HTTP API (IF-01 … IF-11) with the mock extractor."""
import importlib

import pytest
from fastapi.testclient import TestClient

from app import demo_data as D


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DOSSIER_DB", str(tmp_path / "api.db"))
    monkeypatch.setenv("EXTRACTOR", "mock")
    monkeypatch.setenv("EXTRACTION_BACKOFF", "0")
    from app import intake
    monkeypatch.setattr(intake, "STORAGE_DIR", str(tmp_path / "docs"))
    import app.main as main
    importlib.reload(main)
    return TestClient(main.app)


TAI, REVIEWER, BAD = ("tai", "demo"), ("reviewer", "demo"), ("tai", "wrong")


def upload(client, pid, side, text, doc_type):
    return client.post(f"/api/pairs/{pid}/documents", auth=TAI,
                       files={"file": (f"{doc_type}.txt", text.encode())},
                       data={"side": side, "source_institution": "X", "doc_type": doc_type,
                             "retrieval_date": "2026-11-29", "authorization_basis": "synthetic"})


def test_full_flow_over_http(client):
    assert client.post("/api/pairs", auth=BAD, json={}).status_code == 401
    pid = client.post("/api/pairs", auth=TAI, json={"uc3m_code": "18376", "uc3m_title": "Ciberseguridad",
                                                     "host_code": "CNT 4403", "course_type": "compulsory"}).json()["pair_id"]
    assert upload(client, pid, "uc3m", D.UC3M_CYBER, "course_guide").status_code == 200
    assert upload(client, pid, "host", D.FAU_CYBER, "syllabus").status_code == 200
    assert upload(client, pid, "rule", D.CONVERSION_RULE, "conversion_rule").status_code == 200
    assert upload(client, pid, "host", D.DOC_WITH_STUDENT_ID, "syllabus").status_code == 422
    assert client.post(f"/api/pairs/{pid}/extraction-runs", auth=TAI).status_code == 200
    attrs = client.get(f"/api/pairs/{pid}/attributes", auth=TAI).json()["attributes"]
    for a in attrs:
        r = client.patch(f"/api/attributes/{a['attr_id']}", auth=TAI,
                         json={"action": "accept", "expected_version": a["version"]})
        assert r.status_code == 200
    d = client.post(f"/api/pairs/{pid}/dossiers", auth=TAI).json()
    assert client.post(f"/api/dossiers/{d['dossier_id']}/approval", auth=TAI,
                       json={"outcome": "approve"}).status_code == 422
    assert client.post(f"/api/dossiers/{d['dossier_id']}/approval", auth=TAI).status_code == 200
    assert client.post(f"/api/pairs/{pid}/decision", auth=REVIEWER,
                       json={"outcome": "approve", "dossier_revision": d["revision"]}).status_code == 403
    assert client.post(f"/api/pairs/{pid}/decision", auth=TAI,
                       json={"outcome": "approve", "dossier_revision": d["revision"]}).status_code == 200
    prec = client.get(f"/api/pairs/{pid}/precedents", auth=TAI).json()["precedents"]
    assert prec[0]["authority"] == "TAI" and prec[0]["applicable"]
    events = client.get(f"/api/pairs/{pid}/audit", auth=TAI).json()["events"]
    assert events[0]["action"] == "register_pair" and events[-1]["action"] == "record_decision"


def test_workbench_pages_render(client):
    r = client.post("/login", data={"username": "tai", "password": "demo"}, follow_redirects=False)
    assert r.status_code == 303
    client.cookies.set("session", r.cookies["session"])
    pid = client.post("/pairs", data={"uc3m_code": "1", "uc3m_title": "T", "host_code": "CNT 4403",
                                      "course_type": "compulsory"}, follow_redirects=False).headers["location"]
    page = client.get(pid)
    assert page.status_code == 200 and "never states that the courses are equivalent" in page.text


def test_pair_page_with_open_flags_renders(client):
    """Regression: a pair with open flags (S3) used to fail with HTTP 500 in the workbench page."""
    r = client.post("/login", data={"username": "tai", "password": "demo"}, follow_redirects=False)
    client.cookies.set("session", r.cookies["session"])
    pid = client.post("/api/pairs", auth=TAI, json={"uc3m_code": "18376", "uc3m_title": "Ciberseguridad",
                                                     "host_code": "CNT 4403", "course_type": "compulsory"}).json()["pair_id"]
    upload(client, pid, "uc3m", D.UC3M_CYBER, "course_guide")
    upload(client, pid, "host", D.FAU_CYBER_THIN, "syllabus")
    client.post(f"/api/pairs/{pid}/extraction-runs", auth=TAI)
    page = client.get(f"/pairs/{pid}")
    assert page.status_code == 200 and "missing" in page.text
