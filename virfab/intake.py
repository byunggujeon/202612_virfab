"""Run-scoped, virtual-time admission. Reservations never lock the Lot or issue EPS."""

from heapq import heapify

from . import data, lineage
from .commands import Error, create_lot, identifier, integer, lot_action, require
from .physics import MODEL, DomainError
from .scheduling import LIMIT, schedule


def empty():
    return {
        "rev": 0,
        "max_wip": 30,
        "paused": False,
        "plan": None,
        "bookings": [],
        "history": [],
        "serials": {},
    }


def pending(cfg):
    return bool(cfg["bookings"] or (cfg["plan"] and cfg["plan"]["status"] == "ACTIVE"))


def roots(s, lot):
    if not lot.get("parents"):
        return {lot["id"]}
    return {lineage.genealogy(s, lot, uid)[0] for uid in lot["slot_map"]}


def active_roots(s):
    result = set()
    for lot in s["lots"].values():
        if lot["state"] not in ("CREATED", "DONE"):
            result.update(roots(s, lot))
    return result


def fits(s, booking, active):
    return len(active | roots(s, s["lots"][booking["lot"]])) <= s["intake"]["max_wip"]


def linked(s, name):
    return {
        e["id"]
        for e in s["experiments"].values()
        if (name in e["lots"] or name in e.get("issued_lots", []))
        and e["status"] not in ("REFERENCED", "CANCELLED")
    }


def blocker(s, booking):
    lot = s["lots"][booking["lot"]]
    if lot["holds"]:
        return "HOLD"
    if lot.get("sorting") or lot.get("disposition") or lot.get("blocked"):
        return "LOCKED"
    if lot["plan_rev"] != "FULL" and not lot["snapshot"]:
        return "PREREQUISITE"
    ids = linked(s, lot["id"])
    if not ids.issuperset(booking["experiments"]):
        return "SCOPE_CHANGED"
    if any(
        s["experiments"][k]["status"] != "ISSUED" or s["experiments"][k].get("change") for k in ids
    ):
        return "EPS_REQUIRED"
    if ids and not lot["jobs"]:
        return "EPS_REQUIRED"
    if any(s["jobs"][k].get("lock") or s["jobs"][k]["state"] == "CANCELLED" for k in lot["jobs"]):
        return "EPS_REVIEW"
    if ids and booking["auto_split"]:
        return "SORT_CONFLICT"
    return None


def view(s):
    cfg = s.get("intake") or empty()
    active = active_roots(s)
    count = len(active)

    def reason(item):
        if cfg["paused"]:
            return "PAUSED"
        if item["due_ms"] > s["ms"]:
            return "SCHEDULED"
        if "lot" in item:
            wait = blocker(s, item)
            if wait:
                return wait
            return "READY" if fits(s, item, active) else "WIP"
        return "WIP" if count >= cfg["max_wip"] else "READY"

    plan = cfg["plan"]
    return dict(
        cfg,
        wip=count,
        active=pending(cfg),
        plan=dict(plan, wait=reason(plan)) if plan and plan["status"] == "ACTIVE" else plan,
        bookings=[dict(b, wait=reason(b)) for b in cfg["bookings"]],
    )


def arm(s, immediate=False):
    """At most one timer. Blocked work wakes on real events or external commands."""
    cfg = s["intake"]
    dates = []
    if not cfg["paused"]:
        plan = cfg["plan"]
        if plan and plan["status"] == "ACTIVE":
            dates.append(plan["due_ms"])
        dates.extend(b["due_ms"] for b in cfg["bookings"])
    future = [t for t in dates if t > s["ms"]]
    when = s["ms"] + 1 if immediate else min(future, default=None)
    if cfg.get("wake_ms") == when:
        return
    if cfg.pop("wake_ms", None) is not None:
        s["queue"] = [ev for ev in s["queue"] if ev[3] != "INTAKE"]
        heapify(s["queue"])
    if when is not None:
        cfg["wake_ms"] = when
        schedule(s, when, 50, "INTAKE", "INTAKE")


def changed(s):
    """Recheck due requests after e.g. EPS issue when no equipment event is queued."""
    cfg = s["intake"]
    for b in list(cfg["bookings"]):
        lot = s["lots"][b["lot"]]
        if lot["state"] != "CREATED":
            cfg["bookings"].remove(b)
            cfg["history"].append(
                {"ms": s["ms"], "kind": "REMOVED", "lot": b["lot"], "actor": b["actor"]}
            )
            cfg["rev"] += 1
        else:
            b["experiments"] = sorted(set(b["experiments"]) | linked(s, b["lot"]))
    plan = cfg["plan"]
    due = plan and plan["status"] == "ACTIVE" and plan["due_ms"] <= s["ms"]
    if cfg["paused"] or not pending(cfg):
        arm(s)
        return
    active = active_roots(s)
    waiting = (due and len(active) < cfg["max_wip"]) or any(
        b["due_ms"] <= s["ms"] and not blocker(s, b) and fits(s, b, active) for b in cfg["bookings"]
    )
    arm(s, waiting)


