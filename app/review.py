"""Review actions — approval point 1, per attribute (IF-06, FR-11, FR-13, CP3).

Attribute status machine (A2 Section 7.6):
    candidate  -> approved | corrected | rejected
    unresolved -> corrected only (the reviewer names the value and its source)
Only a recorded human action moves an attribute out of candidate/unresolved (AI-05).
"""
import json

from .db import DomainError, audit, get_pair, new_id, now, require_role, set_state

REVIEWABLE_STATES = ("extracted", "in_review", "dossier_ready", "dossier_approved")


def review_attribute(conn, actor, attr_id, action, expected_version, new_value=None, source_doc_id=None,
                     new_unit=None) -> dict:
    require_role(conn, actor, "reviewer", "review_attribute", attr_id)
    attr = conn.execute("SELECT * FROM attributes WHERE attr_id=?", (attr_id,)).fetchone()
    if not attr:
        raise DomainError(404, f"attribute {attr_id} not found")
    pair = get_pair(conn, attr["pair_id"])
    if pair["state"] not in REVIEWABLE_STATES:
        raise DomainError(409, f"pair is {pair['state']}; attributes cannot be reviewed")
    if attr["version"] != expected_version:  # EX-07: nothing written
        raise DomainError(409, f"version mismatch (current {attr['version']}); reload and retry")
    if action not in ("accept", "correct", "reject"):
        raise DomainError(422, "action must be accept, correct or reject")
    if action == "accept" and attr["status"] == "unresolved":
        raise DomainError(422, "an unresolved conflict can only be closed by a correction naming the value")
    if action == "correct" and (new_value is None or str(new_value).strip() == ""):
        raise DomainError(422, "correction without value")

    sources = json.loads(attr["sources"])
    value, unit, origin = attr["value"], attr["unit"], attr["origin"]
    status = {"accept": "approved", "correct": "corrected", "reject": "rejected"}[action]
    if action == "correct":
        value, origin = str(new_value).strip(), "corrected"
        unit = new_unit if new_unit is not None else unit
        if attr["status"] == "unresolved":
            # The reviewer must say which source the chosen value comes from.
            chosen = [s for s in sources if s["doc_id"] == source_doc_id]
            if not chosen:
                raise DomainError(422, "resolving a conflict requires source_doc_id of one listed source")
            unit = new_unit if new_unit is not None else chosen[0].get("unit")
    with conn:
        conn.execute("UPDATE attributes SET value=?, unit=?, status=?, origin=?, version=version+1 "
                     "WHERE attr_id=?", (value, unit, status, origin, attr_id))
        conn.execute("INSERT INTO review_actions VALUES (?,?,?,?,?,?,?)",
                     (new_id("RA"), actor, now(), attr_id, action, attr["value"], value))
        if action == "correct":
            conn.execute("UPDATE flags SET state='resolved' WHERE pair_id=? AND side=? AND attribute=? "
                         "AND type='conflict' AND state='open'", (attr["pair_id"], attr["side"], attr["name"]))
        # Any change after a dossier was composed invalidates it (approval binds to one revision).
        if pair["state"] in ("extracted", "dossier_ready", "dossier_approved"):
            set_state(conn, attr["pair_id"], "in_review")
        audit(conn, actor, f"review:{action}", attr_id,
              before={"value": attr["value"], "status": attr["status"]},
              after={"value": value, "status": status})
    return dict(conn.execute("SELECT * FROM attributes WHERE attr_id=?", (attr_id,)).fetchone())


def attributes_of(conn, pair_id) -> list[dict]:
    rows = conn.execute("SELECT * FROM attributes WHERE pair_id=?", (pair_id,)).fetchall()
    return [dict(r) | {"sources": json.loads(r["sources"])} for r in rows]


def history_of(conn, attr_id) -> list[dict]:
    return [dict(r) for r in conn.execute(
        "SELECT * FROM review_actions WHERE attr_id=? ORDER BY timestamp, action_id", (attr_id,))]
