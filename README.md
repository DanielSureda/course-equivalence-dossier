# Course-Equivalence Dossier

Prototype for **CEN 4010 — Principles of Software Engineering** (FAU, Fall 2026), Final Project.
Author: Daniel Sureda Rodriguez.

When an exchange student proposes to take a host-university course in place of a home course, an
academic tutor has to compare the two syllabi and decide whether to recognise it. At UC3M that person is
the international academic tutor (TAI). Today the comparison is rebuilt from scratch for every student,
and the only record of a decision is "OK" and a date.

This prototype prepares an **evidence dossier for one course pair** (an FAU course against a UC3M
compulsory course):

- extracts the eight attributes the decision depends on, each linked to the **verbatim passage** it came from;
- flags what is **missing**, **conflicting** or **unreadable**, without ever choosing between sources;
- shows **prior decisions** for the same pair and marks them **possibly stale** when the documents changed;
- keeps **two separate human approval points**: the tutor approves the dossier, then records the decision.

**The system never decides, scores or recommends equivalence.** GenAI is used in one place only: reading one
document and proposing candidate values with quotes. Everything else is deterministic code or a human action.

> Design baseline: Assignment 1 (problem and requirements) and Assignment 2 (architecture and design).
> Requirement, control and test IDs (FR-xx, PR-xx, CP-x, S-x, T-xx) below refer to those reports.

---

## Architecture

```
            ┌──────────────── review workbench (Jinja2) / JSON API (FastAPI) ────────────────┐
 documents  │                                                                               │
 ──────────►│ intake + registration ─► extraction ─► output validator ─► flag engine ─► fact store
            │   CP1 student-data gate    (GenAI,     CP2 verbatim-quote   deterministic   (SQLite)
            │   text-layer check          1 doc/call)  check                               │
            │                                                                               ▼
            │   precedent service ◄── decision service ◄── dossier composer ◄── review actions
            │   (pair ID + aliases,      CP4 role +         CP6 fixed template   CP3 approval
            │    staleness)              approved revision  + verdict lint       point 1
            └──────────── audit log (append-only, CP5) written by every service ──────────────┘
```

| Component (A2 §7.2) | Module | Key rules |
| --- | --- | --- |
| Intake + registration | `app/intake.py` | PR-01, FR-01–03, FR-20, FR-22, NFR-06 |
| Extraction service | `app/extraction.py` | D1, AI-01, AI-02, NFR-12 (retries) |
| Output validator | `app/validator.py`, `app/normalize.py` | PR-03, AI-03, AI-04 |
| Flag engine + fact store | `app/flags.py`, `app/db.py` | PR-04–PR-07, FR-05–FR-08 |
| Review actions | `app/review.py` | FR-11–FR-13, attribute state machine |
| Dossier composer | `app/dossier.py` | D3, PR-08, FR-14, FR-15 |
| Decision service | `app/decision.py` | D5, PR-10, FR-16, FR-21 |
| Precedent service | `app/precedents.py` | D6, PR-09, FR-09, FR-10, FR-19 (single) |
| API gateway + workbench | `app/main.py`, `app/templates/` | IF-01 – IF-11, NFR-07a |

Full traceability: [`docs/traceability.md`](docs/traceability.md).

---

## Setup

Requires Python 3.12+.

```bash
git clone https://github.com/DanielSureda/course-equivalence-dossier.git
cd course-equivalence-dossier
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
# Windows, if activation is blocked: Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
python -m pip install -r requirements.txt
cp .env.example .env               # then edit .env if you want to use Claude
```

### Configuration (`.env`)

