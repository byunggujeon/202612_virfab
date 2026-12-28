"""Lot-centred applications. Each right covers specific UID/visit pairs on one route."""

from collections import Counter, defaultdict

from . import issuance, p2
from .commands import (
    create_lot,
    digest,
    identifier,
    integer,
    lot_action,
    nonempty,
    prepare_jobs,
    require,
)
from .scheduling import LIMIT, schedule

OPEN = ("SUBMITTED", "RESERVED", "ALLOCATED", "APPROVED")
Q_ROUTE = ("M20.01", "M20.02", "M21.01")


def active(state, lot):
    for name in lot.get("trial_ids", []):
        exp = state["experiments"][name]
        if exp["status"] in (*OPEN, "ISSUED"):
            yield exp


def pending(state, lot, step):
    return any(
        (e["status"] in OPEN and step in e["gates"]) or step in e.get("change", {}).get("gates", [])
        for e in active(state, lot)
    )


def pin(master,rows):
    if hasattr(master,"enabled"):
        for row in rows:
            doc=master.enabled[row["recipe"]]
            row.update(content_hash=doc["content_hash"],condition_hash=doc["condition_hash"])


def terms(rows):
    return {(row["step"], uid): row["recipe"] for row in rows for uid in row["target"]}


def base_steps(lot):
    return lot.get("trial_route", lot["steps"])


def gate(lot, step):
    route = base_steps(lot)
    if step in Q_ROUTE and "M20.01" in route:
        return "M20.01"
    if step == "M23.01" and "M22.01" in route and lot["lifecycle"] != "RECEIVED":
        require(not lot.get("transfer"), "STARTED", 409)
        return "M22.01"
    return step


def check(state, lot, exp):
    require(lot["slot_rev"] == exp["slot_rev"] and lot["slot_map"] == exp["slots"], "STALE", 409)
    require(
        lot["lifecycle"] in ("CREATED", "ACTIVE", "RECEIVED", "FAB_OUT", "STORED")
        and lot["state"] not in ("DONE", "PARTIAL_END", "WAIT_RESULT")
        and not lot.get("sorting")
        and not lot.get("disposition")
        and not lot.get("blocked"),
        "LOCKED",
        409,
    )
    require(not lot.get("auto_split") and not lot.get("sort_stops"), "SORT_CONFLICT", 409)
    require(lot["plan_rev"] == "FULL" or lot["snapshot"], "PREREQUISITE")
    if (lot["snapshot"] or {}).get("model_rev") == p2.MODEL:
        require(
            all(
                r["step"] == "M15.05" and r["recipe"] in ("R-M15.05@1", "M15.SELECT@1")
                for r in exp["rows"]
            ),
            "P2_REQUIRED",
        )
    for gate in exp["gates"]:
        job = state["jobs"].get(lot["id"] + "/" + gate)
        if job:
            require(
                job["state"] == "PLANNED" and job["start_ms"] is None, "STARTED", 409, job=job["id"]
            )
            require(not job.get("lock") and not job["eps"], "SHARED_RIGHT", 409)
    assigned = terms(exp["rows"])
    for other in state["experiments"].values():
        if (
            other["id"] == exp["id"]
            or lot["id"] not in other["lots"]
            or other["status"] not in (*OPEN, "ISSUED")
        ):
            continue
        require(other.get("lot_scope"), "WIP_CONFLICT", 409, experiment=other["id"])
        require(
            not set(exp["gates"]).intersection(other.get("change", {}).get("gates", [])),
            "LOCKED",
            409,
        )
        for pair, recipe in terms(other["rows"]).items():
            require(
                pair not in assigned or assigned[pair] == recipe,
                "CONDITION_CONFLICT",
                409,
                experiment=other["id"],
                step=pair[0],
                uid=pair[1],
            )


