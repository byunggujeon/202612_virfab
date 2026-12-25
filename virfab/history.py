"""Admin cleanup of test data, within the caller's SQLite transaction."""

import hashlib
import json
from collections import Counter
from heapq import heapify

from .commands import ECO, LOT, OBSERVATION, identifier, require
from .data import encode
from .lineage import entry
from .p2 import published
from .scheduling import schedule
from .transport import EVENTS


def snapshot(db, run):
    row = db.execute(
        """SELECT state, (SELECT max(position) FROM audit WHERE run=runs.id)
           FROM runs WHERE id=?""",
        (run,),
    ).fetchone()
    require(row, "HISTORY_CHANGED", 409)
    # Include the audit position so a recreated Run with identical settings is distinct.
    version = hashlib.sha256(f"{row[1]}:{row[0]}".encode()).hexdigest()
    return json.loads(row[0]), version


def preview(db):
    items = []
    for (run,) in db.execute("SELECT id FROM runs ORDER BY id"):
        state, version = snapshot(db, run)
        returning = {
            state["moves"][v["active"]]["lot"]
            for v in state.get("vehicles", {}).values()
            if v["active"]
        }
        counts = Counter()
        for publication in state["publications"]:
            counts[publication["lot"]] += publication["count"]
        items.append(
            {
                "id": run,
                "version": version,
                "checkpoints": db.execute(
                    "SELECT count(*) FROM checkpoints WHERE run=?", (run,)
                ).fetchone()[0],
                "analyses": db.execute(
                    "SELECT count(*) FROM analyses WHERE run=?", (run,)
                ).fetchone()[0],
                "status": state["status"],
                "experiments": {key: e["lots"] for key, e in state["experiments"].items()},
                "snapshots": {
                    key: lot["snapshot"]["source_lot"]
                    for key, lot in state["lots"].items()
                    if (lot.get("snapshot") or {}).get("source_lot")
                },
                "families": [
                    r["sources"] + [d["id"] for d in r["destinations"]]
                    for r in state.get("sorts", {}).values()
                    if r["status"] == "DONE"
                ],
                "lots": [
                    {
                        "id": key,
                        "state": "SORTING"
                        if lot.get("sorting")
                        else "RETURNING"
                        if key in returning and not lot.get("move")
                        else lot["state"],
                        "qty": lot["qty"],
                        "observations": counts[key],
                    }
                    for key, lot in state["lots"].items()
                ],
            }
        )
    return {"items": items}


