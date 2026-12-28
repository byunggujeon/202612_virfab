"""Versioned commands. A transaction encloses every call and all derived state."""

import hashlib
import re
from heapq import heapify

from . import batch, data, handoff, lineage, maintenance, p2, pvd, realism, transport
from .engine import hold, schedule
from .scheduling import LIMIT

CLOCK = {"PLAY", "PAUSE", "RATE", "STEP", "ADVANCE", "CLOSE"}
LOT = {
    "CREATE_LOT",
    "IMPORT_STATE",
    "RELEASE_LOT",
    "HOLD",
    "PRIORITY",
    "FAB_OUT",
    "RECEIVE",
    "REVIEW_REWASH",
    "APPROVE_REWASH",
    "RETRY_INLINE",
    "ACCEPT_INLINE",
}
ECO = {
    "APPLY_LOT",
    "AUTO_ALLOCATE",
    "CREATE_EXP",
    "EDIT_PLAN",
    "EDIT_SPLIT",
    "SUBMIT",
    "RESERVE",
    "ALLOCATE",
    "APPROVE",
    "ISSUE",
    "RETURN",
    "REOPEN",
    "CANCEL",
    "CO_APPROVE",
    "REVISE",
    "REQUEST_CANCEL",
    "CONFIRM_CANCEL",
}
EQ = {"SET_TOOL_MODEL", "SET_PM", "SET_AUTO_PM", "FAIL", "REPAIR", "QUALIFY", "SET_DUMMY"}
INTAKE = {"SET_INTAKE", "BOOK_INTAKE", "CONTROL_INTAKE"}
EXTENSIONS = {
    "ENABLE_RECIPE":{"role":"ENGR","arguments":"recipe"},
    "SET_TOOL_MODEL": {"role": "EQ", "arguments": "settings,fleet_rev?"},
    "APPROVE_REWASH": {"role": "QA", "arguments": "evidence"},
    "RETRY_INLINE": {"role": "ENGR/QA", "arguments": "uids,evidence"},
    "ACCEPT_INLINE": {"role": "QA", "arguments": "evidence"},
    "SET_INTAKE": {"role": "OP", "arguments": "max_wip,plan?,at_ms?,delay_ms?"},
    "BOOK_INTAKE": {"role": "OP", "arguments": "lots,at_ms?,delay_ms?"},
    "CONTROL_INTAKE": {"role": "OP", "arguments": "action,lot?"},
    "APPLY_LOT": {
        "role": "ENGR",
        "arguments": "lot,slot_rev,title,objective,rows,create?,allocation?,copies?,draft?",
    },
    "AUTO_ALLOCATE": {"role": "ENGR", "arguments": "joint?"},
    "CHECKPOINT": {"role": "ADMIN", "arguments": "checkpoint_id"},
    "SET_AUTO_PM": {"role": "EQ", "arguments": "enabled,limit_wafers?,duration_min?,reset?"},
    "SCAN_SORT": {"role": "OP", "arguments": "moved,scan"},
    "CANCEL_SORT": {"role": "OP", "arguments": "없음"},
    "RESUME_LOT": {"role": "OP", "arguments": "없음"},
    "SET_DUMMY": {"role": "EQ", "arguments": "slot,status,limit"},
    "REVIEW_REWASH": {"role": "QA", "arguments": "uid,lower_nm,loss_nm,evidence"},
}
OBSERVATION = {"REQUEST_REMEASURE", "CORRECT"}
SORT = {
    "SPLIT",
    "MERGE",
    "SCAN_SORT",
    "CANCEL_SORT",
    "RESUME_LOT",
    "REWORK",
    "REQUEST_DISPOSITION",
    "APPROVE_DISPOSITION",
    "SCRAP",
}
SUPPORTED = (
    CLOCK
    | LOT
    | INTAKE
    | ECO
    | EQ
    | OBSERVATION
    | SORT
    | {"MOVE", "CANCEL_MOVE", "CHECKPOINT", "FORK", "SAVE_ANALYSIS"}
    | {"ENABLE_RECIPE", "CREATE_RUN", "RELEASE", "EDIT_MASTER", "PUBLISH_MASTER"}
)


class Error(Exception):
    def __init__(self, code, status=422, **details):
        super().__init__(code)
        self.status = status
        self.body = dict(ok=False, code=code, **details)


def require(condition, code="FIELD", status=422, **details):
    if not condition:
        raise Error(code, status, **details)


def integer(x, low=0):
    return type(x) is int and low <= x <= LIMIT


def identifier(x):
    return isinstance(x, str) and bool(re.fullmatch(r"[\w][\w.@-]{0,95}", x))


def nonempty(x):
    return isinstance(x, str) and bool(x.strip())


def digest(value):
    return hashlib.sha256(data.encode(value).encode()).hexdigest()


def canonical_roles(roles):
    """Read v1.0 contract labels and existing account records without rewriting them."""
    return {"ENGR" if role in ("PI", "PNA", "참여 PI") else role for role in roles}


def permitted(rule, roles):
    return bool(roles & canonical_roles(rule["role"].split("/")))


def validate(master, roles, cmd):
    require(
        isinstance(cmd, dict) and identifier(cmd.get("id")) and identifier(cmd.get("op")),
        "FIELD",
        400,
    )
    op = cmd["op"]
    rule = master.actions.get(op) or EXTENSIONS.get(op)
    require(rule, "UNKNOWN_OP", 400)
    require(permitted(rule, roles), "FORBIDDEN", 403)
    require(op in SUPPORTED, "UNSUPPORTED")
    keys = {"id", "op", "target", "expected_rev", "reason", "args"}
    if op in CLOCK:
        keys.add("epoch")
    require(
        set(cmd) == keys
        and nonempty(cmd["reason"])
        and identifier(cmd["target"])
        and integer(cmd["expected_rev"])
        and isinstance(cmd["args"], dict),
        "FIELD",
        400,
    )
    spec = rule["arguments"]
    fields = [] if spec in ("없음", "사유") else spec.split(",")
    required = {k for k in fields if not k.endswith("?")}
    allowed = {k.rstrip("?") for k in fields}
    allowed.update(
        {
            "CREATE_RUN": ["response", "settings", "policy", "scope"],
            "CREATE_EXP": ["read_samples"],
            "SUBMIT": ["allocation", "joint"],
            "RESERVE": ["joint"],
            "EDIT_PLAN": ["flow", "stops"],
            "APPROVE": ["valid_until"],
        }.get(op, [])
    )
    if (
        op == "SET_INTAKE"
        and isinstance(cmd["args"].get("plan"), dict)
        and cmd["args"]["plan"].get("plan_rev") != "FULL"
    ):
        require(permitted(master.actions["IMPORT_STATE"], roles), "FORBIDDEN", 403)
    if op == "RELEASE_LOT":
        allowed.update(("handoff", "sort_stops", "auto_split"))
    if op == "CREATE_LOT":
        allowed.add("grade")
    if op == "REPAIR":
        allowed.add("unit")
    if op == "IMPORT_STATE":
        allowed.update(("prior", "fail_uid", "source_lot", "source_rev"))
    require(required <= cmd["args"].keys() <= allowed, "FIELD", 400, fields=fields)
    if op in ("SUBMIT", "APPLY_LOT"):
        require(cmd["args"].get("allocation", "auto") in ("auto", "manual"), "FIELD", 400)
    if "joint" in cmd["args"]:
        joint = cmd["args"]["joint"]
        require(isinstance(joint, list) and all(identifier(key) for key in joint), "FIELD", 400)
        require(cmd["args"].get("allocation") != "manual", "FIELD", 400)


