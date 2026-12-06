"""Extraction service (IF-04, IF-12) — the ONLY place GenAI is used (D1, AI-02).

One request per document, containing that document's text and nothing else
(AI-01, PR-02). Two interchangeable extractors:

* ClaudeExtractor  — calls the Anthropic Messages API (needs ANTHROPIC_API_KEY).
* GeminiExtractor  — same prompt on the Gemini API free tier (needs GEMINI_API_KEY).
* MockExtractor    — deterministic, rule-based; lets the tests, the CI and a
                     reviewer without an API key run the whole pipeline.

Both go through the same validator, so the mock cannot bypass CP2 either.
"""
import json
import os
import re
import time

from .db import DomainError, audit, get_pair, new_id, now, require_role, set_state
from .schema import ATTRIBUTES, RULE_TYPES
from .validator import MalformedOutput, validate

PROMPT_VERSION = "extract-v1"

SYSTEM_PROMPT = """You extract course attributes from ONE course document for an academic reviewer.
Return ONLY a JSON object: {"attributes": [{"name": ..., "value": ..., "unit": ..., "quote": ...}, ...]}
with exactly one entry for each of these names:
course_code, title, credits, contact_hours, level, topics, assessment, prerequisites.

Rules:
- "quote" must be copied character-for-character from the document and must contain the value.
- If the document does not state an attribute, return "value": null and "quote": null. Never infer,
  convert, estimate or use outside knowledge (e.g. do not derive a level from a course number).
- credits: "value" is the number as written; "unit" is exactly "ECTS" or "US credit hours".
- topics, assessment, prerequisites, title: "value" is a short faithful copy of the stated text.
- Do not compare courses, judge equivalence or add commentary."""


class ExtractionUnavailable(Exception):
    """Model timeout / 5xx (EX-01)."""


class MockExtractor:
    """Rule-based stand-in for the model: reads labelled lines ("Credits: 6 ECTS")."""

    model_version = "mock-rules-v1"
    LABELS = {
        "course_code": r"Course code|Código|Code",
        "title": r"Title|Título",
        "credits": r"Credits|Créditos",
        "contact_hours": r"Contact hours|Horas presenciales",
        "level": r"Level|Nivel|Curso",
        "topics": r"Topics|Temario|Course content",
        "assessment": r"Assessment|Evaluación|Grading",
        "prerequisites": r"Prerequisites?|Requisitos previos",
    }

    def extract(self, text: str, side: str) -> dict:
        out = []
        for name, labels in self.LABELS.items():
            m = re.search(rf"^[ \t]*(?:{labels})[ \t]*:[ \t]*(.*)$", text, re.M | re.I)
            if not m:
                out.append({"name": name, "value": None, "unit": None, "quote": None})
                continue
            start, end, rest = m.start(), m.end(), m.group(1).strip()
            if not rest:  # multi-line block: following lines until a blank line
                block = re.match(r"\n((?:[ \t]*\S.*(?:\n|$))+)", text[end:])
                if block:
                    rest = block.group(1).strip()
                    end = end + block.end()
            quote = text[start:end].strip()
            value, unit = rest, None
            if name == "credits":
                cm = re.search(r"(\d+(?:[.,]\d+)?)\s*(ECTS|credit hours?|credits?|créditos)", rest, re.I)
                if not cm:
                    out.append({"name": name, "value": None, "unit": None, "quote": None})
                    continue
                value = cm.group(1)
                unit = "ECTS" if cm.group(2).upper() in ("ECTS", "CRÉDITOS") else "US credit hours"
            elif name == "contact_hours":
                hm = re.search(r"\d+", rest)
                value = hm.group() if hm else None
            out.append({"name": name, "value": value, "unit": unit, "quote": quote if value else None})
        return {"attributes": out}


class ClaudeExtractor:
    def __init__(self, model: str | None = None):
        import anthropic  # imported lazily so the mock path needs no SDK

        if not os.getenv("ANTHROPIC_API_KEY"):
            raise DomainError(503, "ANTHROPIC_API_KEY is not set; use EXTRACTOR=mock")
        self.client = anthropic.Anthropic(timeout=60.0, max_retries=0)  # retries handled below (NFR-12)
        self.model_version = model or os.getenv("CLAUDE_MODEL", "claude-sonnet-5-5")
        self._errors = anthropic

    def extract(self, text: str, side: str) -> dict:
        try:
            msg = self.client.messages.create(
                model=self.model_version,
                # No temperature: API version 2026-10-21 rejects sampling parameters.
                # Thinking is on by default and counts toward max_tokens, so leave room.
                max_tokens=16000,
                system=SYSTEM_PROMPT,
                messages=[{"role": "user", "content": f"<document>\n{text}\n</document>"}],
            )
        except (self._errors.APITimeoutError, self._errors.APIConnectionError,
                self._errors.InternalServerError, self._errors.RateLimitError) as exc:
            raise ExtractionUnavailable(str(exc)) from exc
        raw = "".join(block.text for block in msg.content if block.type == "text").strip()
        raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw)
        try:
            return json.loads(raw)
        except json.JSONDecodeError as exc:
            raise MalformedOutput(f"not JSON: {exc}") from exc


