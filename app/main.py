"""API gateway + review workbench (FastAPI).

* /api/...  JSON endpoints that follow the interface contracts IF-01 … IF-11 (HTTP Basic auth
            against the seeded role accounts, NFR-07a).
* /...      server-rendered review workbench (Jinja2) for the TAI, committee and reviewers.

Run:  uvicorn app.main:app --reload     then open http://127.0.0.1:8000
"""
import json
import os
import secrets

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.templating import Jinja2Templates
from itsdangerous import BadSignature, URLSafeSerializer
from pydantic import BaseModel

from . import decision, dossier, extraction, intake, precedents, review
from .db import DomainError, connect, get_pair, roles_of
from .flags import open_flags
from .schema import LABELS

app = FastAPI(title="Course-Equivalence Dossier (prototype)",
              description="Evidence dossier for one exchange course pair. The system never decides equivalence.")
conn = connect()
templates = Jinja2Templates(directory=os.path.join(os.path.dirname(__file__), "templates"))
signer = URLSafeSerializer(os.getenv("DOSSIER_SECRET", secrets.token_hex(16)), salt="session")
basic = HTTPBasic()


@app.exception_handler(DomainError)
async def domain_error(request: Request, exc: DomainError):
    if request.url.path.startswith("/api"):
        return JSONResponse({"error": exc.reason}, status_code=exc.status)
    back = request.headers.get("referer", "/")
    return RedirectResponse(f"{back.split('?')[0]}?msg={exc.status}: {exc.reason}", status_code=303)


def _check(username: str, password: str) -> bool:
    row = conn.execute("SELECT password FROM users WHERE username=?", (username,)).fetchone()
    return bool(row) and secrets.compare_digest(row["password"], password)


def api_user(cred: HTTPBasicCredentials = Depends(basic)) -> str:
    if not _check(cred.username, cred.password):
        raise HTTPException(401, "invalid credentials", headers={"WWW-Authenticate": "Basic"})
    return cred.username


def ui_user(request: Request) -> str | None:
    try:
        return signer.loads(request.cookies.get("session", ""))
    except BadSignature:
        return None


# ----------------------------------------------------------------------------- JSON API

class PairIn(BaseModel):
    uc3m_code: str
    uc3m_title: str
    host_code: str
    course_type: str
    host_record_id: str | None = None


class ReviewIn(BaseModel):
    action: str
    expected_version: int
    new_value: str | None = None
    new_unit: str | None = None
    source_doc_id: str | None = None


class DecisionIn(BaseModel):
    outcome: str
    dossier_revision: int | None = None
    conditions: str | None = None


class EscalationIn(BaseModel):
    reason: str
    receiving_body: str


@app.post("/api/pairs")                                              # IF-01
def api_register_pair(body: PairIn, user: str = Depends(api_user)):
    return {"pair_id": intake.register_pair(conn, user, **body.model_dump())}


@app.post("/api/pairs/{pair_id}/documents")                          # IF-02
async def api_register_document(pair_id: str, file: UploadFile = File(...), side: str = Form("host"),
                                source_institution: str = Form(...), doc_type: str = Form(...),
                                retrieval_date: str = Form(...), authorization_basis: str = Form(...),
                                user: str = Depends(api_user)):
    return intake.register_document(conn, user, pair_id, side, file.filename, await file.read(),
                                    source_institution=source_institution, doc_type=doc_type,
                                    retrieval_date=retrieval_date, authorization_basis=authorization_basis)


@app.post("/api/pairs/{pair_id}/extraction-runs")                    # IF-04
def api_extract(pair_id: str, user: str = Depends(api_user)):
    return {"documents": extraction.run_extraction(conn, pair_id, user)}


@app.get("/api/pairs/{pair_id}/attributes")                          # IF-05
def api_attributes(pair_id: str, user: str = Depends(api_user)):
    get_pair(conn, pair_id)
    return {"attributes": review.attributes_of(conn, pair_id), "flags": open_flags(conn, pair_id)}