def clock(engine, cmd):
    s = engine.s
    op, args = cmd["op"], cmd["args"]
    require(cmd["target"] == s["id"], "NOT_FOUND", 404)
    require(
        integer(cmd["epoch"]) and cmd["epoch"] == s["epoch"], "STALE_CLOCK", 409, epoch=s["epoch"]
    )
    if op in ("PLAY", "STEP", "ADVANCE", "CLOSE"):
        require(s["status"] == "PAUSED", "MODE", 409)
    if op in ("PLAY", "RATE"):
        rate = args["rate"]
        require(integer(rate) and rate in (0, 1, 10, 60, 100, 600, 1000, 3600, 7200, 10000), "RATE")
        s["rate"] = rate
    if op == "PLAY":
        until = args.get("until")
        require(until is None or integer(until, s["ms"] + 1), "PAST")
        s.update(status="AUTO", until=until, stop_reason=None)
    elif op == "PAUSE":
        require(s["status"] == "AUTO", "MODE", 409)
        s.update(status="PAUSED", until=None, stop_reason="USER")
    elif op == "STEP":
        if not s["queue"]:
            raise Error("NO_NEXT", 409, flow=transport.congestion(s))
        engine.step()
    elif op == "ADVANCE":
        require(integer(args["until"], s["ms"]), "PAST")
        engine.advance(args["until"])
    elif op == "CLOSE":
        require(
            not s["queue"]
            and (s.get("intake", {}).get("plan") or {}).get("status") != "ACTIVE"
            and all(l["state"] == "DONE" for l in s["lots"].values())
            and all(
                e["status"] in ("ISSUED", "CANCELLED", "REFERENCED") and not e.get("change")
                for e in s["experiments"].values()
            ),
            "OPEN_WORK",
        )
        s["status"] = "CLOSED"
    s["epoch"] += 1
    s["rev"] += 1
    return s


def create_lot(engine, name, args):
    s = engine.s
    qty, profile, carrier = args["qty"], args["plan_rev"], args["carrier"]
    require(integer(qty, 1) and qty <= 25 and identifier(carrier), "SLOT")
    require(
        args["product"] == "NMOS_01" and identifier(profile) and profile in engine.master.flows,
        "INVALID_PLAN",
    )
    require(identifier(args.get("grade", "STANDARD")), "FIELD")
    require(
        all(
            name != d["id"] and carrier != d["carrier"]
            for order in s.get("sorts", {}).values()
            if order["status"] not in ("DONE", "CANCELLED")
            for d in order["destinations"]
        ),
        "RESERVED",
        409,
    )
    require(all(l["carrier"] != carrier for l in s["lots"].values()), "SLOT")
    slots = args["slot_map"]
    require(
        isinstance(slots, dict)
        and len(slots) == qty
        and all(identifier(k) for k in slots)
        and all(integer(i, 1) and i <= 25 for i in slots.values())
        and len(set(slots.values())) == qty,
        "SLOT",
    )
    require(not any(slots.keys() & lineage.entry(l).keys() for l in s["lots"].values()), "UID")
    steps = list(engine.master.flows[profile])
    missing = [k for k in steps if not engine.master.steps[k]["choices"]]
    require(not missing, "MISSING_TOOL", steps=missing)
    lot = dict(
        id=name,
        rev=1,
        steps=steps,
        cursor=0,
        uids=sorted(slots, key=slots.get),
        slot_rev=1,
        location=engine.master.steps[steps[0]]["choices"].split("|")[0],
        state="CREATED",
        lifecycle="CREATED",
        holds=[],
        priority="NORMAL",
        dry={},
        wait=None,
        jobs=[],
        snapshot=None,
        **args,
    )
    s["lots"][name] = lot
    lot.setdefault("grade", "STANDARD")
    return lot


def prepare_jobs(engine, lot, exp=None, row=None):
    s = engine.s
    changes = exp["patch"] if exp else {}
    single = (lot["snapshot"] or {}).get("model_rev") == p2.MODEL
    if single and row and row["group_id"] == "REF":
        changes = {}
    if row and row.get("conditions"):
        changes = {**changes, **row["conditions"]}
    if row and row.get("recipe"):
        changes = {**changes, row["step"]: row["recipe"]}
    visits = {}
    repeated = len(lot["steps"]) != len(set(lot["steps"]))
    for index, step in enumerate(lot["steps"]):
        visits[step] = visits.get(step, 0) + 1
        occurrence = visits[step]
        job_id = f"{lot['id']}/{step}" + (f"~{occurrence}" if occurrence > 1 else "")
        recipe, params = engine.master.recipe(step, changes, s.get("settings"))
        tools = engine.master.steps[step]["choices"].split("|")
        eps = None
        if exp:
            if step == row["step"]:
                tools = exp.get("common_tools", {}).get(lot["id"], row["tools"])
            eps = f"{exp['id']}/{job_id}@1"
            s["eps"][eps] = {
                "id": eps,
                "issue": exp["id"],
                "job": job_id,
                "recipe": recipe,
                "params": params,
                "tools": tools,
                "slot_map": lot["slot_map"],
                "hash": exp["hash"],
                "issued_ms": s["ms"],
            }
        s["jobs"][job_id] = {
            "id": job_id,
            "lot": lot["id"],
            "rev": 1,
            "state": "PLANNED",
            "step": step,
            "experiment": exp["id"] if exp else None,
            "eps": eps,
            "recipe": recipe,
            "params": params,
            "tools": tools,
            "completed": {},
            "start_ms": None,
            "end_ms": None,
        }
        lot["jobs"].append(job_id)
        job = s["jobs"][job_id]
        if repeated:
            job["visit"] = occurrence
        if exp:
            job["group_id"] = s["eps"][eps]["group_id"] = row["group_id"]
            if repeated or "flow" in exp or "destination" in row:
                details = {
                    "visit": occurrence,
                    "position": index,
                    "stop_after": index in exp.get("stops", []),
                    "source_lot": row["lot"],
                }
                job.update(details)
                s["eps"][eps].update(details)
            owners = [exp["id"]] + [
                key for key in exp.get("joint", {}) if lot["id"] in s["experiments"][key]["lots"]
            ]
            job["owners"] = owners
            s["eps"][eps].update(owners=owners, version=1)
        if single:
            job.update(arm=row["group_id"] if row else "REF", model=p2.MODEL)
            if eps:
                s["eps"][eps].update(arm=job["arm"], snapshot=lot["snapshot"]["id"], model=p2.MODEL)