def start_time(s, args):
    require(not ("at_ms" in args and "delay_ms" in args))
    delay = args.get("delay_ms", 0)
    require(integer(delay), "INVALID_WINDOW")
    t = args.get("at_ms", s["ms"] + delay)
    require(integer(t, s["ms"]) and t < LIMIT, "INVALID_WINDOW")
    return t


def start_plan(engine, cfg, args, actor):
    p = args["plan"]
    require(not cfg["plan"] or cfg["plan"]["status"] != "ACTIVE", "PLAN_ACTIVE", 409)
    require(
        isinstance(p, dict)
        and set(p)
        == {"prefix", "plan_rev", "qty", "initial", "batch", "period_ms", "limit", "auto_split"}
    )
    require(identifier(p["prefix"]) and len(p["prefix"]) <= 64)
    require(
        p["plan_rev"] in ("FULL", "M15", "M20", "M23") and p["plan_rev"] in engine.master.flows,
        "INVALID_PLAN",
    )
    require(
        all(engine.master.steps[k]["choices"] for k in engine.master.flows[p["plan_rev"]]),
        "MISSING_TOOL",
    )
    require(integer(p["qty"], 1) and p["qty"] <= 25, "SLOT")
    require(
        type(p["auto_split"]) is bool
        and (not p["auto_split"] or (p["plan_rev"] == "FULL" and p["qty"] > 21)),
        "INVALID_PLAN",
    )
    require(
        integer(p["initial"])
        and integer(p["batch"], 1)
        and integer(p["period_ms"], 1)
        and (p["limit"] is None or integer(p["limit"], max(1, p["initial"]))),
        "INVALID_PLAN",
    )
    start = start_time(engine.s, args)
    first = max(start, engine.s["ms"] + 1) if p["initial"] else start + p["period_ms"]
    require(first < LIMIT, "INVALID_WINDOW")
    cfg["plan"] = dict(
        p,
        actor=actor,
        status="ACTIVE",
        released=0,
        due_ms=first,
        remaining=min(p["initial"] or p["batch"], p["limit"] or LIMIT),
    )


def reserve(s, cfg, args, actor):
    rows = args["lots"]
    require(isinstance(rows, list) and rows)
    due = max(start_time(s, args), s["ms"] + 1)
    names = {b["lot"] for b in cfg["bookings"]}
    for item in rows:
        require(
            isinstance(item, dict)
            and {"id", "rev"} <= item.keys() <= {"id", "rev", "auto_split", "handoff"}
            and identifier(item["id"])
        )
        name = item["id"]
        require(name not in names, "ALREADY_BOOKED", 409)
        names.add(name)
        lot = s["lots"].get(name)
        require(lot and lot["state"] == "CREATED" and not lot.get("sorting"), "PHASE", 409)
        require(
            integer(item["rev"]) and item["rev"] == lot["rev"], "STALE", 409, current_rev=lot["rev"]
        )
        mode = item.get("handoff", "AUTO")
        split = item.get("auto_split", False)
        ids = linked(s, name)
        require(mode == "AUTO" or (mode == "MANUAL" and "M22.01" in lot["steps"]), "INVALID_PLAN")
        require(
            type(split) is bool
            and (not split or (not ids and lot["plan_rev"] == "FULL" and lot["qty"] > 21)),
            "INVALID_PLAN",
        )
        cfg["bookings"].append(
            {
                "lot": name,
                "actor": actor,
                "due_ms": due,
                "handoff": mode,
                "auto_split": split,
                "experiments": sorted(ids),
            }
        )
    cfg["bookings"].sort(key=lambda b: b["due_ms"])


