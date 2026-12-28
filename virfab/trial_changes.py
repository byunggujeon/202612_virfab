"""Revision of issued Lot rights. Never rewrite a started visit or a previous EPS."""

from collections import defaultdict

from . import issuance
from . import lot_trials as trials
from .commands import digest, identifier, nonempty, require
from .scheduling import schedule


def snapshot(s, lot, e, change):
    gates = change["gates"]
    require(
        not any(
            set(gates).intersection(other.get("change", {}).get("gates", []))
            for other in trials.active(s, lot)
            if other["id"] != e["id"]
        ),
        "LOCKED",
        409,
    )
    trials.check(s, lot, dict(e, rows=change["rows"], gates=gates))
    jobs = {k: s["jobs"][k]["rev"] for k in lot["jobs"] if s["jobs"][k]["step"] in gates}
    return jobs


def propose(engine, lot, e, op, a, actor, reason):
    s, m = engine.s, engine.master
    cancel = op == "REQUEST_CANCEL"
    require(actor == e["pi"], "FORBIDDEN", 403)
    require(not e.get("change"), "PHASE")
    keys, patch = (a["jobs"], a["impact"]) if cancel else (a["affected"], a["patch"])
    require(
        isinstance(keys, list)
        and keys
        and all(identifier(k) for k in keys)
        and isinstance(patch, dict)
        and len(keys) == len(patch)
        and set(keys) == patch.keys(),
        "INVALID_TARGET",
    )
    old = trials.terms(e["rows"])
    new = dict(old)
    edits = []
    gates = set()
    for k in keys:
        require(
            trials.base_steps(lot).count(k) == 1 and isinstance(patch[k], dict) and patch[k],
            "INVALID_TARGET",
        )
        gates.add(trials.gate(lot, k))
        for uid, value in patch[k].items():
            pair = k, uid
            require(
                uid in lot["uids"] and identifier(value) and issuance.valid_recipe(m, k, value),
                "INVALID_TARGET",
            )
            prior = old.get(pair)
            if cancel:
                require(value == prior, "CHANGED", 409)
                del new[pair]
                shared = any(
                    other["id"] != e["id"]
                    and other["status"] == "ISSUED"
                    and pair in trials.terms(other["rows"])
                    for other in trials.active(s, lot)
                )
                action = "DETACH" if shared else "POR"
            else:
                require(prior != value, "NO_CHANGE")
                new[pair] = value
                action = "ADD" if not prior else "REPLACE"
            edits.append(
                {"step": k, "uid": uid, "before": prior, "after": new.get(pair), "action": action}
            )
    rows = [row for row in e["rows"] if row["step"] not in keys]
    for k in keys:
        groups = defaultdict(list)
        for uid in lot["uids"]:
            if (k, uid) in new:
                groups[new[k, uid]].append(uid)
        rows.extend(
            {"step": k, "recipe": v, "target": u, "lot": lot["id"]} for v, u in groups.items()
        )
    trials.pin(m,rows)
    why = reason if cancel else a["reason"]
    require(nonempty(why))
    c = {
        "kind": op,
        "author": actor,
        "reason": why,
        "edits": edits,
        "steps": keys,
        "rows": rows,
        "gates": sorted(gates),
        "version": e["plan_rev"] + 1,
        "ms": s["ms"],
        "base": e["hash"],
        "slots": lot["slot_map"],
        "status": "REVIEW" if cancel else "SUBMITTED",
    }
    route = trials.base_steps(lot)
    assigned = trials.terms(rows)
    c["reservation"] = {
        "uids": [u for u in lot["uids"] if any(pair[1] == u for pair in assigned)],
        "windows": {
            lot["id"]: [[i, i + 1] for i in sorted({route.index(row["step"]) for row in rows})]
        },
        "slot_revs": {lot["id"]: lot["slot_rev"]},
    }
    c["job_revs"] = snapshot(s, lot, e, c)
    if cancel:
        c["hash"] = signature(c)
    e["change"] = c