def valid_scan(scan):
    return (
        isinstance(scan, dict)
        and set(scan) == {"carrier", "slot_map"}
        and identifier(scan["carrier"])
        and isinstance(scan["slot_map"], dict)
        and len(scan["slot_map"]) <= 25
        and all(
            identifier(uid) and integer(slot, 1) and slot <= 25
            for uid, slot in scan["slot_map"].items()
        )
    )


def transfer_action(engine, lot, op, args, actor):
    s = engine.s
    require(
        lot.get("handoff") == "MANUAL" and lot["state"] == "READY" and lot["ready_ms"] <= s["ms"],
        "EXIT_BLOCK",
    )
    if op == "FAB_OUT":
        require(
            lot["steps"][lot["cursor"]] == "M22.01"
            and not lot.get("transfer")
            and handoff.cleared(s, lot)
            and valid_scan(args["manifest"])
            and args["manifest"] == handoff.contents(lot)
            and integer(args["slot_rev"])
            and args["slot_rev"] == lot["slot_rev"]
            and nonempty(args["approval"]),
            "EXIT_BLOCK",
        )
        handoff.approve(s, lot, actor, args["approval"])
        lot["rev"] += 1
        result = lot
    else:
        transfer = lot.get("transfer")
        require(
            transfer
            and transfer["status"] in ("AWAIT_SCAN", "QUARANTINE")
            and lot["lifecycle"] == "FAB_OUT"
            and lot["location"] == s["jobs"][lot["id"] + "/M22.02"]["tool"],
            "PHASE",
        )
        require(
            integer(args["manifest_rev"]) and args["manifest_rev"] == transfer["manifest_rev"],
            "STALE",
            409,
        )
        require(valid_scan(args["scan"]), "FIELD")
        handoff.receive(s, lot, args["scan"], actor, hold)
        if transfer["status"] == "QUARANTINE":
            return transfer
        result = transfer
    schedule(s, s["ms"] + 1, 50, "DISPATCH", lot["id"])
    return result


def lot_action(engine, lot, op, args, actor, reason=None):
    s = engine.s
    require(lot["state"] != "DONE", "PHASE")
    require(not lot.get("sorting") and not lot.get("disposition"), "LOCKED", 409)
    if op == "HOLD":
        require(args["scope"] == "LOT" and nonempty(args["reason_code"]))
        hold(s, lot, args["reason_code"], actor)
        return
    if op == "APPROVE_REWASH":
        realism.rewash(engine, lot, args, actor)
    elif op in ("RETRY_INLINE", "ACCEPT_INLINE"):
        realism.inline_action(engine, lot, op, args, actor)
    elif op == "REVIEW_REWASH":
        require(lot.get("overdue") and args["uid"] in lot["dry"], "PHASE")
        require(
            nonempty(args["evidence"])
            and all(
                type(args[k]) in (int, float) and 0 <= args[k] <= LIMIT
                for k in ("lower_nm", "loss_nm")
            )
        )
        review = batch.rewash_review(args["lower_nm"], args["loss_nm"])
        lot.setdefault("reviews", []).append(dict(args, actor=actor, ms=s["ms"], **review))
    elif op == "PRIORITY":
        require(
            lot["lifecycle"] == "ACTIVE"
            and args["priority"] in ("HOT", "NORMAL")
            and (args.get("due_ms") is None or integer(args["due_ms"]))
        )
        before = {"priority": lot["priority"], "due_ms": lot.get("due_ms")}
        lot["priority"] = args["priority"]
        if "due_ms" in args:
            if args["due_ms"] is None:
                lot.pop("due_ms", None)
            else:
                lot["due_ms"] = args["due_ms"]
        after = {"priority": lot["priority"], "due_ms": lot.get("due_ms")}
        if before != after:
            lot.setdefault("priority_history", []).append(
                {"ms": s["ms"], "actor": actor, "reason": reason, "before": before, "after": after}
            )
        schedule(s, s["ms"] + 1, 50, "DISPATCH", lot["id"])
    else:
        require(lot["state"] == "CREATED", "PHASE")
        if op == "IMPORT_STATE":
            single = args["model_rev"] == p2.MODEL
            require(not single or "rms" not in s,"P2_REQUIRED")
            if single:
                require(not lot.get("trial_ids"), "P2_REQUIRED")
                require(
                    lot["plan_rev"] == "M15"
                    and args["units"] == "F07"
                    and args.get("prior") in ("FW-01", "FW-02")
                    and ("fail_uid" not in args or args["fail_uid"] in lot["uids"]),
                    "PREREQUISITE",
                )
            else:
                require(
                    args["model_rev"] == s["model"]
                    and args["units"] == "F08"
                    and not ({"prior", "fail_uid"} & args.keys()),
                    "PREREQUISITE",
                )
            require(
                lot["plan_rev"] != "FULL"
                and not lot["snapshot"]
                and args["uid_map"] == lot["slot_map"],
                "PREREQUISITE",
            )
            if args["source"] == "LOT_OUTPUT":
                source = s["lots"].get(args.get("source_lot"))
                require(
                    source
                    and not single
                    and source["state"] == "DONE"
                    and source["lifecycle"] == "MODULE_DONE"
                    and not source["holds"]
                    and source["snapshot"]["model_rev"] == s["model"]
                    and engine.master.steps[source["steps"][-1]]["successor"] == lot["steps"][0]
                    and set(source["slot_map"].values()) == set(lot["slot_map"].values()),
                    "PREREQUISITE",
                )
                require(
                    integer(args.get("source_rev"), 1) and args["source_rev"] == source["rev"],
                    "STALE",
                    409,
                    current_rev=source["rev"],
                )
                slots = {slot: uid for uid, slot in source["slot_map"].items()}
                mapping = {uid: slots[slot] for uid, slot in lot["slot_map"].items()}
                for uid, prior_uid in mapping.items():
                    fields = data.read_state(engine.db, s["id"], prior_uid)
                    data.save_state(engine.db, s["id"], uid, "INPUT", fields)
                args = dict(
                    args,
                    source_uids=mapping,
                    source_step=source["steps"][-1],
                    parent=source["snapshot"]["id"],
                    ms=s["ms"],
                )
            else:
                require(
                    args["source"] == "SIM_INPUT"
                    and not {"source_lot", "source_rev"}.intersection(args),
                    "PREREQUISITE",
                )
                data.upstream(engine.db, s, engine.model, lot, args.get("prior"))
            lot["snapshot"] = dict(args, id=digest([lot["id"], s["seed"], args]), actor=actor)
        elif op == "RELEASE_LOT":
            require(
                lot["plan_rev"] == args["plan_rev"] and integer(args["ready_ms"], s["ms"]),
                "INVALID_PLAN",
            )
            require(lot["plan_rev"] == "FULL" or lot["snapshot"], "PREREQUISITE")
            from . import lot_trials

            trials = list(lot_trials.active(s, lot))
            require(
                not any(e["status"] != "ISSUED" or e.get("change") for e in trials), "EPS_REQUIRED"
            )
            require(
                not trials or not (args.get("auto_split") or args.get("sort_stops")),
                "SORT_CONFLICT",
                409,
            )
            if not lot["jobs"]:
                require(
                    not any(
                        lot["id"] in e["lots"]
                        and e["status"] not in ("CANCELLED", "RETURNED", "EXPIRED")
                        for e in s["experiments"].values()
                    ),
                    "EPS_REQUIRED",
                )
                prepare_jobs(engine, lot)
            mode = args.get("handoff", "AUTO")
            stops = args.get("sort_stops", [])
            require(
                isinstance(stops, list)
                and all(step in lineage.STOPS for step in stops)
                and (
                    not stops
                    or (lot["plan_rev"] == "FULL" and not s["jobs"][lot["jobs"][0]]["eps"])
                ),
                "INVALID_PLAN",
            )
            lot["sort_stops"] = stops
            if "auto_split" in args:
                require(type(args["auto_split"]) is bool)
                if args["auto_split"]:
                    require(
                        lot["plan_rev"] == "FULL"
                        and lot["qty"] > 21
                        and not stops
                        and not s["jobs"][lot["jobs"][0]]["eps"],
                        "INVALID_PLAN",
                    )
                    lot["auto_split"] = {"actor": actor, "ms": s["ms"], "slot_rev": lot["slot_rev"]}
            require(
                mode == "AUTO" or (mode == "MANUAL" and "M22.01" in lot["steps"]), "INVALID_PLAN"
            )
            lot.update(
                state="READY",
                lifecycle="ACTIVE",
                ready_ms=args["ready_ms"],
                release_ms=args["ready_ms"],
                handoff=mode,
            )
            schedule(s, max(s["ms"] + 1, lot["ready_ms"]), 50, "DISPATCH", lot["id"])
    lot["rev"] += 1