@app.patch("/api/attributes/{attr_id}")                              # IF-06
def api_review(attr_id: str, body: ReviewIn, user: str = Depends(api_user)):
    return review.review_attribute(conn, user, attr_id, **body.model_dump())


@app.post("/api/pairs/{pair_id}/dossiers")                           # IF-07
def api_compose(pair_id: str, user: str = Depends(api_user)):
    return dossier.compose(conn, user, pair_id)


@app.post("/api/dossiers/{dossier_id}/approval")                     # IF-08
async def api_approve(dossier_id: str, request: Request, user: str = Depends(api_user)):
    raw = await request.body()
    extra = json.loads(raw) if raw else {}
    return dossier.approve(conn, user, dossier_id, **(extra if isinstance(extra, dict) else {}))


@app.post("/api/pairs/{pair_id}/escalation")                         # IF-09
def api_escalate(pair_id: str, body: EscalationIn, user: str = Depends(api_user)):
    return {"escalation_id": decision.escalate(conn, user, pair_id, body.reason, body.receiving_body)}


@app.post("/api/pairs/{pair_id}/decision")                           # IF-10
def api_decide(pair_id: str, body: DecisionIn, user: str = Depends(api_user)):
    return {"decision_id": decision.record_decision(conn, user, pair_id, body.outcome, body.dossier_revision,
                                                    body.conditions)}


@app.get("/api/pairs/{pair_id}/precedents")                          # IF-11
def api_precedents(pair_id: str, user: str = Depends(api_user)):
    get_pair(conn, pair_id)
    return {"precedents": precedents.precedents_for(conn, pair_id)}


@app.get("/api/pairs/{pair_id}/audit")
def api_audit(pair_id: str, user: str = Depends(api_user)):
    ids = {pair_id} | {d["doc_id"] for d in intake.documents_of(conn, pair_id)}
    ids |= {a["attr_id"] for a in review.attributes_of(conn, pair_id)}
    ids |= {d["dossier_id"] for d in dossier.dossiers_of(conn, pair_id)}
    rows = conn.execute("SELECT * FROM audit_log ORDER BY event_id").fetchall()
    return {"events": [dict(r) for r in rows if r["object_id"] in ids]}


# ----------------------------------------------------------------------------- Workbench (HTML)

def _page(request, name, **ctx):
    return templates.TemplateResponse(request, name, {"user": ui_user(request), "msg": request.query_params.get("msg"),
                                                      **ctx})


def _need_login(request):
    user = ui_user(request)
    if not user:
        raise HTTPException(303, headers={"Location": "/login"})
    return user


@app.get("/login", response_class=HTMLResponse)
def login_form(request: Request):
    return _page(request, "login.html")


@app.post("/login")
def login(username: str = Form(...), password: str = Form(...)):
    if not _check(username, password):
        return RedirectResponse("/login?msg=invalid credentials", status_code=303)
    resp = RedirectResponse("/", status_code=303)
    resp.set_cookie("session", signer.dumps(username), httponly=True, samesite="strict")
    return resp


@app.post("/logout")
def logout():
    resp = RedirectResponse("/login", status_code=303)
    resp.delete_cookie("session")
    return resp


@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    user = _need_login(request)
    pairs = [dict(p) for p in conn.execute("SELECT * FROM pairs ORDER BY rowid DESC")]
    return _page(request, "index.html", pairs=pairs, roles=sorted(roles_of(conn, user)))


@app.post("/pairs")
def ui_register_pair(request: Request, uc3m_code: str = Form(...), uc3m_title: str = Form(...),
                     host_code: str = Form(...), course_type: str = Form(...)):
    user = _need_login(request)
    pid = intake.register_pair(conn, user, uc3m_code, uc3m_title, host_code, course_type)
    return RedirectResponse(f"/pairs/{pid}", status_code=303)