def command(engine, cmd, actor):
    s = engine.s
    cfg = s.setdefault("intake", empty())
    require(cmd["target"] == s["id"], "NOT_FOUND", 404)
    require(cfg["rev"] == cmd["expected_rev"], "STALE", 409, current_rev=cfg["rev"])
    a = cmd["args"]
    op = cmd["op"]
    if op == "SET_INTAKE":
        require(integer(a["max_wip"], 1), "INVALID_PLAN")
        cfg["max_wip"] = a["max_wip"]
        if "plan" in a:
            start_plan(engine, cfg, a, actor)
        else:
            require(set(a) == {"max_wip"})
    elif op == "BOOK_INTAKE":
        reserve(s, cfg, a, actor)
    else:
        action = a["action"]
        require(("lot" in a) == (action == "CANCEL"))
        if action == "CANCEL":
            b = next((b for b in cfg["bookings"] if b["lot"] == a["lot"]), None)
            require(b, "NOT_FOUND", 404)
            cfg["bookings"].remove(b)
        elif action == "STOP":
            require(cfg["plan"] and cfg["plan"]["status"] == "ACTIVE", "PHASE", 409)
            cfg["plan"].update(status="STOPPED", due_ms=None)
        else:
            require(
                action in ("PAUSE", "RESUME") and cfg["paused"] == (action == "RESUME"),
                "PHASE",
                409,
            )
            cfg["paused"] = action == "PAUSE"
        cfg["history"].append({"kind": action, "lot": a.get("lot"), "actor": actor, "ms": s["ms"]})
    cfg["rev"] += 1
    s["rev"] += 1
    changed(s)
    return cfg


def generate(engine, cfg, plan):
    s = engine.s
    prefix = plan["prefix"]
    number = cfg["serials"].get(prefix, 0)
    while True:
        number += 1
        name = f"{prefix}-{number:04d}"
        if name in s["lots"]:
            continue
        slots = {f"{name}-W{i:02d}": i for i in range(1, plan["qty"] + 1)}
        try:
            lot = create_lot(
                engine,
                name,
                {
                    "product": "NMOS_01",
                    "qty": plan["qty"],
                    "plan_rev": plan["plan_rev"],
                    "carrier": "F-" + name,
                    "slot_map": slots,
                },
            )
            break
        except Error as exc:
            if exc.body["code"] not in ("UID", "SLOT", "RESERVED"):
                raise
    if plan["plan_rev"] != "FULL":
        engine.db.execute("SAVEPOINT intake_input")
        try:
            lot_action(
                engine,
                lot,
                "IMPORT_STATE",
                {"source": "SIM_INPUT", "units": "F08", "model_rev": MODEL, "uid_map": slots},
                plan["actor"],
            )
        except (DomainError, FloatingPointError):
            engine.db.execute("ROLLBACK TO intake_input")
            del s["lots"][name]
            plan.update(status="MODEL_DOMAIN", due_ms=None)
            cfg["rev"] += 1
            return None
        finally:
            engine.db.execute("RELEASE intake_input")
    cfg["serials"][prefix] = number
    return lot


def release(engine, lot, request, kind):
    s = engine.s
    lot_action(
        engine,
        lot,
        "RELEASE_LOT",
        {
            "plan_rev": lot["plan_rev"],
            "ready_ms": s["ms"],
            "handoff": request.get("handoff", "AUTO"),
            "auto_split": request["auto_split"],
        },
        request["actor"],
    )
    row = {
        "ms": s["ms"],
        "lot": lot["id"],
        "kind": kind,
        "due_ms": request["due_ms"],
        "actor": request["actor"],
    }
    s["intake"]["history"].append(row)
    engine.log(50, "AUTO_RELEASE", lot["id"], data.encode(row))


def process(engine):
    s = engine.s
    cfg = s["intake"]
    now = s["ms"]
    plan = cfg["plan"]
    if cfg["paused"] or not pending(cfg):
        return
    due = plan and plan["status"] == "ACTIVE" and plan["due_ms"] <= now
    if not due and (not cfg["bookings"] or cfg["bookings"][0]["due_ms"] > now):
        return
    active = active_roots(s)
    for b in list(cfg["bookings"]):
        if b["due_ms"] > now:
            break
        if not fits(s, b, active) or blocker(s, b):
            continue
        release(engine, s["lots"][b["lot"]], b, "BOOKED")
        cfg["bookings"].remove(b)
        cfg["rev"] += 1
        active.update(roots(s, s["lots"][b["lot"]]))
    free = cfg["max_wip"] - len(active)
    if due and free > 0:
        for _ in range(min(free, plan["remaining"])):
            lot = generate(engine, cfg, plan)
            if lot is None:
                break
            release(engine, lot, plan, "NEW")
            plan["released"] += 1
            plan["remaining"] -= 1
        if plan["released"] == plan["limit"]:
            plan.update(status="DONE", due_ms=None)
            cfg["rev"] += 1
        elif plan["remaining"] == 0:
            plan["remaining"] = min(plan["batch"], (plan["limit"] or LIMIT) - plan["released"])
            plan["due_ms"] = now + plan["period_ms"]
            if plan["due_ms"] >= LIMIT:
                plan.update(status="TIME_LIMIT", due_ms=None)
                cfg["rev"] += 1
    arm(s)