def allocation(s, exp):
    lots = [s["lots"][key] for key in exp["lots"]]
    require(
        lots and all(l["state"] == "CREATED" and not l["jobs"] for l in lots), "WIP_CONFLICT", 409
    )
    for other in s["experiments"].values():
        if other.get("lot_scope") and other["status"] == "SUBMITTED":
            require(not set(exp["lots"]).intersection(other["lots"]), "WIP_CONFLICT", 409)
        if other != exp and other["status"] in ("RESERVED", "ALLOCATED", "APPROVED", "ISSUED"):
            require(not set(exp["lots"]).intersection(other["lots"]), "WIP_CONFLICT", 409)
    return lots


def plan_targets(lots, exp):
    return {
        "uids": [uid for lot in lots for uid in lot["uids"]],
        "windows": {lot["id"]: [0, len(exp.get("flow", lot["steps"]))] for lot in lots},
        "slot_revs": {lot["id"]: lot["slot_rev"] for lot in lots},
    }


def approval_hash(exp):
    fields = (
        "id",
        "pi",
        "scope",
        "title",
        "objective",
        "criteria",
        "plan_rev",
        "split_rev",
        "patch",
        "lots",
        "lot_revs",
        "rows",
        "reservation",
        "allocator",
    )
    return digest(
        {
            key: exp[key]
            for key in fields + ("joint", "common_tools", "flow", "stops", "source_slots")
            if key in exp
        }
    )


