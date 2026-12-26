"""Pause-boundary checkpoints. Only immutable rows referenced by the snapshot are inherited."""

import hashlib
import json

from .commands import Error, identifier, require
from .data import encode
from .physics import MODELS


def sources(s, keys):
    run = s["id"]
    return (
        (
            "events",
            "position,ms,phase,seq,op,target,detail",
            "run=? AND position<=? ORDER BY position",
            (run, s["watermark"]),
            s["watermark"] - s.get("removed_events", 0),
        ),
        (
            "samples",
            "id,uid,step,meta,data,curves,n,published",
            "run=? AND published<=? AND id IN (SELECT value FROM json_each(?)) ORDER BY id",
            (run, s["ms"], encode([p["id"] for p in s["publications"]])),
            len(s["publications"]),
        ),
        (
            "physical",
            "uid,step,fields",
            "run=? AND (uid,step) IN (SELECT json_extract(value,'$[0]'),json_extract(value,'$[1]') FROM json_each(?)) ORDER BY uid,step",
            (run, keys),
            len(json.loads(keys)),
        ),
    )


def signature(db, raw, keys):
    s = json.loads(raw)
    h = hashlib.sha256(raw.encode())
    h.update(keys.encode())
    for table, columns, where, args, expected in sources(s, keys):
        count = 0
        for row in db.execute(f"SELECT {columns} FROM {table} WHERE {where}", args):
            for value in row:
                content = value if isinstance(value, bytes) else encode(value).encode()
                h.update(len(content).to_bytes(8, "big"))
                h.update(content)
            count += 1
        require(count == expected, "BAD_CHECKPOINT", 409)
    return h.hexdigest()


def read(db, run, key):
    row = db.execute(
        "SELECT state,physical_keys,digest FROM checkpoints WHERE run=? AND id=?", (run, key)
    ).fetchone()
    require(row, "BAD_CHECKPOINT", 404)
    raw, keys, expected = row
    try:
        s = json.loads(raw)
        require(
            s["id"] == run
            and s["model"] in MODELS
            and s["status"] == "PAUSED"
            and signature(db, raw, keys) == expected,
            "BAD_CHECKPOINT",
            409,
        )
    except (ValueError, TypeError, KeyError, OverflowError) as exc:
        raise Error("BAD_CHECKPOINT", 409) from exc
    return s, keys


def command(db, s, cmd, actor):
    run = s["id"]
    require(
        cmd["target"] == run and cmd["expected_rev"] == s["rev"], "STALE", 409, current_rev=s["rev"]
    )
    require(s["status"] == "PAUSED", "MODE", 409)
    a = cmd["args"]
    key = a["checkpoint_id"]
    require(identifier(key))
    if cmd["op"] == "CHECKPOINT":
        require(
            not db.execute("SELECT 1 FROM checkpoints WHERE run=? AND id=?", (run, key)).fetchone(),
            "EXISTS",
            409,
        )
        raw = encode(s)
        keys = encode(
            [
                list(r)
                for r in db.execute(
                    "SELECT uid,step FROM physical WHERE run=? ORDER BY uid,step", (run,)
                )
            ]
        )
        db.execute(
            "INSERT INTO checkpoints VALUES(?,?,?,?,?,?,?,?,?)",
            (
                run,
                key,
                s["ms"],
                s["watermark"],
                actor,
                cmd["reason"],
                raw,
                keys,
                signature(db, raw, keys),
            ),
        )
    else:
        new = a["new_id"]
        require(identifier(new))
        require(not db.execute("SELECT 1 FROM runs WHERE id=?", (new,)).fetchone(), "EXISTS", 409)
        child, keys = read(db, run, key)
        require(
            child["master_rev"] == s["master_rev"]
            and child["model"] == s["model"]
            and child["ms"] <= s["ms"], "BAD_CHECKPOINT", 409
        )
        for table, cols, where, args, _ in sources(child, keys):
            db.execute(
                f"INSERT INTO {table} SELECT ?,{cols} FROM {table} WHERE {where}", (new, *args)
            )
        child.update(
            id=new,
            parent_run=run,
            parent_ms=child["ms"],
            checkpoint_id=key,
            epoch=0,
            rev=1,
            stop_reason="FORK",
            until=None,
        )
        child.pop("anchor_ns", None)
        child.pop("anchor_ms", None)
        db.execute("INSERT INTO runs VALUES(?,?)", (new, encode(child)))
    s["rev"] += 1
    return s
