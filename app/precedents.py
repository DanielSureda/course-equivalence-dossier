"""Precedent service (IF-11, FR-09, FR-10, FR-19, D6).

Precedents are keyed by pair identifier, never by a course code, so a renumbered
host course still finds its earlier decision (S10). Staleness (PR-09) compares
what the documents said when the decision was taken with what the currently
registered documents say:
  * code, credits, contact hours, level, prerequisites, title -> by normalized value
  * topics and assessment -> by normalized source passage text
"""
import json

from .db import DomainError, audit, get_pair, new_id, require_role
from .normalize import compare_key
from .schema import ATTRIBUTES

BY_PASSAGE = {"topics", "assessment"}


def current_snapshot(conn, pair_id) -> dict:
    snap = {"uc3m": {}, "host": {}}
    readable = {d["doc_id"] for d in conn.execute(
        "SELECT doc_id FROM documents WHERE pair_id=? AND readable=1", (pair_id,))}
    for c in conn.execute("SELECT * FROM candidates WHERE pair_id=?", (pair_id,)):
        if c["doc_id"] not in readable:
            continue
        key = compare_key(c["name"], c["quote"] if c["name"] in BY_PASSAGE else c["value"], c["unit"])
        snap[c["side"]].setdefault(c["name"], set()).add(key)
    return {side: {k: sorted(v) for k, v in attrs.items()} for side, attrs in snap.items()}


def stale_attributes(old: dict, new: dict) -> list[str]:
    changed = []
    for side in ("uc3m", "host"):
        for name in ATTRIBUTES:
            if old.get(side, {}).get(name, []) != new.get(side, {}).get(name, []):
                changed.append(f"{side}:{name}")
    return changed


def write_precedent(conn, pair_id, decision_id):
    """Called by the decision service inside its transaction (step 17 of Figure 3)."""
    passages = [{"side": a["side"], "name": a["name"], "value": a["value"], "sources": json.loads(a["sources"])}
                for a in conn.execute("SELECT * FROM attributes WHERE pair_id=? AND status IN "
                                      "('approved','corrected')", (pair_id,))]
    conn.execute("INSERT INTO precedents VALUES (?,?,?,?,?,?,?)",
                 (new_id("PR"), pair_id, decision_id, json.dumps(current_snapshot(conn, pair_id)),
                  json.dumps(passages, ensure_ascii=False), 0, None))


def import_precedent(conn, actor, pair_id, outcome, date, authority, source="manual") -> str:
    """FR-19 (single import). Imported precedents have no snapshot -> 'staleness unknown'."""
    require_role(conn, actor, "reviewer", "import_precedent", pair_id)
    get_pair(conn, pair_id)
    if outcome not in ("approve", "refuse", "condition"):
        raise DomainError(422, "outcome must be approve, refuse or condition")
    with conn:
        decision_id = new_id("DEC")
        conn.execute("INSERT INTO decisions VALUES (?,?,?,?,?,?,?,?)",
                     (decision_id, pair_id, None, outcome, None, authority, f"imported by {actor}", date))
        conn.execute("INSERT INTO precedents VALUES (?,?,?,?,?,?,?)",
                     (new_id("PR"), pair_id, decision_id, None, None, 1, source))
        audit(conn, actor, "import_precedent", pair_id, after={"outcome": outcome, "date": date,
                                                               "authority": authority})
    return decision_id


def precedents_for(conn, pair_id) -> list[dict]:
    now_snap = current_snapshot(conn, pair_id)
    out = []
    for p in conn.execute("SELECT p.*, d.outcome, d.conditions, d.authority, d.actor, d.date, d.dossier_revision "
                          "FROM precedents p JOIN decisions d ON d.decision_id=p.decision_id "
                          "WHERE p.pair_id=? ORDER BY d.date DESC", (pair_id,)):
        if p["snapshot"] is None:
            stale = "unknown"
        else:
            stale = stale_attributes(json.loads(p["snapshot"]), now_snap)
        out.append({"precedent_id": p["precedent_id"], "decision_id": p["decision_id"],
                    "outcome": p["outcome"], "conditions": p["conditions"], "authority": p["authority"],
                    "actor": p["actor"], "date": p["date"], "dossier_revision": p["dossier_revision"],
                    "imported": bool(p["imported"]),
                    "passages": json.loads(p["passages"]) if p["passages"] else [],
                    "stale": stale,
                    "applicable": stale == []})
    return out