class GeminiExtractor:
    """Same contract as ClaudeExtractor, on the Gemini API free tier (needs GEMINI_API_KEY).

    Added so the real-model evaluation can run without a paid key. Same prompt,
    one document per request, and the same verbatim validator downstream.
    """

    def __init__(self, model: str | None = None):
        from google import genai  # imported lazily so the mock path needs no SDK
        from google.genai import errors, types

        key = os.getenv("GEMINI_API_KEY")
        if not key:
            raise DomainError(503, "GEMINI_API_KEY is not set; use EXTRACTOR=mock")
        self.client = genai.Client(api_key=key)
        self.model_version = model or os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
        self._errors, self._types = errors, types

    def extract(self, text: str, side: str) -> dict:
        config = self._types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT,
            response_mime_type="application/json",
        )
        try:
            resp = self.client.models.generate_content(
                model=self.model_version,
                contents=f"<document>\n{text}\n</document>",
                config=config,
            )
        except self._errors.ServerError as exc:
            raise ExtractionUnavailable(str(exc)) from exc
        except self._errors.ClientError as exc:
            if exc.code in (408, 429):  # timeout / free-tier rate limit: retry with backoff
                raise ExtractionUnavailable(str(exc)) from exc
            raise
        raw = (resp.text or "").strip()
        raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw)
        try:
            return json.loads(raw)
        except json.JSONDecodeError as exc:
            raise MalformedOutput(f"not JSON: {exc}") from exc


def get_extractor():
    kind = os.getenv("EXTRACTOR", "mock").lower()
    if kind == "claude":
        return ClaudeExtractor()
    if kind == "gemini":
        return GeminiExtractor()
    return MockExtractor()


def _call_with_retries(extractor, text, side, backoff):
    """NFR-12 / EX-01 / EX-02: two retries with backoff for outages, one for malformed output."""
    attempts, malformed = 0, 0
    while True:
        attempts += 1
        try:
            return validate(text, extractor.extract(text, side)), attempts
        except ExtractionUnavailable as exc:
            if attempts >= 3:
                raise ExtractionUnavailable(f"failed after {attempts} attempts: {exc}") from exc
        except MalformedOutput as exc:
            malformed += 1
            if malformed >= 2:
                raise MalformedOutput(f"malformed twice: {exc}") from exc
        time.sleep(backoff * attempts)


def run_extraction(conn, pair_id, actor, extractor=None, doc_ids=None, backoff=None) -> list[dict]:
    """IF-04. Atomic per document: a failed document leaves no partial candidates."""
    from .flags import recompute

    require_role(conn, actor, "reviewer", "run_extraction", pair_id)
    pair = get_pair(conn, pair_id)
    if pair["state"] == "out_of_scope":
        raise DomainError(409, "pair is out of scope (UC3M elective): no extraction runs")
    if pair["state"] in ("decided", "escalated", "dossier_approved"):
        raise DomainError(409, f"pair is {pair['state']}; register a new document to reopen review")
    extractor = extractor or get_extractor()
    backoff = float(os.getenv("EXTRACTION_BACKOFF", "1.0")) if backoff is None else backoff
    query = "SELECT * FROM documents WHERE pair_id=?"
    docs = [d for d in conn.execute(query, (pair_id,)) if d["doc_type"] not in RULE_TYPES]
    if doc_ids:
        docs = [d for d in docs if d["doc_id"] in doc_ids]
    results = []
    for doc in docs:
        run_id = new_id("R")
        base = (run_id, pair_id, doc["doc_id"])
        if not doc["readable"]:
            with conn:
                conn.execute("INSERT INTO extraction_runs VALUES (?,?,?,?,?,?,?,?,?,?)",
                             (*base, "skipped_unreadable", 0, 0, None, None, None, now()))
            results.append({"doc_id": doc["doc_id"], "status": "skipped_unreadable"})
            continue
        try:
            (valid, rejected), attempts = _call_with_retries(extractor, doc["text"], doc["side"], backoff)
        except (ExtractionUnavailable, MalformedOutput) as exc:
            with conn:
                conn.execute("INSERT INTO extraction_runs VALUES (?,?,?,?,?,?,?,?,?,?)",
                             (*base, "failed", 3, 0, PROMPT_VERSION, extractor.model_version, str(exc), now()))
                audit(conn, actor, "extraction_failed", doc["doc_id"], after={"error": str(exc)})
            results.append({"doc_id": doc["doc_id"], "status": "failed", "error": str(exc)})
            continue
        with conn:  # replace this document's candidates atomically
            conn.execute("DELETE FROM candidates WHERE doc_id=?", (doc["doc_id"],))
            for c in valid:
                conn.execute("INSERT INTO candidates VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                             (new_id("C"), pair_id, doc["doc_id"], run_id, doc["side"], c["name"],
                              c["value"], c["unit"], c["quote"], c["char_start"], c["char_end"]))
            conn.execute("INSERT INTO extraction_runs VALUES (?,?,?,?,?,?,?,?,?,?)",
                         (*base, "done", attempts, len(rejected), PROMPT_VERSION, extractor.model_version,
                          json.dumps(rejected, ensure_ascii=False) if rejected else None, now()))
            audit(conn, actor, "extract", doc["doc_id"],
                  after={"valid": len(valid), "discarded": rejected, "model": extractor.model_version,
                         "prompt": PROMPT_VERSION})
        results.append({"doc_id": doc["doc_id"], "status": "done", "valid": len(valid),
                        "discarded": len(rejected)})
    with conn:
        recompute(conn, pair_id, prompt_version=PROMPT_VERSION, model_version=extractor.model_version)
        if get_pair(conn, pair_id)["state"] == "registered":
            set_state(conn, pair_id, "extracted")
    return results


__all__ = ["run_extraction", "MockExtractor", "ClaudeExtractor", "ExtractionUnavailable", "ATTRIBUTES"]