def experiment(engine, exp, op, a, actor, reason):
    from . import issuance, planning, sorting

    s, m = engine.s, engine.master
    phase = exp["status"]
    if op in ("REVISE", "REQUEST_CANCEL"):
        issuance.request(engine, exp, op, a, actor, reason)
        exp["rev"] += 1
        return
    if exp.get("change"):
        issuance.review(engine, exp, op, a, actor)
        exp["rev"] += 1
        return
    require(phase not in ("JOINED", "REFERENCED"), "LOCKED", 409)
    if op not in ("RESERVE", "ALLOCATE", "ISSUE", "RETURN", "CO_APPROVE"):
        require(actor == exp["pi"], "FORBIDDEN", 403)
    if op == "CO_APPROVE":
        issuance.co_approve(s, exp, a, actor)
    elif op == "RETURN":
        require(
            phase in ("SUBMITTED", "RESERVED", "ALLOCATED", "APPROVED") and nonempty(a["feedback"]),
            "PHASE",
        )
        issuance.unbind(s, exp)
        exp.update(status="RETURNED", feedback=a["feedback"])
    elif op == "REOPEN":
        require(phase in ("RETURNED", "EXPIRED") and a["source_rev"] == exp["rev"], "PHASE")
        exp.update(status="DRAFT")
    elif op == "CANCEL":
        require(phase not in ("ISSUED", "CANCELLED") and a["scope"] == "ALL", "ALREADY_ISSUED")
        issuance.unbind(s, exp)
        exp.update(status="CANCELLED")
    elif op == "EDIT_PLAN":
        require(
            phase == "DRAFT"
            and a["base_rev"] == exp["plan_rev"]
            and a["scope"] == exp["scope"]
            and isinstance(a["patch"], dict),
            "INVALID_FLOW",
        )
        canonical = m.flows[exp["scope"]]
        flow = a.get("flow", canonical)
        stops = a.get("stops", [])
        planning.validate_route(canonical, flow, stops)
        if flow != canonical or stops:
            exp.update(flow=flow, stops=sorted(stops))
        else:
            exp.pop("flow", None)
            exp.pop("stops", None)
        for step, revision in a["patch"].items():
            require(
                step in flow
                and identifier(revision)
                and revision in m.variants
                and m.variants[revision]["step"] == step,
                "INVALID_FLOW",
            )
        exp.update(patch=a["patch"], plan_rev=exp["plan_rev"] + 1, lots=[], rows=[])
    elif op == "EDIT_SPLIT":
        require(
            phase == "DRAFT"
            and isinstance(a["rows"], list)
            and a["rows"]
            and nonempty(a["criteria"]),
            "INVALID_SPLIT",
        )
        for row in a["rows"]:
            require(
                isinstance(row, dict)
                and set(row) - {"recipe", "conditions", "destination", "spare"}
                == {"lot", "group_id", "step", "tools", "target"}
                and identifier(row["group_id"]),
                "INVALID_SPLIT",
            )
            lot = s["lots"].get(row["lot"])
            require(
                lot
                and lot["state"] == "CREATED"
                and not lot["jobs"]
                and lot["plan_rev"] == exp["scope"]
                and isinstance(row["target"], list)
                and row["target"]
                and all(identifier(uid) for uid in row["target"])
                and row["step"] in exp.get("flow", lot["steps"])
                and exp["patch"].keys() <= set(exp.get("flow", lot["steps"])),
                "INVALID_SPLIT",
            )
            if "spare" in row:
                require(
                    row["spare"] is True
                    and row["group_id"] == "SPARE"
                    and "destination" in row
                    and "recipe" not in row
                    and "conditions" not in row,
                    "INVALID_SPLIT",
                )
            if "destination" in row:
                dest = row["destination"]
                require(
                    isinstance(dest, dict)
                    and set(dest) == {"id", "carrier"}
                    and all(identifier(k) for k in dest.values()),
                    "SLOT",
                )
            tools = row["tools"]
            if "conditions" in row:
                conditions = row["conditions"]
                require(
                    isinstance(conditions, dict)
                    and conditions
                    and not (lot["snapshot"] or {}).get("prior")
                    and ("recipe" not in row or row["step"] not in conditions)
                    and all(
                        k in exp.get("flow", lot["steps"])
                        and identifier(v)
                        and issuance.valid_recipe(m, k, v)
                        for k, v in conditions.items()
                    ),
                    "INVALID_FLOW",
                )
            if "recipe" in row:
                require(
                    not (lot["snapshot"] or {}).get("prior")
                    and identifier(row["recipe"])
                    and issuance.valid_recipe(m, row["step"], row["recipe"]),
                    "INVALID_FLOW",
                )
            require(
                isinstance(tools, list)
                and tools
                and len(tools) == len(set(tools))
                and set(tools) <= set(m.steps[row["step"]]["choices"].split("|")),
                "INVALID_SPLIT",
            )
        names = planning.validate_partition(s, a["rows"])
        validate_p2(s, exp, a["rows"])
        exp.update(
            lots=names, rows=a["rows"], criteria=a["criteria"], split_rev=exp["split_rev"] + 1
        )
    elif op == "SUBMIT":
        require(
            phase == "DRAFT"
            and exp["lots"]
            and a["plan_rev"] == exp["plan_rev"]
            and a["split_rev"] == exp["split_rev"],
            "MISSING_INPUT",
        )
        exp.update(status="SUBMITTED")
    elif op == "RESERVE":
        require(phase == "SUBMITTED", "PHASE")
        lots = allocation(s, exp)
        if any("destination" in r for r in exp["rows"]):
            planning.validate_partition(s, exp["rows"])
            exp["source_slots"] = {lot["id"]: dict(lot["slot_map"]) for lot in lots}
        else:
            exp.pop("source_slots", None)
        require(
            all(a[key] == value for key, value in plan_targets(lots, exp).items())
            and integer(a["ttl"], 1)
            and s["ms"] + a["ttl"] <= LIMIT,
            "WIP_CONFLICT",
        )
        issuance.bind(s, exp, a.get("joint", []))
        exp.update(status="RESERVED", expires=s["ms"] + a["ttl"], reservation=a)
        schedule(s, exp["expires"], 15, "EXPIRE", exp["id"])
    elif op == "ALLOCATE":
        require(phase == "RESERVED" and s["ms"] < exp["expires"], "EXPIRED")
        lots = allocation(s, exp)
        require(a["reservation_rev"] == exp["rev"] and a["assignments"] == exp["rows"], "CHANGED")
        exp.update(status="ALLOCATED", allocator=actor, lot_revs={l["id"]: l["rev"] for l in lots})
        exp["hash"] = approval_hash(exp)
    elif op == "APPROVE":
        require("valid_until" not in a, "FIELD")
        require(
            phase == "ALLOCATED"
            and exp["hash"] == a["content_hash"]
            and a["decision"] == "APPROVE",
            "CHANGED",
        )
        exp.update(status="APPROVED", approval={"id": exp["hash"], "actor": actor, "ms": s["ms"]})
    elif op == "ISSUE":
        validate_p2(s, exp, exp["rows"])
        require(phase == "APPROVED", "APPROVAL_MISSING")
        issuance.check_joint(s, exp, a["approval_ids"])
        require(approval_hash(exp) == exp["hash"] == exp["approval"]["id"], "CHANGED", 409)
        lots = allocation(s, exp)
        require(
            a["expected_revs"] == exp["lot_revs"] == {l["id"]: l["rev"] for l in lots},
            "CHANGED",
            409,
        )
        issued = []
        spare = []
        planning.validate_partition(s, exp["rows"])
        for source in lots:
            require(
                not source["holds"] and (source["snapshot"] or source["plan_rev"] == "FULL"),
                "PREREQUISITE",
            )
            rows = [r for r in exp["rows"] if r["lot"] == source["id"]]
            if "source_slots" in exp:
                require(source["slot_map"] == exp["source_slots"][source["id"]], "CHANGED", 409)
            if len(rows) > 1:
                sorting.issue_groups(engine, source, rows, exp, actor)
            for row in rows:
                lot = s["lots"][row["destination"]["id"]] if "destination" in row else source
                if row.get("spare"):
                    spare.append(lot["id"])
                    continue
                issuance.check_tools(s, exp.get("common_tools", {}).get(lot["id"], row["tools"]))
                if "flow" in exp:
                    lot["steps"] = list(exp["flow"])
                prepare_jobs(engine, lot, exp, row)
                issued.append(lot["id"])
                lot["rev"] += 1
        if "source_slots" in exp:
            exp["issued_lots"] = issued
            exp["spare_lots"] = spare
        exp.update(status="ISSUED", issued_ms=s["ms"], issuer=actor)
        issuance.issue_joint(s, exp, actor)
    else:
        require(False, "PHASE")
    exp["rev"] += 1


def interrupt_job(s, asset, actor, cause):
    job = s["jobs"][asset["job"]]
    require(job["state"] == "RUNNING" and not asset.get("unavailable"), "LOCKED", 409)
    lot = s["lots"][job["lot"]]
    pending = []
    keep = []
    for event in sorted(s["queue"]):
        ms, phase, _, op, target, detail = event
        # Existing dry time limits run even when a tool is stopped.
        if target == job["id"] and op in ("WAFER_END", "LOT_END", "DRY", "PVD_END"):
            pending.append([ms - s["ms"], phase, op, detail])
        else:
            keep.append(event)
    s["queue"] = keep
    heapify(s["queue"])
    key = hold(s, lot, "TOOL_INTERRUPTED", actor)
    s["holds"][key]["job"] = job["id"]
    s.setdefault("suspended", {})[job["id"]] = pending
    job.setdefault("interruptions", []).append(
        {"hold": key, "cause": cause, "ms": s["ms"], "completed": list(job["completed"])}
    )
    job.update(state="INTERRUPTED", rev=job["rev"] + 1)
    lot.update(state="INTERRUPTED", wait="TOOL_DOWN")


def resume_job(s, record, lot):
    job = s["jobs"][record["job"]]
    asset = s["equipment"][job["tool"]]
    require(
        asset["status"] == "REVIEW" and asset["job"] == job["id"] and job["state"] == "INTERRUPTED",
        "QUAL_REQUIRED",
        409,
    )
    for delay, phase, op, detail in s["suspended"].pop(job["id"]):
        schedule(s, s["ms"] + delay, phase, op, job["id"], detail)
    job["interruptions"][-1]["resumed_ms"] = s["ms"]
    asset.update(status="RUN", rev=asset["rev"] + 1)
    job.update(state="RUNNING", rev=job["rev"] + 1)
    lot.update(state="RUNNING", wait="Q_REVIEW" if lot.get("overdue") else None)


