"""Flag engine (D2): deterministic merging and flagging. No GenAI here.

PR-04  missing / unreadable_source / conflict (scalar only) / merge equal values
PR-05  comparison normalization
PR-06  credits: conversion only through a registered conversion_rule document
PR-07  attributes a human approved, corrected or rejected are never overwritten
The engine never chooses between conflicting values.
"""
import json
import re

from .db import new_id
from .normalize import compare_key
from .schema import ATTRIBUTES, RULE_TYPES

HUMAN_OWNED = ("approved", "corrected", "rejected")
AUTO_FLAGS = ("missing", "conflict", "unreadable_source")


def _source(c) -> dict:
    return {"doc_id": c["doc_id"], "char_start": c["char_start"], "char_end": c["char_end"],
            "quote": c["quote"], "value": c["value"], "unit": c["unit"]}


def _upsert(conn, pair_id, side, name, value, unit, sources, status, prompt_version, model_version):
    row = conn.execute("SELECT * FROM attributes WHERE pair_id=? AND side=? AND name=?",
                       (pair_id, side, name)).fetchone()
    payload = json.dumps(sources, ensure_ascii=False)
    if row:
        if (row["value"], row["unit"], row["sources"], row["status"]) == (value, unit, payload, status):
            return
        conn.execute("UPDATE attributes SET value=?, unit=?, sources=?, status=?, version=version+1, "
                     "prompt_version=?, model_version=? WHERE attr_id=?",
                     (value, unit, payload, status, prompt_version, model_version, row["attr_id"]))
    else:
        conn.execute("INSERT INTO attributes VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                     (new_id("A"), pair_id, side, name, ATTRIBUTES[name], value, unit, payload, status,
                      "generated", 1, prompt_version, model_version))


def _flag(conn, pair_id, side, attribute, ftype, values=None):
    conn.execute("INSERT INTO flags VALUES (?,?,?,?,?,?,?)",
                 (new_id("F"), pair_id, side, attribute, ftype,
                  json.dumps(values, ensure_ascii=False) if values else None, "open"))


def recompute(conn, pair_id, prompt_version=None, model_version=None):
    """Rebuild candidate attributes and automatic flags for one pair. Call inside a transaction."""
    docs = conn.execute("SELECT * FROM documents WHERE pair_id=?", (pair_id,)).fetchall()
    conn.execute(f"DELETE FROM flags WHERE pair_id=? AND state='open' AND type IN "
                 f"({','.join('?' * len(AUTO_FLAGS))}, 'no_conversion_rule')", (pair_id, *AUTO_FLAGS))
    for side in ("uc3m", "host"):
        side_docs = [d for d in docs if d["side"] == side and d["doc_type"] not in RULE_TYPES]
        readable_ids = {d["doc_id"] for d in side_docs if d["readable"]}
        for name, kind in ATTRIBUTES.items():
            attr = conn.execute("SELECT * FROM attributes WHERE pair_id=? AND side=? AND name=?",
                                (pair_id, side, name)).fetchone()
            cands = [c for c in conn.execute(
                "SELECT * FROM candidates WHERE pair_id=? AND side=? AND name=? ORDER BY doc_id",
                (pair_id, side, name)) if c["doc_id"] in readable_ids]

            if attr and attr["status"] in HUMAN_OWNED:
                # PR-07: keep the human value; a differing value from a document the reviewer
                # has NOT seen yet is still flagged (S10, EX-09).
                if kind == "scalar" and attr["value"] is not None:
                    mine = compare_key(name, attr["value"], attr["unit"])
                    reviewed = {s["doc_id"] for s in json.loads(attr["sources"])}
                    others = [c for c in cands if c["doc_id"] not in reviewed
                              and compare_key(name, c["value"], c["unit"]) != mine]
                    if others:
                        _flag(conn, pair_id, side, name, "conflict",
                              [{"value": attr["value"], "unit": attr["unit"], "doc_id": "reviewed value"}]
                              + [_source(c) for c in others])
                continue

            if not cands:
                ftype = "unreadable_source" if side_docs and not readable_ids else "missing"
                _flag(conn, pair_id, side, name, ftype)
                if attr:
                    conn.execute("DELETE FROM attributes WHERE attr_id=?", (attr["attr_id"],))
                continue

            sources = [_source(c) for c in cands]
            if kind == "scalar":
                distinct = {compare_key(name, c["value"], c["unit"]) for c in cands}
                if len(distinct) > 1:
                    _upsert(conn, pair_id, side, name, None, None, sources, "unresolved",
                            prompt_version, model_version)
                    _flag(conn, pair_id, side, name, "conflict", sources)
                    continue
            # Equal scalar values merge into one entry with every source (FR-08);
            # text attributes keep every passage side by side (FR-07, CH-16).
            _upsert(conn, pair_id, side, name, cands[0]["value"], cands[0]["unit"], sources, "candidate",
                    prompt_version, model_version)

    # PR-06: credits in different units need a registered conversion rule.
    credits = {r["side"]: r for r in conn.execute(
        "SELECT * FROM attributes WHERE pair_id=? AND name='credits' AND value IS NOT NULL", (pair_id,))}
    if len(credits) == 2 and credits["uc3m"]["unit"] != credits["host"]["unit"] and not conversion_rule(conn, pair_id):
        _flag(conn, pair_id, None, "credits", "no_conversion_rule",
              [{"side": s, "value": r["value"], "unit": r["unit"]} for s, r in credits.items()])


def conversion_rule(conn, pair_id) -> dict | None:
    """Parse a registered rule such as '1 US credit hour = 2 ECTS'. Returns None if none is registered."""
    for d in conn.execute("SELECT * FROM documents WHERE pair_id=? AND doc_type='conversion_rule'", (pair_id,)):
        m = re.search(r"(\d+(?:[.,]\d+)?)\s*US credit hours?\s*=\s*(\d+(?:[.,]\d+)?)\s*ECTS", d["text"], re.I)
        if m:
            factor = float(m.group(2).replace(",", ".")) / float(m.group(1).replace(",", "."))
            return {"doc_id": d["doc_id"], "factor": factor, "quote": m.group(0)}
    return None


def open_flags(conn, pair_id):
    return [dict(f) | {"values": json.loads(f["values_json"]) if f["values_json"] else None}
            for f in conn.execute("SELECT * FROM flags WHERE pair_id=? AND state='open' "
                                  "ORDER BY side, attribute, type", (pair_id,))]