def submit(engine, cmd, actor):
    state, m = engine.s, engine.master
    a = cmd["args"]
    name = a["lot"]
    require(
        identifier(name)
        and nonempty(a["title"])
        and nonempty(a["objective"])
        and integer(a["slot_rev"])
        and isinstance(a["rows"], list)
        and a["rows"]
    )
    if "create" in a:
        cfg = a["create"]
        require(
            isinstance(cfg, dict)
            and set(cfg) - {"prior"} == {"qty", "carrier", "plan_rev"}
            and integer(cfg["qty"], 1)
            and cfg["qty"] <= 25
            and a["slot_rev"] == 0,
            "INVALID_PLAN",
        )
        require(name not in state["lots"], "EXISTS", 409)
        slots = {f"{name}-W{i:02}": i for i in range(1, cfg["qty"] + 1)}
        prior = cfg.get("prior")
        require(not prior or "rms" not in state, "P2_REQUIRED")
        require(
            "prior" not in cfg or (cfg["plan_rev"] == "M15" and prior in ("FW-01", "FW-02")),
            "INVALID_PLAN",
        )
        lot = create_lot(
            engine,
            name,
            {
                "product": "NMOS_01",
                "slot_map": slots,
                "carrier": cfg["carrier"],
                "qty": cfg["qty"],
                "plan_rev": cfg["plan_rev"],
            },
        )
        if cfg["plan_rev"] != "FULL":
            snapshot = {"source": "SIM_INPUT", "model_rev": state["model"], "uid_map": slots, "units": "F08"}
            if prior:
                snapshot.update(model_rev=p2.MODEL, prior=prior, units="F07")
            lot_action(engine, lot, "IMPORT_STATE", snapshot, actor)
    else:
        lot = state["lots"].get(name)
        require(lot, "NOT_FOUND", 404)
        require(lot["slot_rev"] == a["slot_rev"], "STALE", 409)
    route = base_steps(lot)
    counts = Counter(route)
    gates = set()
    rows = []
    seen = set()
    for row in a["rows"]:
        require(isinstance(row, dict) and set(row) == {"step", "recipe", "target"}, "INVALID_SPLIT")
        step, recipe, uids = row["step"], row["recipe"], row["target"]
        require(
            identifier(step)
            and counts[step] == 1
            and identifier(recipe)
            and issuance.valid_recipe(m, step, recipe),
            "INVALID_FLOW",
        )
        require(
            isinstance(uids, list)
            and uids
            and all(identifier(uid) for uid in uids)
            and uids == [u for u in lot["uids"] if u in uids],
            "INVALID_TARGET",
        )
        for uid in uids:
            require((step, uid) not in seen, "INVALID_SPLIT")
            seen.add((step, uid))
        gates.add(gate(lot, step))
        rows.append(dict(row, lot=name))
    pin(m,rows)
    exp = {
        "id": cmd["target"],
        "pi": actor,
        "rev": 1,
        "status": "SUBMITTED",
        "lot_scope": True,
        "scope": lot["plan_rev"],
        "title": a["title"],
        "objective": a["objective"],
        "lots": [name],
        "plan_rev": 1,
        "split_rev": 1,
        "rows": rows,
        "gates": sorted(gates),
        "slot_rev": lot["slot_rev"],
        "slots": dict(lot["slot_map"]),
        "requested_ms": state["ms"],
        "patch": {},
    }
    check(state, lot, exp)
    state["experiments"][exp["id"]] = exp
    lot.setdefault("trial_ids", []).append(exp["id"])
    lot["rev"] += 1
    return exp


def signature(exp):
    return digest(
        {
            k: exp[k]
            for k in (
                "id",
                "pi",
                "title",
                "objective",
                "lots",
                "scope",
                "slots",
                "slot_rev",
                "rows",
                "reservation",
                "allocator",
                "gates",
            )
        }
    )


def reservation_targets(lot, exp):
    route = base_steps(lot)
    uids = {uid for row in exp["rows"] for uid in row["target"]}
    indices = sorted({route.index(row["step"]) for row in exp["rows"]})
    return {
        "uids": [uid for uid in lot["uids"] if uid in uids],
        "windows": {lot["id"]: [[i, i + 1] for i in indices]},
        "slot_revs": {lot["id"]: lot["slot_rev"]},
    }


