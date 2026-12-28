"""Batch eligibility, resource look-ahead and per-wafer Q limits."""

from decimal import Decimal

from .scheduling import duration, plan_move, q_allowed


def rewash_review(lower_nm, loss_nm):
    remaining = Decimal(str(lower_nm)) - Decimal(str(loss_nm))
    return {
        "remaining_nm": float(remaining),
        "decision": "BLOCK" if remaining < 938 else "APPROVAL_REQUIRED",
    }


def dummy(asset, slot):
    return asset.get("dummies", {}).get(
        str(slot),
        {
            "id": f"D-{asset['id']}-{slot:02}",
            "status": "APPROVED",
            "uses": 0,
            "limit": None,
            "rev": 1,
        },
    )


def layout(master, asset, lot, step, uids=None):
    uids = lot["uids"] if uids is None else uids
    size = int(master.tools[asset["id"]]["batch_slots"])
    slots = [3, 10, 16, 23] if step == "M21.01" and len(uids) <= 4 else range(1, size + 1)
    products = dict(zip(slots, uids))
    if len(products) != len(uids):
        return None
    boat = []
    for i in range(1, size + 1):
        if i in products:
            uid = products[i]
            boat.append({"slot": i, "uid": uid, "home": lot["slot_map"][uid]})
        else:
            d = dummy(asset, i)
            if d["status"] != "APPROVED" or (d["limit"] is not None and d["uses"] >= d["limit"]):
                return None
            boat.append({"slot": i, "dummy": d["id"], "rev": d["rev"], "use": d["uses"] + 1})
    return boat


def load_boat(master, asset, lot, job):
    boat = layout(master, asset, lot, job["step"], job.get("batch_uids"))
    job.update(boat=boat, slot_rev=lot["slot_rev"])
    if job["step"] == "M21.01":
        job["profile"] = (
            "INITIAL_400C"
            if float(job["params"].get("temp_C", 400)) == 400
            else f"UNIFORM_{job['params']['temp_C']}C"
        )
    for entry in boat:
        if "dummy" in entry:
            d = dummy(asset, entry["slot"])
            d.update(uses=entry["use"], rev=d["rev"] + 1)
            asset.setdefault("dummies", {})[str(entry["slot"])] = d


def window(master, state, lot, tool):
    """Forecast the pinned M20 → M21 route without reserving real OHT segments."""
    now = state["ms"]
    targets = state["jobs"][lot["jobs"][lot["cursor"]]].get("batch_uids", lot["uids"])
    qty = len(targets)
    # Keep a single group in the pre-load path for the shared FGA furnace.
    for other in state["lots"].values():
        if other is lot or other.get("loaded_ms") or other.get("overdue") or not other["jobs"]:
            continue
        if other["dry"] or (
            other["state"] in ("RUNNING", "INTERRUPTED", "RESERVED", "MOVING")
            and other["steps"][other["cursor"]] == "M20.01"
        ):
            return "Q_WINDOW"
    # Even zero rail time cannot rescue a batch whose remaining work alone exceeds Q.
    clean, inspect, _ = (state["jobs"][k] for k in lot["jobs"][lot["cursor"] : lot["cursor"] + 3])
    if clean.get("lock") or inspect.get("lock"):
        return "EPS_REVIEW"
    length, ends, _ = duration(
        master, clean["step"], clean["params"], tool, state["equipment"][tool], qty
    )
    lower = (
        length
        - ends[0]
        + 15000
        + min(
            duration(master, inspect["step"], inspect["params"], t, state["equipment"][t], qty)[0]
            for t in inspect["tools"]
        )
    )
    if not q_allowed(0, lower):
        lot["q_lower_ms"] = lower
        return "Q_SPLIT_REQUIRED"
    if lot.get("origin_sort") and state["sorts"][lot["origin_sort"]].get("automatic"):
        # Avoid running the expensive transport forecast for each waiting child
        # while the shared inspection and furnace lane is still occupied.
        for key in lot["jobs"][lot["cursor"] : lot["cursor"] + 3]:
            resource = state["equipment"][state["jobs"][key]["tools"][0]]
            if resource["status"] != "IDLE":
                return "Q_WINDOW"
    simulated = dict(
        state,
        free=state["free"].copy(),
        vehicles={key: {"status": car["status"]} for key, car in state["vehicles"].items()},
    )
    previous = lot["location"]
    for key in lot["jobs"][lot["cursor"] : lot["cursor"] + 3]:
        job = state["jobs"][key]
        if job.get("lock"):
            return "EPS_REVIEW"
        step = job["step"]
        dest = tool if step == "M20.01" else job["tools"][0]
        asset = state["equipment"][dest]
        if asset["status"] != "IDLE":
            return "Q_WINDOW"
        if previous != dest:
            move = plan_move(master, simulated, previous, dest, None)
            if not move:
                return "OHT_WAIT"
            simulated["ms"] = move["drop_ms"]
        start = simulated["ms"]
        length, ends, _ = duration(master, step, job["params"], dest, asset, qty)
        if any(start < b and start + length > a for a, b in asset["pm"]):
            return "Q_PM"
        if step == "M20.01":
            first_dry = start + ends[0] - 15000
        elif step == "M21.01":
            if not layout(master, asset, lot, step, targets):
                return "DUMMY_REQUIRED"
            lot["forecast"] = {
                "at_ms": now,
                "first_dry_ms": first_dry,
                "load_ms": start,
                "max_q_ms": start - first_dry,
            }
            if not q_allowed(first_dry, start):
                # Distinguish intrinsic infeasibility from transient traffic.
                if state["free"] and any(t > now for t in state["free"].values()):
                    return "Q_TRAFFIC"
                return "Q_SPLIT_REQUIRED"
        previous = dest
        simulated["ms"] += length
    return None
