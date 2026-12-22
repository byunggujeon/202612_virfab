"""Private, versioned Lot application drafts and slot-based templates."""

import json
from datetime import UTC, datetime
from uuid import uuid4

from .commands import identifier, integer, require
from .data import encode

SCHEMA = """
CREATE TABLE IF NOT EXISTS notebook(
    run TEXT, actor TEXT, id TEXT, rev TEXT, lot TEXT, updated TEXT, body TEXT,
    PRIMARY KEY(run,actor,id)
);
"""


def items(db, run, actor):
    return {
        "items": [
            {"id": key, "rev": rev, "updated": updated, "body": json.loads(body)}
            for key, rev, updated, body in db.execute(
                "SELECT id,rev,updated,body FROM notebook WHERE run=? AND actor=? ORDER BY updated DESC",
                (run, actor),
            )
        ]
    }


def discard(db, run, actor, key, rev):
    require(isinstance(key, str) and isinstance(rev, str), "FIELD")
    deleted = db.execute(
        "DELETE FROM notebook WHERE run=? AND actor=? AND id=? AND rev=?",
        (run, actor, key, rev),
    )
    require(deleted.rowcount == 1, "DRAFT_CHANGED", 409)


def new_key(profile, qty, prior):
    return f"new/{profile}/{qty}/{prior or ''}"


def update(db, s, actor, request):
    key, rev, body = request["id"], request["rev"], request["body"]
    run = s["id"]
    require(isinstance(key, str) and 0 < len(key) <= 160 and isinstance(rev, str), "FIELD")
    if body is None:
        discard(db, run, actor, key, rev)
        return {"ok": True}
    require(s["status"] != "CLOSED", "CLOSED", 409)
    require(isinstance(body, dict) and len(encode(body)) <= 200000, "FIELD")
    require(
        all(
            isinstance(body[k], str)
            for k in (
                "name",
                "title",
                "objective",
                "profile",
                "prior",
                "lot",
                "newId",
                "carrier",
                "label",
            )
        ),
        "FIELD",
    )
    lot, qty = body["lot"], body["qty"]
    require(integer(qty, 1) and qty <= 25 and identifier(body["profile"]), "FIELD")
    if key.startswith("template/"):
        require(not lot and body["label"].strip() and not body["newId"], "FIELD")
    elif lot:
        current = s["lots"].get(lot)
        require(
            key == "lot/" + lot
            and current
            and current["slot_rev"] == body["slotRev"]
            and current["slot_map"] == body["slots"]
            and current["plan_rev"] == body["profile"],
            "STALE",
            409,
        )
    else:
        require(key == new_key(body["profile"], qty, body["prior"]), "FIELD")
    rows = body["rows"]
    require(isinstance(rows, list), "FIELD")
    seen = set()
    for row in rows:
        require(
            isinstance(row, dict)
            and identifier(row["step"])
            and identifier(row["recipe"])
            and isinstance(row["slots"], list)
            and row["slots"],
            "FIELD",
        )
        for slot in row["slots"]:
            require(
                integer(slot, 1) and slot <= 25 and (row["step"], slot) not in seen, "INVALID_SPLIT"
            )
            seen.add((row["step"], slot))
    old = db.execute(
        "SELECT rev FROM notebook WHERE run=? AND actor=? AND id=?", (run, actor, key)
    ).fetchone()
    require((old[0] if old else "") == rev, "DRAFT_CHANGED", 409)
    new_rev, updated = uuid4().hex, datetime.now(UTC).isoformat()
    db.execute(
        "INSERT OR REPLACE INTO notebook VALUES(?,?,?,?,?,?,?)",
        (run, actor, key, new_rev, lot, updated, encode(body)),
    )
    return {"id": key, "rev": new_rev, "updated": updated, "body": body}