def transition(engine, exp, op, a, actor, reason):
    s = engine.s
    lot = s["lots"][exp["lots"][0]]
    phase = exp["status"]
    if phase == "ISSUED":
        from . import trial_changes

        trial_changes.transition(engine, lot, exp, op, a, actor, reason)
        exp["rev"] += 1
        return
    if op in ("CANCEL", "APPROVE"):
        require(actor == exp["pi"], "FORBIDDEN", 403)
    if op in ("CANCEL", "RETURN"):
        require(phase in (*OPEN, "EXPIRED", "RETURNED"), "PHASE")
        if op == "CANCEL":
            require(a["scope"] == "ALL")
            exp.update(status="CANCELLED", feedback=reason)
        else:
            require(phase in OPEN and nonempty(a["feedback"]), "PHASE")
            exp.update(status="RETURNED", feedback=a["feedback"])
    else:
        require(op in ("RESERVE", "ALLOCATE", "APPROVE", "ISSUE"), "PHASE")
        check(s, lot, exp)
        if op == "RESERVE":
            require(phase in ("SUBMITTED", "EXPIRED"), "PHASE")
            require(
                a == dict(reservation_targets(lot, exp), ttl=a["ttl"])
                and integer(a["ttl"], 1)
                and s["ms"] + a["ttl"] <= LIMIT,
                "WIP_CONFLICT",
                409,
            )
            exp.update(status="RESERVED", reservation=a, expires=s["ms"] + a["ttl"])
            schedule(s, exp["expires"], 15, "EXPIRE", exp["id"])
        elif op == "ALLOCATE":
            require(phase == "RESERVED" and s["ms"] < exp["expires"], "EXPIRED")
            require(
                a["assignments"] == exp["rows"] and a["reservation_rev"] == exp["rev"],
                "CHANGED",
                409,
            )
            exp.update(status="ALLOCATED", allocator=actor, lot_revs={lot["id"]: lot["slot_rev"]})
            exp["hash"] = signature(exp)
        elif op == "APPROVE":
            require(
                phase == "ALLOCATED" and a == {"decision": "APPROVE", "content_hash": exp["hash"]},
                "APPROVAL_MISSING",
            )
            exp.update(
                status="APPROVED", approval={"actor": actor, "id": exp["hash"], "ms": s["ms"]}
            )
        else:
            require(
                phase == "APPROVED"
                and exp["approval"]["id"] == signature(exp) == exp["hash"]
                and a["approval_ids"] == [exp["hash"]]
                and a["expected_revs"] == exp["lot_revs"],
                "APPROVAL_MISSING",
            )
            require(lot["snapshot"] or lot["plan_rev"] == "FULL", "PREREQUISITE")
            issue(engine, lot, exp, actor)
    if phase in OPEN and exp["status"] not in OPEN and lot["state"] != "CREATED":
        schedule(s, s["ms"] + 1, 50, "DISPATCH", lot["id"])
    exp["rev"] += 1


def issue(engine, lot, exp, actor, retained=(), changed=None):
    s, m = engine.s, engine.master
    if not lot["jobs"]:
        prepare_jobs(engine, lot)
    lot.setdefault("trial_route", list(lot["steps"]))
    exp.update(status="ISSUED", issued_ms=s["ms"], issuer=actor, rights=list(retained))
    changed = set() if changed is None else changed
    for i, row in enumerate(exp["rows"][len(retained) :], 1 + len(retained)):
        step = row["step"]
        job = s["jobs"][lot["id"] + "/" + step]
        issuance.check_tools(s, job["tools"])
        key = f"{exp['id']}/{job['id']}/R{i}@{exp['plan_rev']}"
        recipe, params = m.recipe(step, {step: row["recipe"]}, s.get("settings"))
        if "rms" in s:
            require(all(row[k]==m.enabled[recipe][k] for k in ("content_hash","condition_hash")),"DRAFT_CHANGED",409)
        s["eps"][key] = {
            "id": key,
            "issue": exp["id"],
            "lot": lot["id"],
            "visit_id": job["id"],
            "step": step,
            "recipe": recipe,
            "params": params,
            "tools": job["tools"],
            "slot_map": {uid: lot["slot_map"][uid] for uid in row["target"]},
            "lot_scope": True,
            "hash": exp["hash"],
            "issued_ms": s["ms"],
        }
        lot.setdefault("trial_jobs", {})[key] = {}
        exp["rights"].append(key)
        changed.add(step)
    # The three Q-bound visits form one scheduling unit, including a POR-only large lot.
    if "M20.01" in lot["steps"] and (
        changed.intersection(Q_ROUTE)
        or (
            lot["qty"] > 21
            and s["jobs"][lot["id"] + "/M20.01"]["state"] == "PLANNED"
            and not s["jobs"][lot["id"] + "/M20.01"].get("batch_uids")
        )
    ):
        compile_visits(s, m, lot, Q_ROUTE)
        changed.difference_update(Q_ROUTE)
    for step in sorted(changed):
        compile_visits(s, m, lot, (step,))
    lot["rev"] += 1


