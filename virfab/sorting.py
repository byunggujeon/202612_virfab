"""Operator-controlled transfers at FULL route sorters and isolated scrap approval."""

from .commands import (
    digest,
    identifier,
    integer,
    nonempty,
    prepare_jobs,
    require,
    valid_scan,
)
from .lineage import PR_ROUTE
from .scheduling import schedule
from .transport import occupancy


def match(obj, rev):
    require(obj, "NOT_FOUND", 404)
    require(obj["rev"] == rev, "STALE", 409, current_rev=obj["rev"])
    return obj


def available(lot, phase="AT_SORTER"):
    require(
        lot
        and lot["state"] == phase
        and not lot["holds"]
        and not lot.get("blocked")
        and not lot.get("sorting")
        and not lot.get("disposition")
        and not lot["dry"],
        "LOCKED",
        409,
    )


def sequence(s, prefix):
    s["sort_seq"] = s.get("sort_seq", 0) + 1
    return f"{prefix}{s['sort_seq']}"


def plan(engine, cmd, actor):
    s = engine.s
    args, name = cmd["args"], cmd["target"]
    first = match(s["lots"].get(name), cmd["expected_rev"])
    available(first)
    require(nonempty(args["approval"]), "APPROVAL_MISSING")
    if cmd["op"] == "SPLIT":
        sources = [name]
        require(integer(args["map_rev"]) and args["map_rev"] == first["slot_rev"], "STALE", 409)
        groups, dests = args["groups"], args["destinations"]
        require(
            isinstance(groups, list)
            and isinstance(dests, list)
            and len(groups) == len(dests) >= 2
            and all(isinstance(g, list) and g and all(identifier(u) for u in g) for g in groups)
            and sorted(u for g in groups for u in g) == sorted(first["uids"]),
            "CONSERVATION",
        )
    else:
        sources = args["sources"]
        revisions = args["map_revs"]
        require(
            isinstance(sources, list)
            and len(sources) >= 2
            and sources[0] == name
            and all(identifier(k) for k in sources)
            and len(set(sources)) == len(sources)
            and isinstance(revisions, dict)
            and set(sources) == revisions.keys(),
            "INCOMPATIBLE",
        )
        for key in sources:
            lot = s["lots"].get(key)
            available(lot)
            rev = revisions[key]
            require(
                isinstance(rev, dict)
                and integer(rev.get("rev"))
                and integer(rev.get("slot_rev"))
                and rev == {"rev": lot["rev"], "slot_rev": lot["slot_rev"]},
                "STALE",
                409,
            )
            require(
                all(
                    lot.get(k) == first.get(k)
                    for k in (
                        "product",
                        "plan_rev",
                        "grade",
                        "checkpoint",
                        "location",
                        "handoff",
                        "priority",
                        "due_ms",
                    )
                )
                and lot["steps"][lot["cursor"] :] == first["steps"][first["cursor"] :]
                and set(lot["sort_stops"]).intersection(lot["steps"][lot["cursor"] :])
                == set(first["sort_stops"]).intersection(first["steps"][first["cursor"] :]),
                "INCOMPATIBLE",
            )
        groups = [[u for k in sources for u in s["lots"][k]["uids"]]]
        dests = [args["destination"]]
    tool = first["location"]
    asset = s["equipment"][tool]
    require(asset["status"] == "IDLE" and not asset.get("sorting"), "LOCKED", 409)
    used = occupancy(s, tool)
    free = [i for i in range(1, s["stations"][tool]["capacity"] + 1) if i not in used]
    require(len(dests) <= len(free), "PORT_CAPACITY")
    ids = set(s["lots"])
    carriers = {l["carrier"] for l in s["lots"].values()}
    for record in s.get("sorts", {}).values():
        if record["status"] not in ("DONE", "CANCELLED"):
            ids.update(d["id"] for d in record["destinations"])
            carriers.update(d["carrier"] for d in record["destinations"])
    for group, dest in zip(groups, dests):
        require(
            isinstance(dest, dict)
            and set(dest) == {"id", "carrier", "slot_map"}
            and identifier(dest["id"])
            and dest["id"] not in ids
            and dest["carrier"] not in carriers
            and valid_scan({"carrier": dest["carrier"], "slot_map": dest["slot_map"]}),
            "SLOT",
        )
        slots = dest["slot_map"]
        require(
            set(group) == slots.keys() and len(set(slots.values())) == len(group), "CONSERVATION"
        )
        ids.add(dest["id"])
        carriers.add(dest["carrier"])
    key = sequence(s, "S")
    order = {
        "id": key,
        "rev": 1,
        "op": cmd["op"],
        "sources": sources,
        "destinations": [dict(d, port=p) for d, p in zip(dests, free)],
        "status": "SOURCE",
        "actor": actor,
        "approval": args["approval"],
        "ms": s["ms"],
        "tool": tool,
        "moved": {},
        "scans": [],
        "original": {},
    }
    s.setdefault("sorts", {})[key] = order
    for src in sources:
        lot = s["lots"][src]
        order["original"][src] = {
            "carrier": lot["carrier"],
            "slot_map": dict(lot["slot_map"]),
            "slot_rev": lot["slot_rev"],
        }
        lot.update(sorting=key, wait="SORT_SCAN", rev=lot["rev"] + 1)
    asset.update(sorting=key, rev=asset["rev"] + 1)
    return order


