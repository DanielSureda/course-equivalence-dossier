"""Dossier composer (IF-07, IF-08, D3, CP6): fixed template, no GenAI.

Only approved/corrected attributes go into the comparison table (FR-13); all
others go to open questions with their status. A lint blocks verdict language
outside quoted source passages (PR-08), so FR-15 holds by construction and is
still checked on every composition.
"""
import re

from .db import DomainError, audit, get_pair, new_id, now, require_role, set_state
from .flags import conversion_rule, open_flags
from .intake import aliases_of, documents_of
from .precedents import precedents_for
from .review import attributes_of
from .schema import ATTRIBUTES, LABELS

VERDICT_PATTERNS = [
    r"\bequivalen(t|ce|cy)\b", r"\bequivalente?s?\b", r"\brecommend", r"\brecomend", r"\d+\s?%",
    r"\bsimilar(ity)?\b", r"\baffinity\b", r"\bafinidad\b", r"\bscore\b", r"\bmatch(es|ing)?\b",
    r"\bshould be (approved|refused|accepted|rejected)\b", r"\bdear student\b",
]
Q_OPEN, Q_CLOSE = "«", "»"   # source passages are wrapped in these and excluded from the lint


def lint(text: str) -> list[str]:
    outside = re.sub(rf"{Q_OPEN}.*?{Q_CLOSE}", " ", text, flags=re.S)
    return [p for p in VERDICT_PATTERNS if re.search(p, outside, re.I)]


def _q(s: str) -> str:
    return Q_OPEN + re.sub(r"\s+", " ", s).strip().replace("|", "/") + Q_CLOSE


def _cell(a: dict | None) -> str:
    if not a:
        return "—"
    shown = a["value"] if a["kind"] == "scalar" or a["origin"] == "corrected" else None
    parts = []
    if shown:
        parts.append(f"**{shown}{' ' + a['unit'] if a['unit'] else ''}**"
                     + (" (corrected by reviewer)" if a["origin"] == "corrected" else ""))
    for s in a["sources"]:
        parts.append(f"{_q(s['quote'])} [{s['doc_id']} @{s['char_start']}–{s['char_end']}]")
    return "<br>".join(parts)


def render(conn, pair_id: str, revision: int) -> str:
    pair = get_pair(conn, pair_id)
    attrs = {(a["side"], a["name"]): a for a in attributes_of(conn, pair_id)}
    shown = {k: a for k, a in attrs.items() if a["status"] in ("approved", "corrected")}
    flags = open_flags(conn, pair_id)
    precedents = precedents_for(conn, pair_id)
    codes = ", ".join(a["code"] for a in aliases_of(conn, pair["host_record_id"]))
    escalation = conn.execute("SELECT * FROM escalations WHERE pair_id=? ORDER BY date DESC",
                              (pair_id,)).fetchone()

    lines = [f"# Course-pair evidence dossier — revision {revision}", "",
             "## 1. Pair",
             f"- Pair ID: {pair_id}",
             f"- UC3M course: {pair['uc3m_title']} ({pair['uc3m_code']}), {pair['course_type']}",
             f"- Host course record: {pair['host_record_id']} — codes on record: {codes}",
             "- Review status: " + (f"escalated to {escalation['receiving_body']}" if escalation
                                    else "attributes reviewed; this revision awaits dossier approval"),
             "- The decision is recorded separately by an authorized person; this dossier states no outcome.",
             "", "## 2. Prior decisions for this pair"]
    if not precedents:
        lines.append("- None recorded.")
    for p in precedents:
        stale = ("staleness unknown (imported without document snapshot)" if p["stale"] == "unknown"
                 else "documents unchanged since the decision" if not p["stale"]
                 else "POSSIBLY STALE — changed since the decision: " + ", ".join(p["stale"]))
        lines.append(f"- {p['date'][:10]}: outcome '{p['outcome']}' by {p['authority']}"
                     f"{' (imported)' if p['imported'] else ''}"
                     f"{', dossier rev. ' + str(p['dossier_revision']) if p['dossier_revision'] else ''}. {stale}.")
        if p["conditions"]:
            lines.append(f"  - Conditions: {p['conditions']}")
    lines += ["", "## 3. Reviewed attributes, side by side",
              "| Attribute | UC3M | Host |", "| --- | --- | --- |"]
    for name in ATTRIBUTES:
        lines.append(f"| {LABELS[name]} | {_cell(shown.get(('uc3m', name)))} | {_cell(shown.get(('host', name)))} |")

    lines += ["", "## 4. Credits"]
    cu, ch = shown.get(("uc3m", "credits")), shown.get(("host", "credits"))
    if cu and ch:
        lines.append(f"- Stated values: UC3M {cu['value']} {cu['unit']}; host {ch['value']} {ch['unit']}.")
        rule = conversion_rule(conn, pair_id)
        if cu["unit"] != ch["unit"] and rule:
            conv = float(ch["value"].replace(",", ".")) * rule["factor"] if ch["unit"] == "US credit hours" else None
            if conv is not None:
                lines.append(f"- Converted with registered rule {rule['doc_id']} {_q(rule['quote'])}: "
                             f"host {ch['value']} US credit hours -> {conv:g} ECTS.")
        elif cu["unit"] != ch["unit"]:
            lines.append("- No registered conversion rule: values are shown unconverted.")
    else:
        lines.append("- Credit values not yet reviewed on both sides.")

    lines += ["", "## 5. Open questions"]
    open_items = 0
    for (side, name), a in sorted(attrs.items()):
        if a["status"] not in ("approved", "corrected"):
            open_items += 1
            lines.append(f"- {side.upper()} {LABELS[name]}: status '{a['status']}'.")
    for f in flags:
        open_items += 1
        where = f"{f['side'].upper()} " if f["side"] else ""
        label = LABELS.get(f["attribute"], f["attribute"])
        if f["type"] == "conflict":
            vals = "; ".join(f"{v.get('value')}{' ' + v['unit'] if v.get('unit') else ''} "
                             f"[{v.get('doc_id')}]" for v in f["values"])
            lines.append(f"- {where}{label}: sources disagree — {vals}. Not resolved by the system.")
        elif f["type"] == "missing":
            lines.append(f"- {where}{label}: not stated in any readable document.")
        elif f["type"] == "unreadable_source":
            lines.append(f"- {where}{label}: source unreadable (no text layer).")
        elif f["type"] == "no_conversion_rule":
            lines.append("- Credits: no registered conversion rule.")
    if not open_items:
        lines.append("- None.")

    lines += ["", "## 6. Registered documents", "| ID | Side | Type | Language | Retrieved | SHA-256 | Readable |",
              "| --- | --- | --- | --- | --- | --- | --- |"]
    for d in documents_of(conn, pair_id):
        lines.append(f"| {d['doc_id']} | {d['side']} | {d['doc_type']} | {d['language'] or '—'} | "
                     f"{d['retrieval_date']} | {d['sha256'][:12]}… | {'yes' if d['readable'] else 'no'} |")
    model = conn.execute("SELECT model_version, prompt_version FROM extraction_runs WHERE pair_id=? AND "
                         "status='done' ORDER BY at DESC LIMIT 1", (pair_id,)).fetchone()
    if model:
        lines += ["", f"_Extraction: model {model['model_version']}, prompt {model['prompt_version']}. "
                      f"Text in «» is copied from the source documents; everything else is fixed template text._"]
    return "\n".join(lines) + "\n"