def compile_visits(s, m, lot, steps):
    """Replace only unstarted visits. Keep one carrier, grouping compatible wafers by recipe."""
    keys = [lot["id"] + "/" + step for step in steps]
    original = [s["jobs"][k] for k in keys]
    require(all(j["state"] == "PLANNED" and not j["eps"] for j in original), "STARTED", 409)
    start = lot["jobs"].index(keys[0])
    end = start
    while end < len(lot["jobs"]) and s["jobs"][lot["jobs"][end]]["step"] in steps:
        end += 1
    # Only unstarted visits are replaced. Keep their previous arrangement for as-of queries.
    old_jobs = [s["jobs"][k] for k in lot["jobs"][start:end]]
    for old in lot["jobs"][start:end]:
        if old not in keys:
            del s["jobs"][old]
    lot.setdefault("trial_plans", []).append({"ms": s["ms"], "start": start, "jobs": old_jobs})
    assigned = defaultdict(dict)
    for e in active(s, lot):
        for key in e.get("rights", []):
            eps = s["eps"][key]
            if eps["step"] in steps:
                for uid in eps["slot_map"]:
                    assigned[eps["step"]].setdefault(uid, []).append(key)
    groups = defaultdict(list)
    split = steps == Q_ROUTE
    for uid in lot["uids"]:
        recipes = tuple(
            s["eps"][assigned[k][uid][0]]["recipe"] if uid in assigned[k] else m.steps[k]["recipe"]
            for k in steps
        )
        groups[recipes].append(uid)
    new = []
    for recipes, uids in groups.items():
        size = 21 if split else len(uids)
        for offset in range(0, len(uids), size):
            subset = uids[offset : offset + size]
            n = len(new) // len(steps) + 1
            for step, recipe, base in zip(steps, recipes, original):
                key = base["id"] + (f"~g{n}" if n > 1 else "")
                _, params = m.recipe(step, {step: recipe}, s.get("settings"))
                rights = {u: assigned[step][u] for u in subset if u in assigned[step]}
                for uid, ids in rights.items():
                    for right in ids:
                        lot["trial_jobs"][right][uid] = key
                j = dict(
                    base,
                    id=key,
                    completed={},
                    recipe=recipe,
                    params=params,
                    batch_uids=subset,
                    lot_eps=rights,
                    cohort=n,
                    rev=base["rev"] + 1,
                )
                if j.get("model") == p2.MODEL and step == "M15.05":
                    j["arm"] = "REF" if float(params["select"]) == 1 else "EXP"
                s["jobs"][key] = j
                new.append(key)
    lot["trial_plans"][-1]["count"] = len(new)
    lot["jobs"][start:end] = new
    lot["steps"][start:end] = [s["jobs"][key]["step"] for key in new]


def trace(state, lot, uid):
    """Only already executed visits contribute to this UID's observation."""
    return [
        key
        for name in lot["jobs"][: lot["cursor"] + 1]
        for key in state["jobs"][name].get("lot_eps", {}).get(uid, [])
        if uid in state["jobs"][name]["completed"]
    ]


def cleared(state, lot):
    actual = Counter()
    for name in lot["jobs"]:
        job = state["jobs"][name]
        for uid, keys in job.get("lot_eps", {}).items():
            for key in keys:
                eps = state["eps"][key]
                if (
                    lot["trial_jobs"][key][uid] != name
                    or eps["step"] != job["step"]
                    or eps["recipe"] != job["recipe"]
                    or eps["params"] != job["params"]
                    or eps["tools"] != job["tools"]
                    or eps["slot_map"].get(uid) != lot["slot_map"].get(uid)
                    or uid not in job["batch_uids"]
                ):
                    return False
                actual[key, uid] += 1
    expected = Counter()
    for e in active(state, lot):
        if e["status"] != "ISSUED":
            continue
        if e.get("versions"):
            from .trial_changes import signature as change_signature

            approved = next(
                (c for c in reversed(e["trial_history"]) if c["status"] in ("ISSUED", "CONFIRMED")),
                None,
            )
            if (
                not approved
                or approved["rows"] != e["rows"]
                or change_signature(approved) != e["hash"]
            ):
                return False
        elif e["hash"] != signature(e):
            return False
        if e["approval"]["id"] != e["hash"] or lot["slot_map"] != e["slots"]:
            return False
        if len(e["rights"]) != len(e["rows"]):
            return False
        for row, key in zip(e["rows"], e["rights"]):
            eps = state["eps"][key]
            if (
                ("rms" in state and (eps["content_hash"] != row["content_hash"] or eps["condition_hash"] != row["condition_hash"]))
                or eps["step"] != row["step"]
                or eps["recipe"] != row["recipe"]
                or set(eps["slot_map"]) != set(row["target"])
            ):
                return False
            owner = next((old for old in e.get("versions", []) if key in old["rights"]), e)
            if eps["issue"] != e["id"] or eps["hash"] != owner["approval"]["id"]:
                return False
            expected.update((key, u) for u in eps["slot_map"])
    return actual == expected
