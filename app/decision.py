"""Decision service — approval point 2 (IF-09, IF-10, D5, CP4, PR-10).

A decision is accepted only when ALL hold:
  * the actor has the 'decision' role — or the 'committee' role if the pair is escalated;
  * the referenced dossier revision is the latest one and has been approved;
  * it is its own request, separate from dossier approval.
Every rejected attempt is logged with its reason (EX-08).
"""
from .db import DomainError, audit, get_pair, log_rejection, new_id, now, require_role, roles_of, set_state
from .precedents import write_precedent


def escalate(conn, actor, pair_id, reason, receiving_body) -> str:
    require_role(conn, actor, "reviewer", "escalate", pair_id)
    pair = get_pair(conn, pair_id)
    if pair["state"] != "dossier_approved":
        raise DomainError(409, f"only a pair with an approved dossier can be escalated (state: {pair['state']})")
    if not reason or not receiving_body:
        raise DomainError(422, "reason and receiving body are required")
    eid = new_id("ESC")
    with conn:
        conn.execute("INSERT INTO escalations VALUES (?,?,?,?,?,?)",
                     (eid, pair_id, reason, receiving_body, actor, now()))
        set_state(conn, pair_id, "escalated")
        audit(conn, actor, "escalate", pair_id, after={"reason": reason, "receiving_body": receiving_body})
    return eid


def record_decision(conn, actor, pair_id, outcome, dossier_revision, conditions=None) -> str:
    pair = get_pair(conn, pair_id)

    def reject(status, reason):
        log_rejection(conn, actor, "record_decision", pair_id, reason)
        raise DomainError(status, reason)

    if pair["state"] == "escalated":
        needed, authority = "committee", "committee"
    else:
        needed, authority = "decision", "TAI"
    if needed not in roles_of(conn, actor):
        reject(403, f"recording this decision requires the '{needed}' role")
    if pair["state"] not in ("dossier_approved", "escalated"):
        reject(422, f"no approved dossier revision (pair state: {pair['state']})")
    latest = conn.execute("SELECT * FROM dossiers WHERE pair_id=? ORDER BY revision DESC LIMIT 1",
                          (pair_id,)).fetchone()
    if dossier_revision is None or latest is None or int(dossier_revision) != latest["revision"] \
            or not latest["approved_by"]:
        reject(422, "decision must reference the latest approved dossier revision")
    if outcome not in ("approve", "refuse", "condition"):
        reject(422, "outcome must be approve, refuse or condition")
    if outcome == "condition" and not conditions:
        reject(422, "a conditioned decision needs its conditions")

    did = new_id("DEC")
    with conn:
        conn.execute("INSERT INTO decisions VALUES (?,?,?,?,?,?,?,?)",
                     (did, pair_id, latest["revision"], outcome, conditions, authority, actor, now()))
        write_precedent(conn, pair_id, did)
        set_state(conn, pair_id, "decided")
        audit(conn, actor, "record_decision", pair_id,
              after={"outcome": outcome, "authority": authority, "dossier_revision": latest["revision"]})
    return did


__all__ = ["escalate", "record_decision", "require_role"]