def expected(order):
    return {
        **{
            k: {
                "carrier": v["carrier"],
                "slot_map": {u: n for u, n in v["slot_map"].items() if u not in order["moved"]},
            }
            for k, v in order["original"].items()
        },
        **{
            d["id"]: {
                "carrier": d["carrier"],
                "slot_map": {u: n for u, n in d["slot_map"].items() if u in order["moved"]},
            }
            for d in order["destinations"]
        },
    }


def close_order(s, order, status):
    order.update(status=status, end_ms=s["ms"])
    asset = s["equipment"][order["tool"]]
    asset.pop("sorting")
    asset["rev"] += 1
    for src in order["sources"]:
        lot = s["lots"][src]
        lot.pop("sorting")
        lot.update(wait="SORT", rev=lot["rev"] + 1)
    schedule(s, s["ms"] + 1, 50, "DISPATCH", order["tool"])


def retire(s, lot, lifecycle):
    for key in lot["jobs"][lot["cursor"] :]:
        job = s["jobs"][key]
        job.update(state="CANCELLED", reason=lifecycle, rev=job["rev"] + 1)
    lot.update(
        state="DONE",
        lifecycle=lifecycle,
        wait=None,
        qty=0,
        slot_map={},
        uids=[],
        location=None,
        port=None,
    )


def commit(engine, order):
    s = engine.s
    close_order(s, order, "DONE")
    first = s["lots"][order["sources"][0]]
    prior = first.get("prior_steps", []) + [
        s["jobs"][k]["step"]
        for k in first["jobs"][: first["cursor"]]
        if not s["jobs"][k].get("rework")
    ]
    remaining = first["steps"][first["cursor"] :]
    for dest in order["destinations"]:
        slots = dict(dest["slot_map"])
        child = {
            k: first[k]
            for k in (
                "product",
                "plan_rev",
                "grade",
                "checkpoint",
                "location",
                "handoff",
                "priority",
                "sort_stops",
                "lifecycle",
                "state",
                "wait",
            )
        }
        if "due_ms" in first:
            child["due_ms"] = first["due_ms"]
        child.update(
            id=dest["id"],
            port=dest["port"],
            carrier=dest["carrier"],
            slot_map=slots,
            qty=len(slots),
            uids=sorted(slots, key=slots.get),
            slot_rev=1,
            rev=1,
            steps=remaining,
            cursor=0,
            prior_steps=prior,
            ready_ms=s["ms"],
            jobs=[],
            snapshot=None,
            dry={},
            holds=[],
            parents=order["sources"],
            origin_sort=order["id"],
        )
        s["lots"][child["id"]] = child
        if order.get("pre_release"):
            child.update(state="CREATED", lifecycle="CREATED", wait=None, port=None)
            if first["snapshot"]:
                parent = first["snapshot"]
                snapshot = dict(
                    parent,
                    parent=parent["id"],
                    uid_map=slots,
                    id=digest([parent["id"], order["id"], child["id"], slots]),
                )
                if snapshot.get("fail_uid") not in slots:
                    snapshot.pop("fail_uid", None)
                if "source_uids" in snapshot:
                    snapshot["source_uids"] = {uid: snapshot["source_uids"][uid] for uid in slots}
                child["snapshot"] = snapshot
        else:
            prepare_jobs(engine, child)
    for key in order["sources"]:
        lot = s["lots"][key]
        lot.setdefault("entry_map", dict(lot["slot_map"]))
        lot.update(children=[d["id"] for d in order["destinations"]], slot_rev=lot["slot_rev"] + 1)
        retire(s, lot, "TRANSFERRED")