@app.get("/pairs/{pair_id}", response_class=HTMLResponse)
def pair_page(request: Request, pair_id: str):
    user = _need_login(request)
    pair = dict(get_pair(conn, pair_id))
    attrs = review.attributes_of(conn, pair_id)
    by_key = {(a["side"], a["name"]): a for a in attrs}
    ds = dossier.dossiers_of(conn, pair_id)
    return _page(request, "pair.html", pair=pair, labels=LABELS, by_key=by_key,
                 docs=intake.documents_of(conn, pair_id), flags=open_flags(conn, pair_id),
                 precedents=precedents.precedents_for(conn, pair_id), dossiers=ds,
                 latest=ds[-1] if ds else None, aliases=intake.aliases_of(conn, pair["host_record_id"]),
                 roles=roles_of(conn, user))


@app.post("/pairs/{pair_id}/documents")
async def ui_document(request: Request, pair_id: str, file: UploadFile = File(...), side: str = Form("host"),
                      source_institution: str = Form(...), doc_type: str = Form(...),
                      retrieval_date: str = Form(...), authorization_basis: str = Form(...)):
    user = _need_login(request)
    intake.register_document(conn, user, pair_id, side, file.filename, await file.read(),
                             source_institution=source_institution, doc_type=doc_type,
                             retrieval_date=retrieval_date, authorization_basis=authorization_basis)
    return RedirectResponse(f"/pairs/{pair_id}?msg=document registered", status_code=303)


@app.post("/pairs/{pair_id}/extract")
def ui_extract(request: Request, pair_id: str):
    user = _need_login(request)
    res = extraction.run_extraction(conn, pair_id, user)
    summary = ", ".join(f"{r['doc_id']}: {r['status']}" for r in res)
    return RedirectResponse(f"/pairs/{pair_id}?msg=extraction — {summary}", status_code=303)


@app.post("/attributes/{attr_id}")
def ui_review(request: Request, attr_id: str, action: str = Form(...), expected_version: int = Form(...),
              new_value: str = Form(None), source_doc_id: str = Form(None), pair_id: str = Form(...)):
    user = _need_login(request)
    review.review_attribute(conn, user, attr_id, action, expected_version, new_value or None, source_doc_id or None)
    return RedirectResponse(f"/pairs/{pair_id}", status_code=303)


@app.post("/pairs/{pair_id}/dossier")
def ui_compose(request: Request, pair_id: str):
    user = _need_login(request)
    d = dossier.compose(conn, user, pair_id)
    return RedirectResponse(f"/pairs/{pair_id}?msg=dossier revision {d['revision']} composed", status_code=303)


@app.post("/dossiers/{dossier_id}/approve")
def ui_approve(request: Request, dossier_id: str, pair_id: str = Form(...)):
    user = _need_login(request)
    dossier.approve(conn, user, dossier_id)
    return RedirectResponse(f"/pairs/{pair_id}?msg=dossier approved (no decision recorded)", status_code=303)


@app.post("/pairs/{pair_id}/escalate")
def ui_escalate(request: Request, pair_id: str, reason: str = Form(...), receiving_body: str = Form(...)):
    user = _need_login(request)
    decision.escalate(conn, user, pair_id, reason, receiving_body)
    return RedirectResponse(f"/pairs/{pair_id}", status_code=303)


@app.post("/pairs/{pair_id}/decide")
def ui_decide(request: Request, pair_id: str, outcome: str = Form(...), dossier_revision: int = Form(...),
              conditions: str = Form(None)):
    user = _need_login(request)
    decision.record_decision(conn, user, pair_id, outcome, dossier_revision, conditions or None)
    return RedirectResponse(f"/pairs/{pair_id}?msg=decision recorded", status_code=303)


@app.get("/dossiers/{dossier_id}", response_class=PlainTextResponse)
def ui_dossier(request: Request, dossier_id: str):
    _need_login(request)
    d = conn.execute("SELECT content FROM dossiers WHERE dossier_id=?", (dossier_id,)).fetchone()
    if not d:
        raise HTTPException(404)
    return d["content"]