def remove_lots(db, state, lots):
    run = state["id"]
    require(lots <= state["lots"].keys(), "HISTORY_CHANGED", 409)
    require(
        all(
            state["lots"][k]["state"]
            in (
                "CREATED",
                "READY",
                "DONE",
                "WAIT_RESULT",
                "AT_SORTER",
                "PR_REVIEW",
                "STORED",
                "WAIT_MOVE",
                "PARTIAL_END",
            )
            and not state["lots"][k].get("sorting")
            for k in lots
        ),
        "LOT_BUSY",
        409,
    )
    for key, lot in state["lots"].items():
        source = (lot.get("snapshot") or {}).get("source_lot")
        require(source not in lots or key in lots, "SHARED_LINEAGE", 409, lots=[source, key])
    experiments = set()
    for key, exp in state["experiments"].items():
        linked = set(exp["lots"])
        if linked & lots:
            require(linked <= lots, "SHARED_EXPERIMENT", 409, experiment=key, lots=sorted(linked))
            experiments.add(key)
    sorts = set()
    for key, record in state.get("sorts", {}).items():
        linked = set(record["sources"])
        if record["status"] == "DONE":
            linked.update(d["id"] for d in record["destinations"])
        if linked & lots:
            require(linked <= lots, "SHARED_LINEAGE", 409, lots=sorted(linked))
            sorts.add(key)
    dispositions = {k for k, r in state.get("dispositions", {}).items() if r["lot"] in lots}
    uids = {uid for key in lots for uid in entry(state["lots"][key])}
    jobs = {key for key, job in state["jobs"].items() if job["lot"] in lots}
    moves = {key for key, move in state["moves"].items() if move["lot"] in lots}
    require(
        not any(v["active"] in moves for v in state.get("vehicles", {}).values()), "LOT_BUSY", 409
    )
    carriers = {state["lots"][k]["carrier"] for k in lots}
    holds = {key for key, hold in state["holds"].items() if hold["target"] in lots}
    observations = {r["obs_id"] for r in published(db, state, state["ms"]) if r["lot"] in lots}
    require(not any(a["job"] in jobs for a in state["equipment"].values()), "LOT_BUSY", 409)

    # Invalidate only snapshots and saved reports containing removed lots.
    for key, raw in db.execute("SELECT id,state FROM checkpoints WHERE run=?", (run,)).fetchall():
        if lots.intersection(json.loads(raw)["lots"]):
            db.execute("DELETE FROM checkpoints WHERE run=? AND id=?", (run, key))
    for key, rev, raw in db.execute(
        "SELECT id,rev,report FROM analyses WHERE run=?", (run,)
    ).fetchall():
        if lots.intersection(json.loads(raw)["lots"]):
            db.execute("DELETE FROM analyses WHERE run=? AND id=? AND rev=?", (run, key, rev))

    # Targets use separate ID namespaces. For example, a Lot can be named T1.
    def belongs(op, target):
        if op in EVENTS or op in ("STALE_MOVE", "YIELD_PORT", "RELIEVE_PORT"):
            return target in moves
        if op == "AUTO_RELEASE":
            return target in lots
        if op == "EXPIRE":
            return target in experiments
        if op == "DISPATCH":
            return (
                target in lots
                and target not in state["equipment"]
                and target not in state.get("vehicles", {})
            )
        return target in jobs

    db.executemany("DELETE FROM notebook WHERE run=? AND lot=?", ((run,k) for k in lots))
    for table in ("physical", "samples"):
        db.executemany(f"DELETE FROM {table} WHERE run=? AND uid=?", ((run, u) for u in uids))
    removed = [
        (run, pos)
        for pos, op, target in db.execute(
            "SELECT position,op,target FROM events WHERE run=?", (run,)
        )
        if belongs(op, target)
    ]
    db.executemany("DELETE FROM events WHERE run=? AND position=?", removed)
    # Keep sequence numbers stable for surviving event references and cursors.
    state["removed_events"] = state.get("removed_events", 0) + len(removed)
    state["queue"] = [event for event in state["queue"] if not belongs(event[3], event[4])]
    heapify(state["queue"])
    state["publications"] = [p for p in state["publications"] if p["lot"] not in lots]
    state["removed_moves"] = state.get("removed_moves", 0) + len(moves)
    state["removed_holds"] = state.get("removed_holds", 0) + len(holds)
    eps = {
        key
        for key, item in state["eps"].items()
        if item.get("job") in jobs or item.get("lot") in lots
    }
    for field, keys in (
        ("lots", lots),
        ("experiments", experiments),
        ("jobs", jobs),
        ("eps", eps),
        ("moves", moves),
        ("holds", holds),
        ("sorts", sorts),
        ("dispositions", dispositions),
    ):
        for key in keys:
            del state[field][key]

    if "intake" in state:
        from . import intake

        cfg = state["intake"]
        for field in ("bookings", "history"):
            cfg[field] = [r for r in cfg[field] if r.get("lot") not in lots]
        cfg["rev"] += 1
        intake.changed(state)

    records = db.execute(
        "SELECT position,actor,command_id,op,target FROM audit WHERE run=?", (run,)
    ).fetchall()
    for pos, actor, command, op, target in records:
        if (
            (op in LOT and target in lots)
            or (op == "MOVE" and target in carriers)
            or (op == "CANCEL_MOVE" and target in moves)
            or (op in ("SPLIT", "MERGE", "RESUME_LOT") and target in lots)
            or (op in ("SCAN_SORT", "CANCEL_SORT") and target in sorts)
            or (op in ("REQUEST_DISPOSITION", "SCRAP", "REWORK") and target in uids)
            or (op == "APPROVE_DISPOSITION" and target in dispositions)
            or (op in OBSERVATION and target in observations)
            or (op in ECO and target in experiments)
            or (op == "RELEASE" and target in holds)
        ):
            db.execute(
                "DELETE FROM commands WHERE run=? AND actor=? AND id=?", (run, actor, command)
            )
            db.execute("DELETE FROM audit WHERE position=?", (pos,))
    if any(
        l["state"] == "WAIT_MOVE" or l.get("wait") in ("PORT_FULL", "SOURCE_PORT", "DEST_FULL")
        for l in state["lots"].values()
    ):
        schedule(state, state["ms"] + 1, 50, "DISPATCH", run)
    state["rev"] += 1
    state["epoch"] += 1
    db.execute("UPDATE runs SET state=? WHERE id=?", (encode(state), run))


def delete(db, request):
    scope = request.get("scope")
    versions = request.get("runs")
    require(
        scope in ("lots", "runs", "all")
        and request.get("confirm") == "DELETE"
        and isinstance(versions, dict)
        and versions
        and all(identifier(k) for k in versions),
        "FIELD",
        400,
    )
    fields = {"scope", "runs", "confirm"}
    lots = []
    if scope == "lots":
        fields.add("lots")
        lots = request.get("lots")
        require(
            len(versions) == 1
            and isinstance(lots, list)
            and lots
            and all(identifier(k) for k in lots)
            and len(set(lots)) == len(lots),
            "FIELD",
            400,
        )
    require(set(request) == fields, "FIELD", 400)
    if scope == "all":
        require(
            versions.keys() == {row[0] for row in db.execute("SELECT id FROM runs")},
            "HISTORY_CHANGED",
            409,
        )
    for run, expected in versions.items():
        state, version = snapshot(db, run)
        require(state["status"] in ("PAUSED", "CLOSED"), "RUN_ACTIVE", 409)
        require(expected == version, "HISTORY_CHANGED", 409)
        if scope == "lots":
            remove_lots(db, state, set(lots))
        else:
            for table in ("samples", "physical", "events", "commands", "checkpoints", "analyses", "notebook"):
                db.execute(f"DELETE FROM {table} WHERE run=?", (run,))
            # Master revisions belong to the installation even when all Runs are gone.
            db.execute(
                "UPDATE audit SET run=NULL WHERE run=? AND op IN ('EDIT_MASTER','PUBLISH_MASTER')",
                (run,),
            )
            db.execute("DELETE FROM audit WHERE run=?", (run,))
            db.execute("DELETE FROM runs WHERE id=?", (run,))
    return {"ok": True, "scope": scope, "deleted": len(lots) if scope == "lots" else len(versions)}