def automatic_split(engine, lot):
    """Use the same source and final scans as an operator-approved two-way split."""
    s = engine.s
    tool = lot["location"]
    asset = s["equipment"][tool]
    if asset["status"] != "IDLE" or asset.get("sorting") or lot["holds"]:
        return
    if s["stations"][tool]["capacity"] - len(occupancy(s, tool)) < 2:
        lot["wait"] = "SORT_PORT"
        return
    policy = lot["auto_split"]
    if policy["slot_rev"] != lot["slot_rev"] or lot.get("disposition") or lot.get("blocked"):
        lot["wait"] = "SORT"
        return
    cut = (lot["qty"] + 1) // 2
    groups = [lot["uids"][:cut], lot["uids"][cut:]]
    used = {v for l in s["lots"].values() for v in (l["id"], l["carrier"])}
    for record in s.get("sorts", {}).values():
        for d in record["destinations"]:
            used.update((d["id"], d["carrier"]))
    destinations = []
    for group in groups:
        while True:
            suffix = sequence(s, "Q")
            name = lot["id"][:70] + "-" + suffix
            carrier = lot["carrier"][:70] + "-" + suffix
            if name not in used and carrier not in used:
                break
        destinations.append(
            {"id": name, "carrier": carrier, "slot_map": {u: i for i, u in enumerate(group, 1)}}
        )
    order = plan(
        engine,
        {
            "op": "SPLIT",
            "target": lot["id"],
            "expected_rev": lot["rev"],
            "args": {
                "groups": groups,
                "destinations": destinations,
                "map_rev": policy["slot_rev"],
                "approval": f"M19 automatic split by {policy['actor']} at {policy['ms']} ms",
            },
        },
        policy["actor"],
    )
    order["automatic"] = True
    # Use the incoming job's independent slot snapshot for the simulated source scan.
    incoming = s["jobs"][lot["jobs"][lot["cursor"] - 1]]
    simulate_sort(engine, order, lot, destinations, incoming["slot_map"])
    if order["status"] != "DONE":
        return
    for name in lot["children"]:
        s["lots"][name].update(state="READY", wait=None)
    engine.log(50, "AUTO_SPLIT", lot["jobs"][lot["cursor"] - 1], order["id"])


def simulate_sort(engine, order, lot, destinations, slot_map):
    source = {
        lot["id"]: {"carrier": lot["carrier"], "slot_map": dict(slot_map)},
        **{d["id"]: {"carrier": d["carrier"], "slot_map": {}} for d in destinations},
    }
    final = {
        lot["id"]: {"carrier": lot["carrier"], "slot_map": {}},
        **{
            d["id"]: {"carrier": d["carrier"], "slot_map": dict(d["slot_map"])}
            for d in destinations
        },
    }
    for moved, actual in (([], source), (list(lot["uids"]), final)):
        scan(
            engine,
            {
                "op": "SCAN_SORT",
                "target": order["id"],
                "expected_rev": order["rev"],
                "args": {"moved": moved, "scan": actual},
            },
            "SYSTEM",
        )
        if order["status"] == "MISMATCH":
            return


