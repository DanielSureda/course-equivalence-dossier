# Record of AI assistance

**AI used:** Claude (Anthropic) in claude.ai for the code, and Claude Code for the fixes listed below. The
prototype's own extraction can use the Claude API (`EXTRACTOR=claude`) or the Gemini API free tier
(`EXTRACTOR=gemini`).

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

## What I verified myself

- [x] Read every module and can explain what each does and which requirement it covers.
- [x] Re-read the authority-critical code line by line: `validator.py`, `flags.py`, `decision.py`, `dossier.py` (lint).
- [x] Ran `python -m pytest -v` on my machine — result: 37 passed
- [x] Ran the demonstration path in the README.
- [x] Ran `EXTRACTOR=gemini python -m scripts.evaluate_extraction` (gemini-3.5-flash-lite, free tier) — result: 100% precision on all 8 attributes, 4 documents, 0 invented, 0 missed, 0 discarded by the validator. The Claude path (`EXTRACTOR=claude`) is implemented but was not evaluated, for cost reasons.
- [x] Gold labels in `scripts/evaluate_extraction.py` cross-checked against `app/demo_data.py`: 32/32 values match (incl. the two `None` values of `FAU_CYBER_THIN`).

## Generated output I rejected or changed

All four changes below were made with Claude Code (an AI coding assistant) at my direction, after I ran
the prototype myself. Each one is a separate commit in the repository history.

- **Claude extractor rejected `temperature`.** Running `EXTRACTOR=claude` failed with
  `TypeError: ... unexpected keyword argument 'temperature'`, because the installed Anthropic SDK targets an API
  version that no longer accepts sampling parameters. I removed `temperature=0` and raised `max_tokens` from 2000
  to 16000, because the model's thinking also counts toward that limit and could cut the JSON short. Side effect:
  the Claude path is no longer guaranteed to give identical output on every run.
- **Added a Gemini extractor (`EXTRACTOR=gemini`).** I did not want to pay for API credit just to run the
  evaluation. I asked for a third extractor on the Gemini API free tier. It uses the same prompt, the same
  one-document-per-request rule and the same verbatim validator, so the design (GenAI only in extraction, every
  value checked against a literal quote) is unchanged. The evaluation reported above was run with it.
- **Workbench returned HTTP 500 on pairs with open flags.** While taking the demo screenshots, the S2, S3 and S12
  pages failed with "Internal Server Error". In `pair.html`, `f.values` resolved to the Python `dict.values`
  method instead of the flag's `values` field. I fixed it and added a regression test
  (`test_pair_page_with_open_flags_renders`), so the suite went from 36 to 37 tests. The existing tests had not
  caught it because none of them rendered the page of a pair that has flags.
- **`no_conversion_rule` flag showed empty brackets.** The S12 flag read `3 US credit hours [] vs 6 ECTS []`. It
  now shows which side each value comes from: `3 US credit hours (HOST) vs 6 ECTS (UC3M)`.

## Known limitations

See README → "Known limitations".
