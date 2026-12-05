# Contributing

This is a course prototype, but contributions and issues are welcome.

## Ground rules

1. **The system never decides.** No change may add text, scores or ranking that states or implies that two
   courses are equivalent (FR-15). The dossier lint (`app/dossier.py`) must keep passing.
2. **GenAI stays in the extraction service.** Comparison, flagging, rule application and composition are
   deterministic (AI-02). New GenAI uses need a documented reason and an updated reference-set run (AI-06).
3. **No real student data** in issues, fixtures or commits. Use synthetic or published course documents only.
4. **Tests first for authority controls.** Changes to the validator, flag engine, decision guard or lint come
   with a failing test before the fix.

## Workflow

```bash
pip install -r requirements.txt
python -m pytest -q
```

Use small commits with a message that names the requirement or test, e.g.
`flag engine: keep reviewer value on re-extraction (PR-07, T-09)`.
Open a pull request against `main`; CI runs the full test suite.