def compose(conn, actor, pair_id) -> dict:
    require_role(conn, actor, "reviewer", "compose_dossier", pair_id)
    pair = get_pair(conn, pair_id)
    if pair["state"] not in ("in_review", "dossier_ready"):
        raise DomainError(409, f"pair is {pair['state']}; review attributes before composing")
    pending = [f"{a['side']}:{a['name']}" for a in attributes_of(conn, pair_id) if a["status"] == "candidate"]
    if pending:
        raise DomainError(409, "attributes still in candidate status: " + ", ".join(pending))
    rev = (conn.execute("SELECT MAX(revision) m FROM dossiers WHERE pair_id=?", (pair_id,)).fetchone()["m"] or 0) + 1
    content = render(conn, pair_id, rev)
    hits = lint(content)
    if hits:  # should never happen with a fixed template; if it does, nothing is stored
        raise DomainError(500, f"template lint failed: {hits}")
    dossier_id = new_id("DOS")
    with conn:
        conn.execute("INSERT INTO dossiers VALUES (?,?,?,?,?,?,?,?)",
                     (dossier_id, pair_id, rev, content, actor, now(), None, None))
        set_state(conn, pair_id, "dossier_ready")
        audit(conn, actor, "compose_dossier", dossier_id, after={"pair_id": pair_id, "revision": rev})
    return {"dossier_id": dossier_id, "revision": rev, "content": content}


def approve(conn, actor, dossier_id, **bundled) -> dict:
    """IF-08, approval point 1. Approval never records a decision (FR-16, S8)."""
    require_role(conn, actor, "reviewer", "approve_dossier", dossier_id)
    if any(k in bundled for k in ("outcome", "decision")):
        from .db import log_rejection
        log_rejection(conn, actor, "approve_dossier", dossier_id, "decision bundled with approval")
        raise DomainError(422, "a decision cannot be recorded as part of dossier approval")
    d = conn.execute("SELECT * FROM dossiers WHERE dossier_id=?", (dossier_id,)).fetchone()
    if not d:
        raise DomainError(404, "dossier not found")
    latest = conn.execute("SELECT MAX(revision) m FROM dossiers WHERE pair_id=?", (d["pair_id"],)).fetchone()["m"]
    if d["revision"] != latest or get_pair(conn, d["pair_id"])["state"] != "dossier_ready":
        raise DomainError(409, "not the latest revision, or the pair changed after composition")
    with conn:
        conn.execute("UPDATE dossiers SET approved_by=?, approved_at=? WHERE dossier_id=?", (actor, now(), dossier_id))
        set_state(conn, d["pair_id"], "dossier_approved")
        audit(conn, actor, "approve_dossier", dossier_id, after={"revision": d["revision"]})
    return {"dossier_id": dossier_id, "revision": d["revision"]}


def dossiers_of(conn, pair_id):
    return [dict(r) for r in conn.execute("SELECT * FROM dossiers WHERE pair_id=? ORDER BY revision", (pair_id,))]


__all__ = ["compose", "approve", "lint", "render", "dossiers_of"]