def issue_groups(engine, lot, rows, exp, actor):
    """Pre-release FOUP preparation. No carrier has yet claimed the first tool's port."""
    s = engine.s
    zone = s["stations"][lot["location"]]["zone"]
    sorters = [
        key
        for key, tool in engine.master.tools.items()
        if tool["access"] == zone
        and tool["group"] in ("SRT", "BS")
        and s["equipment"][key]["status"] == "IDLE"
        and not s["equipment"][key].get("sorting")
    ]
    require(sorters, "SORTER_REQUIRED", zone=zone)
    tool = next(
        (
            key
            for key in sorters
            if s["stations"][key]["capacity"] - len(occupancy(s, key)) > len(rows)
        ),
        None,
    )
    require(tool, "PORT_CAPACITY")
    slots = exp["source_slots"][lot["id"]]
    destinations = [
        dict(row["destination"], slot_map={uid: slots[uid] for uid in row["target"]})
        for row in rows
    ]
    lot.update(
        state="AT_SORTER",
        location=tool,
        checkpoint="PRE_RELEASE",
        sort_stops=[],
        handoff="AUTO",
        port=next(
            i for i in range(1, s["stations"][tool]["capacity"] + 1) if i not in occupancy(s, tool)
        ),
    )
    order = plan(
        engine,
        {
            "op": "SPLIT",
            "target": lot["id"],
            "expected_rev": lot["rev"],
            "args": {
                "approval": exp["hash"],
                "map_rev": lot["slot_rev"],
                "groups": [row["target"] for row in rows],
                "destinations": destinations,
            },
        },
        actor,
    )
    order.update(pre_release=True, experiment=exp["id"])
    simulate_sort(engine, order, lot, destinations, slots)
    require(order["status"] == "DONE", "SCAN_MISMATCH", 409)


def scan(engine, cmd, actor):
    s = engine.s
    order = match(s.get("sorts", {}).get(cmd["target"]), cmd["expected_rev"])
    require(order["status"] not in ("DONE", "CANCELLED"), "PHASE")
    order["rev"] += 1
    if cmd["op"] == "CANCEL_SORT":
        require(not order["moved"], "STAGED", 409)
        close_order(s, order, "CANCELLED")
        return order
    require(s["equipment"][order["tool"]]["status"] == "IDLE", "LOCKED", 409)
    moved, actual = cmd["args"]["moved"], cmd["args"]["scan"]
    all_uids = {u for d in order["destinations"] for u in d["slot_map"]}
    require(
        isinstance(actual, dict)
        and all(identifier(k) and valid_scan(v) for k, v in actual.items()),
        "FIELD",
    )
    require(
        isinstance(moved, list)
        and len(set(moved)) == len(moved)
        and set(moved) <= all_uids - order["moved"].keys()
        and (bool(moved) == (order["status"] == "MOVING")),
        "INVALID_MOVE",
    )
    for uid in moved:
        order["moved"][uid] = {"transfer_id": sequence(s, "X"), "ms": s["ms"], "actor": actor}
    planned = expected(order)
    diff = {
        k: {"expected": planned.get(k), "actual": actual.get(k)}
        for k in planned.keys() | actual.keys()
        if planned.get(k) != actual.get(k)
    }
    order["scans"].append(
        {"actor": actor, "ms": s["ms"], "moved": moved, "scan": actual, "diff": diff}
    )
    if diff:
        order["status"] = "MISMATCH"
    elif order["moved"].keys() == all_uids:
        commit(engine, order)
    else:
        order["status"] = "MOVING"
    return order