| Variable | Default | Meaning |
| --- | --- | --- |
| `EXTRACTOR` | `mock` | `mock` = deterministic rule-based extractor, no API key needed. `claude` = Anthropic API. `gemini` = Gemini API (free tier). |
| `ANTHROPIC_API_KEY` | — | Only for `EXTRACTOR=claude`. Never commit it. |
| `CLAUDE_MODEL` | `claude-sonnet-5-5` | Model used for extraction. |
| `GEMINI_API_KEY` | — | Only for `EXTRACTOR=gemini`. Free key from https://aistudio.google.com/apikey. Never commit it. |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` | Gemini model used for extraction. |
| `DOSSIER_DB` | `data/dossier.db` | SQLite database. Delete it to reset. |
| `DOSSIER_STORAGE` | `data/documents` | Where original documents are stored. |
| `DOSSIER_DEMO_PASSWORD` | `demo` | Password of the seeded accounts. |
| `DOSSIER_SECRET` | random | Session-cookie signing key. |

Load it with `export $(grep -v '^#' .env | xargs)` (Linux/macOS) or set the variables in your shell.

## Run

```bash
python -m scripts.seed_demo        # loads demo pairs S1, S2, S3, S12, S13
python -m uvicorn app.main:app --reload   # open http://127.0.0.1:8000
```

Sign in with one of the seeded accounts (NFR-07a):

| User | Roles | Can |
| --- | --- | --- |
| `tai` | reviewer, decision | review, compose/approve dossier, record decision, escalate |
| `reviewer` | reviewer | review and approve the dossier, **not** decide |
| `committee` | reviewer, committee | decide escalated pairs |
| `admin` | admin | nothing in the review flow |

The JSON API is documented at http://127.0.0.1:8000/docs (HTTP Basic auth with the same accounts).

### Demonstration path

1. Sign in as `tai`, open the **S1 clean pair**. Every value shows its quote and document offsets.
2. Accept each attribute → **Compose dossier** → **Approve dossier**. No decision is recorded yet (S8).
3. Sign in as `reviewer` and try to record the decision → refused (403, logged).
4. Sign in as `tai`, record the decision. Open **S2**: the course code is **unresolved**, both codes are
   listed, and "Accept" is not offered — only a correction that names the source (S2, T-07).
5. Open **S3**: contact hours and assessment are flagged **missing**, with no invented value (S3).
6. Open **S12**: credits are shown in their own units with a **no conversion rule** flag.
7. Optional: upload a syllabus that contains a student Z-number → held at registration (T-14).

## Test

```bash
python -m pytest -v                         # 37 tests: S1–S13, T-01…T-19 (core), HTTP API
python -m scripts.evaluate_extraction       # per-attribute precision; set EXTRACTOR=gemini or claude for a real run
```

Every test runs with the mock extractor, so the suite needs no network and no API key. The latest
report is in [`docs/test-report.txt`](docs/test-report.txt).

## Data

All documents in `app/demo_data.py` are **synthetic**, modelled on the layout of public UC3M course guides
and FAU catalog pages. They are not official course data. No real student document or personal data is used,
and the registration gate refuses documents that contain student identifiers (Z-number, NIA, student e-mail).
Use only published or synthetic course documents.

## What is implemented and what is not

Implemented (A2 increments I1–I7, minimum slice + precedents): registration gate, mock and Claude
extraction, verbatim validator, flag engine, review workbench, dossier composer with lint, decision
service with escalation, precedents with staleness, single imported precedent, append-only audit log.

Planned, **not implemented** (A2 increment I9 and deployment): agreement spreadsheet importer (FR-23),
bulk precedent import (FR-19 bulk), CSV export (FR-24), registered level rule (FR-25), institutional SSO and
encryption at rest (NFR-07b), FR-17 revision request as a separate action (a new composition creates the
next revision instead), FR-18 recorded request objects.

## Known limitations

- The reference set is small and synthetic; extraction quality on real FAU syllabi is unproven.
- The mock extractor only reads labelled lines (`Credits: 3 credit hours`); it exists to test the pipeline,
  not to extract real documents.
- Student-data detection is pattern-based and can miss identifiers written in unusual formats.
- Conversion rules are registered per pair, not once per institution.
- One process, SQLite, no concurrency beyond optimistic version checks (409 on conflicting edits).

See [`AI_USAGE.md`](AI_USAGE.md) for how GenAI was used to build this repository.

## License

MIT — see [`LICENSE`](LICENSE).