def equipment(engine, asset, op, a, actor, reason):
    if op == "SET_TOOL_MODEL":
        return realism.configure(engine, asset, a, actor)
    require(not asset.get("sorting"), "LOCKED", 409)
    s = engine.s
    state = asset["status"]
    unit = a.get("unit") if op == "REPAIR" else a.get("scope")
    if op == "FAIL" and unit in pvd.UNITS and a["affected"]:
        # Interrupt a busy subunit only with explicit acknowledgement of the exact job.
        require(
            engine.master.tools[asset["id"]]["group"] == "PVD"
            and state == "RUN"
            and a["affected"] == [asset["job"]]
            and nonempty(a["cause"])
            and not any(end > s["ms"] for _, end in asset["pm"]),
            "LOCKED",
        )
        job = s["jobs"][asset["job"]]
        require(job.get("cluster") and unit in pvd.occupied(job["cluster"]), "LOCKED")
        interrupt_job(s, asset, actor, a["cause"])
        job["interruptions"][-1]["unit"] = unit
        asset.update(status="DOWN", cause=a["cause"], failed_unit=unit)
        asset.setdefault("unit_history", []).append(
            dict(a, op=op, actor=actor, ms=s["ms"], job=job["id"])
        )
    elif op in ("FAIL", "REPAIR", "QUALIFY") and unit in pvd.UNITS:
        require(
            engine.master.tools[asset["id"]]["group"] == "PVD" and state in ("RUN", "IDLE"),
            "LOCKED",
        )
        disabled = asset.setdefault("unavailable", {})
        if op == "FAIL":
            require(
                nonempty(a["cause"])
                and a["affected"] == []
                and unit not in disabled
                and not any(end > s["ms"] for _, end in asset["pm"]),
                "LOCKED",
            )
            if asset["job"]:
                cluster = s["jobs"][asset["job"]].get("cluster")
                require(cluster and unit not in pvd.occupied(cluster), "UNIT_OCCUPIED", 409)
            disabled[unit] = "DOWN"
        elif op == "REPAIR":
            require(disabled.get(unit) == "DOWN" and nonempty(a["repair_record"]), "PHASE")
            disabled[unit] = "QUALIFY"
        else:
            require(disabled.get(unit) == "QUALIFY" and a["test_result"] == "PASS", "QUAL_FAIL")
            del disabled[unit]
            schedule(s, s["ms"] + 1, 50, "DISPATCH", asset["id"])
        asset.setdefault("unit_history", []).append(dict(a, op=op, actor=actor, ms=s["ms"]))
    elif op == "SET_DUMMY":
        slot, limit = a["slot"], a["limit"]
        capacity = int(engine.master.tools[asset["id"]]["batch_slots"])
        require(
            state == "IDLE" and capacity > 1 and integer(slot, 1) and slot <= capacity, "LOCKED"
        )
        require(
            a["status"] in ("APPROVED", "REVOKED", "CONTAMINATED", "RETIRED", "REPLACE")
            and (limit is None or integer(limit, 1))
        )
        d = batch.dummy(asset, slot)
        status = a["status"]
        if status == "REPLACE":
            asset.setdefault("retired", []).append(
                dict(d, retired_ms=s["ms"], retired_by=actor, disposal=reason)
            )
            d = {
                "id": f"D-{asset['id']}-{slot:02}@{len(asset['retired']) + 1}",
                "rev": 0,
                "uses": 0,
            }
            status = "REVOKED"
        else:
            require(d["status"] != "RETIRED", "LOCKED")
        d.update(
            status=status, limit=limit, actor=actor, reason=reason, ms=s["ms"], rev=d["rev"] + 1
        )
        asset.setdefault("dummies", {})[str(slot)] = d
        schedule(s, s["ms"] + 1, 50, "DISPATCH", asset["id"])
    elif op == "SET_AUTO_PM":
        require(type(a["enabled"]) is bool)
        group = engine.master.tools[asset["id"]]["group"]
        reset = a.get("reset", False)
        require(type(reset) is bool and not (reset and {"limit_wafers", "duration_min"} & a.keys()))
        rule = maintenance.settings(group) if reset else dict(asset["auto_pm"])
        limit = a.get("limit_wafers", rule["limit_wafers"])
        minutes = a.get("duration_min", rule["duration_min"])
        require(integer(limit, 25) and limit <= maintenance.maximum(group), "PM_LIMIT")
        require(integer(minutes, 1) and minutes <= 1440, "PM_DURATION")
        asset["auto_pm"] = {
            "enabled": a["enabled"],
            "actor": actor,
            "ms": s["ms"],
            "limit_wafers": limit,
            "duration_min": minutes,
        }
        schedule(s, s["ms"] + 1, 50, "DISPATCH", asset["id"])
    elif op == "SET_PM":
        start, end = a["start_ms"], a["end_ms"]
        require(
            integer(start, s["ms"] + 1)
            and integer(end, start + 1)
            and a["scope"] == "TOOL"
            and state == "IDLE"
            and all(start >= b or end <= x for x, b in asset["pm"]),
            "INVALID_WINDOW",
        )
        asset["pm"].append([start, end])
        schedule(s, start, 24, "PM_START", asset["id"])
        schedule(s, end, 5, "AVAILABLE", asset["id"])
    elif op == "FAIL":
        require(
            state in ("IDLE", "RUN")
            and not any(b > s["ms"] for _, b in asset["pm"])
            and a["scope"] == "TOOL"
            and a["affected"] == ([asset["job"]] if state == "RUN" else [])
            and nonempty(a["cause"]),
            "LOCKED",
        )
        if state == "RUN":
            interrupt_job(s, asset, actor, a["cause"])
        asset.update(status="DOWN", cause=a["cause"])
    elif op == "REPAIR":
        require(state == "DOWN" and "unit" not in a and nonempty(a["repair_record"]), "PHASE")
        asset.pop("auto_repair", None)
        asset.update(status="QUALIFY", repair=a["repair_record"])
    else:
        require(
            state == "QUALIFY" and a["test_result"] == "PASS" and a["scope"] == "TOOL", "QUAL_FAIL"
        )
        asset.update(status="REVIEW" if asset["job"] else "IDLE")
        if asset["job"]:
            lot = s["lots"][s["jobs"][asset["job"]]["lot"]]
            lot.update(wait="QA_REVIEW", rev=lot["rev"] + 1)
        schedule(s, s["ms"] + 1, 50, "DISPATCH", asset["id"])
    if op in ("FAIL", "REPAIR", "QUALIFY") and unit not in pvd.UNITS:
        if asset.get("failed_unit"):
            asset["unit_history"].append(
                dict(a, op=op, actor=actor, ms=s["ms"], unit=asset["failed_unit"], job=asset["job"])
            )
            if op == "QUALIFY":
                del asset["failed_unit"]
        asset.setdefault("service", []).append(
            dict(a, op=op, actor=actor, ms=s["ms"], job=asset["job"])
        )
    asset["rev"] += 1