def disposition(s, cmd, actor):
    key, args, op = cmd["target"], cmd["args"], cmd["op"]
    requests = s.setdefault("dispositions", {})
    if op == "APPROVE_DISPOSITION":
        record = match(requests.get(key), cmd["expected_rev"])
        require(
            record["status"] == "PENDING"
            and args["decision"] in ("APPROVE", "REJECT")
            and nonempty(args["evidence"]),
            "NO_EVIDENCE",
        )
        approved = args["decision"] == "APPROVE"
        record.update(
            status="APPROVED" if approved else "REJECTED",
            evidence=args["evidence"],
            approver=actor,
            decided_ms=s["ms"],
            rev=record["rev"] + 1,
        )
        lot = s["lots"][record["lot"]]
        if not approved:
            lot.pop("disposition")
        lot["rev"] += 1
        return record
    lot = match(
        next((l for l in s["lots"].values() if key in l["slot_map"]), None), cmd["expected_rev"]
    )
    if op == "REQUEST_DISPOSITION":
        require(nonempty(args["reason"]), "NO_EVIDENCE")
        if args["kind"] == "REWORK":
            require(
                lot["state"] == "PR_REVIEW"
                and lot["steps"][lot["cursor"]] == "M07.06"
                and key not in lot.get("reworked", {})
                and args.get("route") == PR_ROUTE,
                "REWORK_LIMIT",
            )
            available(lot, "PR_REVIEW")
        else:
            available(lot)
            require(args["kind"] == "SCRAP" and "route" not in args, "LOCKED")
        ident = sequence(s, "D")
        record = {
            "id": ident,
            "rev": 1,
            "uid": key,
            "lot": lot["id"],
            "slot_rev": lot["slot_rev"],
            "requester": actor,
            "ms": s["ms"],
            "status": "PENDING",
            "kind": args["kind"],
            "route": args.get("route"),
            "cause_job": lot["id"] + "/M07.05"
            if args["kind"] == "REWORK"
            else lot["jobs"][lot["cursor"] - 1],
            "reason": args["reason"],
        }
        requests[ident] = record
        lot.update(disposition=ident, rev=lot["rev"] + 1)
        return record
    record = requests.get(args["approval"])
    if op == "REWORK":
        require(
            key not in lot.get("reworked", {})
            and lot["state"] == "PR_REVIEW"
            and args["new_route"] == PR_ROUTE,
            "REWORK_LIMIT",
        )
    require(
        record
        and record["status"] == "APPROVED"
        and record["uid"] == key
        and record["kind"] == op
        and (op == "REWORK" or args["uid_set"] == [key])
        and record["lot"] == lot["id"]
        and lot.get("disposition") == record["id"]
        and record["slot_rev"] == lot["slot_rev"]
        and not lot["holds"],
        "NO_APPROVAL",
    )
    lot.pop("disposition")
    if op == "REWORK":
        ids = []
        for step in PR_ROUTE:
            origin = s["jobs"][lot["id"] + "/" + step]
            visit_id = origin["id"] + "~" + record["id"]
            job = {
                k: origin[k]
                for k in ("lot", "step", "tools", "params", "recipe", "experiment", "eps")
            }
            job.update(
                id=visit_id,
                rev=1,
                state="PLANNED",
                completed={},
                start_ms=None,
                end_ms=None,
                rework=record["id"],
                target_uid=key,
                attempt=2,
            )
            s["jobs"][visit_id] = job
            ids.append(visit_id)
        cursor = lot["cursor"]
        lot["steps"][cursor:cursor] = PR_ROUTE
        lot["jobs"][cursor:cursor] = ids
        lot.setdefault("reworked", {})[key] = record["id"]
        lot.update(state="READY", wait=None, ready_ms=s["ms"], rev=lot["rev"] + 1)
        record.update(
            status="REWORKING", operator=actor, executed_ms=s["ms"], rev=record["rev"] + 1
        )
        schedule(s, s["ms"] + 1, 50, "DISPATCH", lot["id"])
        return lot
    lot.setdefault("entry_map", dict(lot["slot_map"]))
    lot.setdefault("scrapped", {})[key] = lot["slot_map"].pop(key)
    lot["uids"].remove(key)
    lot.update(qty=lot["qty"] - 1, slot_rev=lot["slot_rev"] + 1, rev=lot["rev"] + 1)
    if not lot["qty"]:
        retire(s, lot, "SCRAPPED")
    record.update(status="SCRAPPED", operator=actor, executed_ms=s["ms"], rev=record["rev"] + 1)
    return lot


def execute(engine, cmd, actor):
    s = engine.s
    op = cmd["op"]
    if op in ("SPLIT", "MERGE"):
        return plan(engine, cmd, actor)
    if op in ("SCAN_SORT", "CANCEL_SORT"):
        return scan(engine, cmd, actor)
    if op == "RESUME_LOT":
        lot = match(s["lots"].get(cmd["target"]), cmd["expected_rev"])
        available(lot, "PR_REVIEW" if lot["state"] == "PR_REVIEW" else "AT_SORTER")
        lot.update(state="READY", wait=None, rev=lot["rev"] + 1, ready_ms=s["ms"])
        schedule(s, s["ms"] + 1, 50, "DISPATCH", lot["id"])
        return lot
    return disposition(s, cmd, actor)
