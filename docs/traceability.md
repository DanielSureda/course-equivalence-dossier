# Requirements traceability — planned (A2 §8.5) vs implemented

Status: **Done** = implemented and tested · **Partial** = implemented with a stated simplification · **Not built** = planned only.

| Requirement | Component / module | Rule / control | Evidence (test) | Status |
| --- | --- | --- | --- | --- |
| FR-01 registration before extraction | intake | CP1, PR-01 | T-01 | Done |
| FR-02 originals unaltered | intake (SHA-256) | — | T-02 | Done |
| FR-03 English + Spanish, language recorded | intake | — | T-03 | Done (heuristic detection) |
| FR-04 extraction with passage | extraction, validator | CP2, PR-02, PR-03 | S1, T-05, extraction evaluation (Gemini, 100% on 4 docs) | Done |
| FR-05 missing flag, no inference | flags | PR-04 | S3, T-06 | Done |
| FR-06 credits + registered conversion rule | flags, dossier | PR-06 | S6, S12 | Done (rule per pair) |
| FR-07 scalar conflict / text side by side | flags | PR-04, PR-05 | S2, T-07, T-19 | Done |
| FR-08 merge equal values | flags | PR-04 | S1 (credits from 2 docs in S2) | Done |
| FR-09 prior decision surfaced | precedents | — | S4 | Done |
| FR-10 staleness | precedents | PR-09 (as changed by CH-20) | S5, S5b, S10 | Done |
| FR-11 review with history | review | state machine | T-08 | Done |
| FR-12 re-extraction keeps human values | flags | PR-07 | T-09, S3 | Done |
| FR-13 only reviewed values in comparison | dossier | PR-08 | T-10 | Done |
| FR-14 dossier contents | dossier | CP6 | S1, S2 | Done |
| FR-15 no verdict / score / advice | dossier | CP6, PR-08 lint | S7, T-10 | Done |
| FR-16 decision separate, role, revision | decision | CP4, PR-10 | S8, T-11, T-15 | Done |
| FR-17 revisions keep history | dossier | — | T-11 | Partial (new composition = new revision) |
| FR-18 re-extract only affected | extraction (`doc_ids`) | PR-07 | S3 | Partial (no request object) |
| FR-19 imported precedent | precedents | PR-09 | test_imported_precedent | Partial (single only) |
| FR-20 pair ID + TAI-linked aliases | intake, precedents | D6 | S10 | Done |
| FR-21 escalation, committee decides | decision | PR-10 | S9 | Done |
| FR-22 unreadable source | intake, flags | CP1, PR-04 | S11 | Done |
| FR-23 agreement importer | — | — | T-04 | Not built (I9) |
| FR-24 CSV export | — | — | T-17 | Not built (I9) |
| FR-25 level rule | — | PR-11 | T-18 | Not built (I9) |
| A1 FR-05 elective pairs out of scope (CH-19) | intake, extraction | — | S13 | Done |
| NFR-03 traceability | validator, dossier | CP2 | S1, T-05 | Done |
| NFR-05 review status visible | workbench | — | demo screenshots (report §8) | Done |
| NFR-04 audit retained | db (append-only triggers) | CP5 | test_audit_log_is_append_only, API audit test | Done |
| NFR-06 student privacy | intake | CP1 | T-14, API test | Done (pattern-based) |
| NFR-07a seeded roles, key server-side | main, db | gateway | API test (401/403) | Done |
| NFR-07b SSO, TLS, AES-256 | — | — | — | Not built (deployment) |
| NFR-11 authorized data only | intake | authorization basis required at registration | T-01 | Done |
| NFR-08 access control | decision | CP4 | S9, T-15 | Done |
| NFR-10 retained human authority | review, dossier, decision | CP3, CP4, CP6 | S7, S8 | Done |
| NFR-12 reliability | extraction | EX-01, EX-02 | T-16 | Done |
| AI-01 / AI-02 one document, extraction only | extraction | PR-02 | code review; system prompt | Done |
| AI-03 / AI-04 schema + verbatim quote | validator | CP2, PR-03 | T-05 (mutation) | Done |
| AI-05 two human approval points | review, dossier, decision | CP3, CP4 | S8, T-15 | Done |
| AI-06 model/prompt versions recorded | extraction runs, dossier footer | — | dossier footer | Partial (no registry UI) |
| NFR-01 / NFR-02 response time | — | — | — | Not measured |
| NFR-09 readability check | dossier | — | — | Not run (no tutor available) |