def logistics(engine, cmd, actor):
    s = engine.s
    op, name, a = cmd["op"], cmd["target"], cmd["args"]
    if op == "MOVE":
        obj = next((l for l in s["lots"].values() if l["carrier"] == name), None)
    elif op == "CANCEL_MOVE":
        obj = s["moves"].get(name)
    elif op == "RESUME_LOT":
        obj = s["lots"].get(name)
    else:
        obj = s["vehicles"].get(name)
    require(obj, "NOT_FOUND", 404)
    require(obj.get("rev") == cmd["expected_rev"], "STALE", 409, current_rev=obj.get("rev"))
    if op == "MOVE":
        require(
            obj["state"] in ("READY", "STORED")
            and obj["lifecycle"] in ("ACTIVE", "STORED")
            and not obj["holds"]
            and not obj.get("transfer")
            and not obj.get("blocked"),
            "LOCKED",
            409,
        )
        require(
            integer(a["slot_rev"], 1)
            and a["slot_rev"] == obj["slot_rev"]
            and a["from"] == obj["location"],
            "STALE",
            409,
        )
        dest = a["to"]
        require(
            identifier(dest)
            and dest != a["from"]
            and s["stations"].get(dest, {}).get("kind") == "STOCKER"
            and s["stations"][dest]["zone"] == s["stations"][a["from"]]["zone"],
            "ACCESS",
        )
        m = transport.new_move(s, obj, dest, manual=True)
        if obj["ready_ms"] <= s["ms"]:
            transport.book(engine.master, s, obj, dest, request=m)
    elif op == "CANCEL_MOVE":
        require(a["move_id"] == name, "FIELD")
        require(obj["state"] in ("WAITING", "RESERVED"), "IN_TRANSIT", 409)
        transport.cancel(s, obj, actor, cmd["reason"])
    elif op == "RESUME_LOT":
        require(not obj["holds"], "LOCKED", 409)
        obj.update(
            state="READY", lifecycle="ACTIVE", wait=None, ready_ms=s["ms"], rev=obj["rev"] + 1
        )
        schedule(s, s["ms"] + 1, 50, "DISPATCH", name)
    else:
        if op == "FAIL":
            require(obj["status"] == "IDLE", "ALREADY_DOWN", 409)
            require(
                a["scope"] == "OHT"
                and nonempty(a["cause"])
                and a["affected"] == ([obj["active"]] if obj["active"] else []),
                "CHANGED",
                409,
            )
            transport.halt(s, obj, a["cause"], actor)
        elif op == "REPAIR":
            require(
                obj["status"] == "DOWN" and "unit" not in a and nonempty(a["repair_record"]),
                "PHASE",
            )
            obj.update(status="QUALIFY", repair=a["repair_record"])
        else:
            require(
                obj["status"] == "QUALIFY" and a["scope"] == "OHT" and a["test_result"] == "PASS",
                "QUAL_FAIL",
            )
            obj.update(status="IDLE")
            transport.recover(s)
            schedule(s, s["ms"] + 1, 50, "DISPATCH", name)
        obj.setdefault("history", []).append(dict(a, op=op, actor=actor, ms=s["ms"]))
        obj["rev"] += 1
    s["rev"] += 1
    return obj


def experiment_step(engine, exp, op, args, actor, reason):
    if exp.get("lot_scope"):
        from .lot_trials import transition

        transition(engine, exp, op, args, actor, reason)
    else:
        experiment(engine, exp, op, args, actor, reason)


def auto_allocate(engine, exp, reason, joint):
    """Advance only to final review, inside the submitting command's transaction."""
    from .lot_trials import reservation_targets

    s = engine.s
    change = exp.get("change")
    scoped = exp.get("lot_scope")
    require(not joint or (not change and not scoped and exp["status"] == "SUBMITTED"), "PHASE")
    if change:
        # A revision already holds its unstarted jobs at submission.
        require(change["status"] == "SUBMITTED", "PHASE")
        assignments = change["rows" if scoped else "after"]
    else:
        if exp["status"] != "RESERVED":
            require(
                exp["status"] == "SUBMITTED" or (scoped and exp["status"] == "EXPIRED"), "PHASE"
            )
            lots = [s["lots"][key] for key in exp["lots"]]
            if scoped:
                targets = reservation_targets(lots[0], exp)
            else:
                targets = dict(plan_targets(lots, exp), joint=joint)
            experiment_step(engine, exp, "RESERVE", dict(targets, ttl=1800000), "SYSTEM", reason)
        assignments = exp["rows"]
    args = {"reservation_rev": exp["rev"], "assignments": assignments}
    experiment_step(engine, exp, "ALLOCATE", args, "SYSTEM", reason)


def apply_lots(engine, cmd, actor):
    """Apply the same physical slots to each selected Lot within one savepoint."""
    from . import lot_trials

    s, args = engine.s, cmd["args"]
    copies = args.get("copies", [])
    require(isinstance(copies, list), "FIELD")
    if copies:
        require("create" not in args and args.get("allocation") != "manual", "FIELD")
    require(cmd["target"] not in s["experiments"], "EXISTS", 409)
    first = lot_trials.submit(engine, cmd, actor)
    if args.get("allocation") != "manual":
        auto_allocate(engine, first, cmd["reason"], [])
    source = s["lots"][args["lot"]]
    used = {source["id"]}
    for item in copies:
        require(
            isinstance(item, dict)
            and set(item) == {"id", "lot", "slot_rev"}
            and identifier(item["id"])
            and identifier(item["lot"])
            and integer(item["slot_rev"], 1),
            "FIELD",
        )
        key = item["lot"]
        require(key not in used and item["id"] not in s["experiments"], "EXISTS", 409)
        used.add(key)
        dest = s["lots"].get(key)
        require(
            dest
            and dest["plan_rev"] == source["plan_rev"]
            and (dest["snapshot"] or {}).get("prior") == (source["snapshot"] or {}).get("prior"),
            "INVALID_PLAN",
            409,
            lot=key,
        )
        rows = []
        for row in args["rows"]:
            slots = {source["slot_map"][u] for u in row["target"]}
            uids = [u for u in dest["uids"] if dest["slot_map"][u] in slots]
            require(len(uids) == len(slots), "INVALID_TARGET", 409, lot=key)
            rows.append(dict(row, target=uids))
        other = lot_trials.submit(
            engine,
            {
                "target": item["id"],
                "args": {
                    "lot": key,
                    "slot_rev": item["slot_rev"],
                    "title": args["title"],
                    "objective": args["objective"],
                    "rows": rows,
                },
            },
            actor,
        )
        auto_allocate(engine, other, cmd["reason"], [])
    return first