def signature(c):
    return digest(
        {
            k: v
            for k, v in c.items()
            if k not in ("status", "hash", "approval", "closed_ms", "closed_by", "feedback")
        }
    )


def transition(engine, lot, e, op, a, actor, reason):
    s = engine.s
    if op in ("REVISE", "REQUEST_CANCEL"):
        propose(engine, lot, e, op, a, actor, reason)
        return
    c = e.get("change")
    require(c, "PHASE")
    phase = c["status"]
    if op in ("CANCEL", "RETURN"):
        if op == "CANCEL":
            require(actor == e["pi"], "FORBIDDEN", 403)
            require(a["scope"] == "ALL")
        else:
            require(nonempty(a["feedback"]))
        c.update(
            status="CANCELLED" if op == "CANCEL" else "RETURNED", feedback=a.get("feedback", reason)
        )
    else:
        require(
            snapshot(s, lot, e, c) == c["job_revs"]
            and e["hash"] == c["base"]
            and lot["slot_map"] == c["slots"],
            "CHANGED",
            409,
        )
        if op == "ALLOCATE":
            require(
                phase == "SUBMITTED"
                and a["reservation_rev"] == e["rev"]
                and a["assignments"] == c["rows"],
                "CHANGED",
                409,
            )
            c.update(allocator=actor, status="ALLOCATED")
            c["hash"] = signature(c)
            return
        require(
            phase in ("REVIEW", "ALLOCATED", "APPROVED") and signature(c) == c["hash"],
            "CHANGED",
            409,
        )
        if op == "APPROVE":
            require(actor == e["pi"], "FORBIDDEN", 403)
            require(
                phase == "ALLOCATED" and a == {"content_hash": c["hash"], "decision": "APPROVE"},
                "APPROVAL_MISSING",
            )
            c.update(status="APPROVED", approval={"id": c["hash"], "actor": actor, "ms": s["ms"]})
            return
        if op == "CONFIRM_CANCEL":
            require(
                phase == "REVIEW" and a == {"approvals": [c["hash"]], "job_revs": c["job_revs"]},
                "CHANGED",
                409,
            )
            c.update(status="CONFIRMED", approval={"id": c["hash"], "actor": actor, "ms": s["ms"]})
        else:
            require(
                op == "ISSUE"
                and phase == "APPROVED"
                and c["approval"]["id"] == c["hash"]
                and c["approval"]["actor"] == e["pi"]
                and a == {"approval_ids": [c["hash"]], "expected_revs": c["job_revs"]},
                "APPROVAL_MISSING",
            )
            c["status"] = "ISSUED"
        require(not lot["holds"], "PREREQUISITE")
        # Keep the previous issued snapshot, including all original approvals.
        e.setdefault("versions", []).append(
            {
                k: e[k]
                for k in (
                    "rows",
                    "rights",
                    "approval",
                    "hash",
                    "issuer",
                    "issued_ms",
                    "plan_rev",
                    "gates",
                    "reservation",
                    "allocator",
                )
            }
        )
        retained = [
            key for row, key in zip(e["rows"], e["rights"]) if row["step"] not in c["steps"]
        ]
        e.update(
            rows=c["rows"],
            reservation=c["reservation"],
            plan_rev=c["version"],
            approval=c["approval"],
            hash=c["hash"],
            gates=sorted({row["step"] for row in c["rows"]}),
            allocator=c.get("allocator", e["allocator"]),
        )
        trials.issue(engine, lot, e, actor, retained, set(c["steps"]))
        if not e["rows"]:
            e["status"] = "CANCELLED"
    c.update(closed_ms=s["ms"], closed_by=actor)
    e.setdefault("trial_history", []).append(e.pop("change"))
    if lot["state"] != "CREATED":
        schedule(s, s["ms"] + 1, 50, "DISPATCH", lot["id"])
