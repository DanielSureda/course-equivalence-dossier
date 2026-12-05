# Record of AI assistance

**AI used:** Claude (Anthropic) in claude.ai — for the code; the prototype's own extraction can also use the
Claude API (`EXTRACTOR=claude`).

## What GenAI did in building this repository

- Generated the first version of the whole codebase from my Assignment 2 design (components, interfaces,
  processing rules PR-01–PR-10, scenarios S1–S12 and tests T-01–T-19): `app/`, `tests/`, `scripts/`.
- Wrote the synthetic reference documents in `app/demo_data.py`.
- Drafted this README, CONTRIBUTING, the traceability table and the CI workflow.

## Decisions that are mine (from Assignments 1–2)

The problem, the stakeholder model, the requirements, the architecture (GenAI only in extraction,
deterministic flags, template-only dossier, two approval points, precedents keyed by pair ID), the scope
cut to the minimum slice + precedents, and keeping a mock extractor so the prototype runs without a key.

## Changes made against the design during implementation

- **CH-19** Elective pairs are refused at extraction (A1 FR-05 / S13 restored; it had dropped out of A2's
  requirement list).
- **Staleness compares documents, not reviewed values.** PR-09 said "current approved values"; comparing
  against approved values would never detect a changed syllabus, because re-extraction never overwrites an
  approved value (PR-07). The implementation compares the values in the documents registered now with
  those registered when the decision was taken.
- **Conflict after review.** A scalar value from a document registered after review is flagged as a conflict
  against the reviewed value (needed for S10), instead of being silently stored.
- Conversion rules are registered per pair instead of once per institution.

## What I verified myself  ← FILL IN BEFORE SUBMITTING

- [ ] Read every module and can explain what each does and which requirement it covers.
- [ ] Re-read the authority-critical code line by line: `validator.py`, `flags.py`, `decision.py`, `dossier.py` (lint).
- [ ] Ran `python -m pytest -v` on my machine — result: ___
- [ ] Ran the demonstration path in the README.
- [ ] Ran `EXTRACTOR=claude python -m scripts.evaluate_extraction` — result: ___
- [ ] Checked the gold labels in `scripts/evaluate_extraction.py` by hand.

## Generated output I rejected or changed

(Record here anything you change after reading the code.)

## Known limitations

See README → "Known limitations".