def apply(engine, cmd, actor):
    s = engine.s
    op, name, a = cmd["op"], cmd["target"], cmd["args"]
    require(s["status"] != "CLOSED", "CLOSED", 409)
    if op in CLOCK:
        return clock(engine, cmd)
    if op in INTAKE:
        from . import intake

        return intake.command(engine, cmd, actor)
    if (
        op in ("MOVE", "CANCEL_MOVE")
        or (op in ("FAIL", "REPAIR", "QUALIFY") and name in s["vehicles"])
        or (op == "RESUME_LOT" and s["lots"].get(name, {}).get("state") == "STORED")
    ):
        return logistics(engine, cmd, actor)
    if op in SORT:
        from .sorting import execute

        result = execute(engine, cmd, actor)
        require(lineage.inventory(s)["balanced"], "CONSERVATION", 409)
        s["rev"] += 1
        return result
    if op in OBSERVATION:
        result = observation(engine, cmd, actor)
        s["rev"] += 1
        return result
    collection = (
        "lots"
        if op in LOT
        else "experiments"
        if op in ECO
        else "equipment"
        if op in EQ
        else "holds"
    )
    obj = s[collection].get(name)
    if op == "RECEIVE":
        require(obj and obj.get("transfer"), "NOT_FOUND", 404)
        obj = obj["transfer"]
    rev = obj["rev"] if obj else 0
    require(rev == cmd["expected_rev"], "STALE", 409, current_rev=rev, affected_ids=[name])
    if op == "APPLY_LOT":
        obj = apply_lots(engine, cmd, actor)
    elif op in ("CREATE_LOT", "CREATE_EXP"):
        require(not obj, "EXISTS", 409)
        if op == "CREATE_LOT":
            obj = create_lot(engine, name, a)
        else:
            require(
                nonempty(a["title"])
                and nonempty(a["objective"])
                and identifier(a["scope"])
                and a["scope"] in engine.master.flows
            )
            obj = dict(
                id=name,
                pi=actor,
                rev=1,
                status="DRAFT",
                plan_rev=1,
                split_rev=0,
                lots=[],
                rows=[],
                patch={},
                **a,
            )
            s["experiments"][name] = obj
            if "read_samples" in a:
                from .issuance import read_reference

                read_reference(s, obj, a["read_samples"])
    else:
        require(obj, "NOT_FOUND", 404)
        if op in ("FAB_OUT", "RECEIVE"):
            obj = transfer_action(engine, s["lots"][name], op, a, actor)
        elif op in LOT:
            lot_action(engine, obj, op, a, actor, cmd["reason"])
        elif op in ECO:
            if op != "AUTO_ALLOCATE":
                experiment_step(engine, obj, op, a, actor, cmd["reason"])
            if (
                op == "AUTO_ALLOCATE"
                or (op == "SUBMIT" and a.get("allocation") != "manual")
                or (op == "REVISE" and obj.get("lot_scope"))
            ):
                auto_allocate(engine, obj, cmd["reason"], a.get("joint", []))
        elif op in EQ:
            equipment(engine, obj, op, a, actor, cmd["reason"])
        else:
            require(
                op == "RELEASE"
                and obj["released_ms"] is None
                and a["hold_id"] == name
                and nonempty(a["evidence"]),
                "NOT_HELD",
            )
            lot = s["lots"][obj["target"]]
            require(
                not lot.get("blocked")
                and name != lot.get("read_hold")
                and name != lot.get("inline_review", {}).get("hold")
                and name != lot.get("transfer", {}).get("hold")
                and not (obj["code"] == "Q_TIME" and obj["actor"] == "SYSTEM"),
                "DISPOSITION_REQUIRED",
            )
            if obj.get("job"):
                resume_job(s, obj, lot)
            lot["holds"].remove(name)
            if not lot["holds"] and lot["state"] == "WAIT_RESULT":
                lot.update(
                    state="DONE",
                    port=None,
                    lifecycle="MODULE_DONE" if lot["steps"][-1] != "M23.01" else "CLOSED",
                )
            if obj["code"] == "PLAN_STOP" and lot["wait"] == "PLAN_STOP":
                lot["wait"] = None
            lot["rev"] += 1
            obj.update(
                released_ms=s["ms"], released_by=actor, evidence=a["evidence"], rev=obj["rev"] + 1
            )
            schedule(s, s["ms"] + 1, 50, "DISPATCH", lot["id"])
    s["rev"] += 1
    return obj


def validate_p2(state, exp, rows):
    flags = [(state["lots"][r["lot"]]["snapshot"] or {}).get("model_rev") == p2.MODEL for r in rows]
    if not any(flags):
        return
    arms = {r["group_id"] for r in rows if not r.get("spare")}
    require(
        all(flags)
        and arms <= {"REF", "EXP"}
        and exp["scope"] == "M15"
        and not any(r.get("recipe") or r.get("conditions") for r in rows)
        and ("flow" not in exp or exp["flow"] == state["lots"][rows[0]["lot"]]["steps"]),
        "INVALID_SPLIT",
    )
    require(
        (exp["patch"] == {"M15.05": "M15.SELECT@1"} if "EXP" in arms else not exp["patch"]),
        "INVALID_SPLIT",
    )


def observation(engine, cmd, actor):
    s = engine.s
    key = cmd["target"]
    args = cmd["args"]
    source = next((r for r in p2.published(engine.db, s, s["ms"]) if r["obs_id"] == key), None)
    require(source and nonempty(args["reason"]), "INVALID_TARGET")
    lot = s["lots"][source["lot"]]
    require(source["rev"] == cmd["expected_rev"], "STALE", 409, current_rev=source["rev"])
    rev = source["rev"] + 1
    if cmd["op"] == "REQUEST_REMEASURE":
        require(
            source["metric"] == args["metric"] == "loss_obs"
            and source["quality"] == "FAILED"
            and integer(args["repeat_id"])
            and source["repeat_id"] == args["repeat_id"]
            and lot.get("read_hold")
            and "remeasure" not in lot,
            "INVALID_TARGET",
        )
        require(s["ms"] <= LIMIT - p2.RETRY_DELAY, "INVALID_WINDOW")
        lot["remeasure"] = {
            "id": key,
            "uid": source["uid"],
            "job": source["job"],
            "actor": actor,
            "reason": args["reason"],
            "requested_ms": s["ms"],
            "status": "WAITING",
            "rev": rev,
            "ready_ms": s["ms"] + p2.RETRY_DELAY - p2.READ_MS,
        }
        schedule(s, lot["remeasure"]["ready_ms"], 50, "DISPATCH", lot["id"])
    else:
        evidence = args["evidence"]
        require(
            source["quality"] != "FAILED"
            and args["supersedes"] == source["version"]
            and isinstance(evidence, dict)
            and set(evidence) == {"source", "unit", "value"}
            and nonempty(evidence["source"])
            and evidence["unit"] == source["unit"],
            "SOURCE_MISMATCH",
        )
        value = evidence["value"]
        if source["metric"] == "RESIDUE":
            require(value in ("CLEAR", "REVIEW"), "SOURCE_MISMATCH")
        else:
            require(type(value) in (int, float) and abs(value) <= LIMIT, "SOURCE_MISMATCH")
        lot.setdefault("corrections", {}).setdefault(key, []).append(
            {
                "value": value,
                "actor": actor,
                "ms": s["ms"],
                "source": evidence["source"],
                "rev": rev,
                "version": f"{key}@{rev}",
                "supersedes": source["version"],
                "reason": args["reason"],
            }
        )
    lot["rev"] += 1
    return {"rev": rev}
