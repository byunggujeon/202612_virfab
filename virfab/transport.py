"""Physical FOUP locations, destination reservations and interruptible OHT bookings."""

from .scheduling import HOMES, plan_move, priority, schedule


def stations(master):
    result = {
        key: {"kind": "PORT", "capacity": int(row["lp"]), "zone": row["access"]}
        for key, row in master.tools.items()
    }
    for row in master.tables["stockers"]:
        result[row["id"]] = {"kind": "STOCKER", "capacity": int(row["slots"]), "zone": row["zone"]}
    return result


def setup(state, master):
    if "stations" in state:
        return
    state["stations"] = stations(master)
    state["vehicles"] = {
        key: {"id": key, "home": home, "rev": 1, "status": "IDLE", "active": None}
        for key, home in HOMES.items()
    }
    state["blocked_nodes"] = []
    # Preserve in-flight legacy events. Older bookings serialized entire tools.
    for lot in state["lots"].values():
        if lot["state"] in ("CREATED", "DONE", "MOVING"):
            continue
        if lot["state"] == "READY" and not lot["cursor"]:
            continue
        claim(state, lot)
    for move in state["moves"].values():
        if move["return_ms"] <= state["ms"]:
            continue
        move.update(rev=1, generation=0, legacy=True)
        car = state["vehicles"][move["vehicle"]]
        if not car["active"] or state["moves"][car["active"]]["return_ms"] > move["return_ms"]:
            car["active"] = move["id"]
        schedule(state, move["return_ms"], 10, "RETURN_HOME", move["id"], "0")
        if move["state"] == "DONE":
            continue
        lot = state["lots"][move["lot"]]
        move.update(
            port=vacant(state, move["dest"]),
            slot_rev=lot["slot_rev"],
            carrier=lot["carrier"],
            manual=False,
            prior_state="READY",
        )
        lot["move"] = move["id"]
        asset = state["equipment"][move["dest"]]
        if asset["status"] == "RESERVED":
            asset.update(status="IDLE", job=None)
        elif asset["job"] == move["job"]:
            asset["job"] = None
    for order in state.get("sorts", {}).values():
        if order["status"] not in ("DONE", "CANCELLED"):
            for dest in order["destinations"]:
                dest["port"] = vacant(state, order["tool"])


def occupancy(s, location):
    slots = {}
    for lot in s["lots"].values():
        if lot["location"] == location and lot.get("port") and lot["state"] != "DONE":
            slots[lot["port"]] = {"lot": lot["id"], "carrier": lot["carrier"], "state": "OCCUPIED"}
        if lot.get("move"):
            m = s["moves"][lot["move"]]
            if m["dest"] == location and m.get("port"):
                slots[m["port"]] = {
                    "lot": lot["id"],
                    "carrier": lot["carrier"],
                    "state": "RESERVED",
                    "move": m["id"],
                }
    order = s["equipment"].get(location, {}).get("sorting")
    if order:
        for d in s["sorts"][order]["destinations"]:
            if d.get("port"):
                slots[d["port"]] = {"lot": d["id"], "carrier": d["carrier"], "state": "SORT"}
    return slots


def vacant(s, location, cache=None):
    if cache is not None and location in cache:
        return cache[location]
    used = occupancy(s, location)
    port = next(
        (i for i in range(1, s["stations"][location]["capacity"] + 1) if i not in used), None
    )
    if cache is not None:
        cache[location] = port
    return port


def claim(s, lot, cache=None):
    if not lot.get("port"):
        lot["port"] = vacant(s, lot["location"], cache)
        if lot["port"] and cache is not None:
            cache.pop(lot["location"])
    return lot["port"]


def view(s):
    locations = {}
    for key, meta in s["stations"].items():
        slots = occupancy(s, key)
        locations[key] = {**meta, "slots": slots, "free": meta["capacity"] - len(slots)}
    return locations


def q_ports(s, lot):
    return [s["jobs"][k]["tools"][0] for k in lot["jobs"][lot["cursor"] + 1 : lot["cursor"] + 3]]


def congestion(s):
    """Explain capacity waits from actual carriers and outstanding inbound bookings."""
    waits = []
    for lot in s["lots"].values():
        reason = lot.get("wait")
        if lot["holds"] or lot["state"] not in ("READY", "WAIT_MOVE", "AT_SORTER"):
            continue
        if reason in ("SOURCE_PORT", "SORT_PORT"):
            resources = [lot["location"]]
        elif reason == "DEST_FULL":
            resources = [s["moves"][lot["move"]]["dest"]]
        elif reason == "PORT_FULL":
            resources = s["jobs"][lot["jobs"][lot["cursor"]]]["tools"]
        elif reason == "BE_CAPACITY":
            resources = [key for key, v in s["stations"].items() if v["zone"] == "BE"]
        elif reason == "Q_PORT":
            resources = [key for key in q_ports(s, lot) if not vacant(s, key)]
        else:
            continue
        owners = sorted(
            {
                slot["lot"]
                for key in resources
                for slot in occupancy(s, key).values()
                if slot["lot"] != lot["id"]
            }
        )
        waits.append(
            {
                "lot": lot["id"],
                "resources": ["BE"] if reason == "BE_CAPACITY" else resources,
                "owners": owners,
                "reason": reason,
            }
        )
    status = "CLEAR"
    if waits:
        status = "WAITING" if s["queue"] else "DEADLOCK"
    return {"status": status, "waits": waits}


def yield_port(s, lot, dest):
    """Only a future automatic reservation may yield to an urgent dry wafer."""
    now = s["ms"]
    if priority(lot, now)[0] != 0:
        return None
    options = []
    for slot in occupancy(s, dest).values():
        if slot["state"] != "RESERVED":
            continue
        move = s["moves"][slot["move"]]
        other = s["lots"][move["lot"]]
        if (
            move["state"] == "RESERVED"
            and move["start_ms"] > now
            and not move["manual"]
            and not move.get("legacy")
            and "paused_ms" not in move
            and not other["holds"]
            and not (other["dry"] and not other.get("loaded_ms"))
            and not other.get("transfer")
            and priority(other, now)[0] > 0
        ):
            options.append((priority(other, now), move))
    if not options:
        return None
    _, move = max(options, key=lambda item: item[0])
    cancel(s, move, "SYSTEM", "Q_PRIORITY")
    return move["id"]


def relieve(master, s, waits):
    """Try one reversible stocker detour before reporting a standstill."""
    owners = {name for row in waits for name in row["owners"]}
    for lot in sorted(
        (s["lots"][k] for k in owners if k in s["lots"]),
        key=lambda l: priority(l, s["ms"]),
        reverse=True,
    ):
        if (
            lot["state"] == "READY"
            and lot["wait"] in ("Q_WINDOW", "Q_PORT", "UNIT_BUSY", "PM_REQUIRED", "Q_PRIORITY")
            and not lot["holds"]
            and not lot.get("blocked")
            and not lot["dry"]
            and lot["ready_ms"] <= s["ms"]
            and buffer(master, s, lot)
        ):
            return lot["move"]
    return None


def next_id(s):
    return "T" + str(len(s["moves"]) + s.get("removed_moves", 0) + 1)


def new_move(s, lot, dest, manual=False):
    key = next_id(s)
    m = {
        "id": key,
        "rev": 1,
        "lot": lot["id"],
        "carrier": lot["carrier"],
        "slot_rev": lot["slot_rev"],
        "job": lot["jobs"][lot["cursor"]],
        "source": lot["location"],
        "dest": dest,
        "manual": manual,
        "prior_state": lot["state"],
        "requested_ms": s["ms"],
        "state": "WAITING",
        "generation": 1,
    }
    s["moves"][key] = m
    lot.update(move=key, state="WAIT_MOVE", rev=lot["rev"] + 1)
    return m


EVENTS = {"PICKUP": ("pickup_ms", 25), "DROP": ("drop_ms", 10), "RETURN_HOME": ("return_ms", 10)}


def enqueue(s, m):
    for op, (field, phase) in EVENTS.items():
        if op == "PICKUP" and m["state"] != "RESERVED":
            continue
        if op == "DROP" and m["state"] in ("DONE", "CANCELLED"):
            continue
        schedule(s, m[field], phase, op, m["id"], str(m["generation"]))


def book(master, s, lot, dest, permit=None, request=None, cache=None):
    if not claim(s, lot, cache):
        lot["wait"] = "SOURCE_PORT"
        return False
    port = vacant(s, dest, cache)
    if not port:
        lot["wait"] = "DEST_FULL"
        return False
    plan = plan_move(master, s, lot["location"], dest, permit)
    if not plan:
        lot["wait"] = "OHT_WAIT"
        return False
    m = request or new_move(s, lot, dest)
    if cache is not None:
        cache.pop(dest)
    m.update(plan, port=port, source_port=lot["port"], state="RESERVED", rev=m["rev"] + 1)
    car = s["vehicles"][m["vehicle"]]
    car.update(active=m["id"], rev=car["rev"] + 1)
    lot.update(state="RESERVED", wait=None, rev=lot["rev"] + 1)
    enqueue(s, m)
    return True


def back_pressure(s):
    """Budget room for a second FOUP per pre-approved split before crossing into BE."""
    capacity = sum(
        v["capacity"]
        for v in s["stations"].values()
        if v["kind"] == "STOCKER" and v["zone"] == "BE"
    )
    used = 0
    for other in s["lots"].values():
        if other["state"] in ("DONE", "CREATED"):
            continue
        loc = s["moves"][other["move"]]["dest"] if other.get("move") else other["location"]
        if s["stations"][loc]["zone"] == "BE":
            used += 2 if other.get("auto_split") else 1
    return used + 2 > capacity


def dispatch_cost(master, s, lot, candidate):
    """Compare qualified alternatives without writing tentative OHT reservations."""
    busy, length, tool, _, _ = candidate
    origin = lot["location"]
    if origin == tool:
        return (0, 0, length, tool)
    probe = dict(s, free=s["free"].copy())
    plan = plan_move(master, probe, origin, tool, None)
    slots = occupancy(s, tool)
    queued = sum(
        slot["state"] == "RESERVED"
        or (slot["state"] == "OCCUPIED" and s["lots"][slot["lot"]]["state"] == "READY")
        for slot in slots.values()
    )
    travel_ms = plan["drop_ms"] - s["ms"] if plan else 0
    return (int(plan is None), int(busy) + queued, length + travel_ms, tool)


def relieve_blocked(master, s, lot, cache):
    """Vacate a full source only for actual upstream demand during a long block."""
    origin = lot["location"]
    if (
        lot.get("wait") not in ("PM", "UNIT_DOWN", "PM_REQUIRED", "Q_WINDOW")
        or origin not in master.tools
        or lot.get("transfer")
        or lot["dry"]
        or lot.get("blocked")
        or lot["holds"]
        or lot.get("move")
        or origin in s["jobs"][lot["jobs"][lot["cursor"]]]["tools"]
        or vacant(s, origin, cache)
    ):
        return False
    for other in s["lots"].values():
        if (
            other["state"] == "READY"
            and other["location"] != origin
            and not other["holds"]
            and other["ready_ms"] <= s["ms"]
            and other.get("wait") == "PORT_FULL"
            and origin in s["jobs"][other["jobs"][other["cursor"]]]["tools"]
        ):
            return buffer(master, s, lot, cache)
    return False


def buffer(master, s, lot, cache=None):
    origin = lot["location"]
    if not lot.get("port") or origin not in master.tools or lot.get("transfer"):
        return False
    # Reserve real storage before releasing a constrained tool port.
    zone = s["stations"][origin]["zone"]
    choices = []
    for dest, meta in s["stations"].items():
        if meta["kind"] != "STOCKER" or meta["zone"] != zone or not vacant(s, dest, cache):
            continue
        plan = plan_move(master, dict(s, free=s["free"].copy()), origin, dest, None)
        if plan:
            # Prefer stores with spare capacity, preserving at least one slot
            # for a subsequent urgent move whenever the zone allows it.
            used = len(occupancy(s, dest))
            capacity = meta["capacity"]
            choices.append((used + 1 == capacity, plan["drop_ms"], used / capacity, dest))
    if not choices or not book(master, s, lot, min(choices)[-1], cache=cache):
        return False
    s["moves"][lot["move"]]["reason"] = "PORT_RELIEF"
    return True


def deliver(s, m, op):
    lot = s["lots"][m["lot"]]
    car = s["vehicles"][m["vehicle"]]
    car["rev"] += 1
    m["rev"] += 1
    if op == "RETURN_HOME":
        if car["active"] == m["id"]:
            car["active"] = None
            if m.get("legacy"):
                upcoming = [
                    x
                    for x in s["moves"].values()
                    if x.get("legacy") and x["vehicle"] == car["id"] and x["return_ms"] > s["ms"]
                ]
                if upcoming:
                    car["active"] = min(upcoming, key=lambda x: x["return_ms"])["id"]
        m["returned_ms"] = s["ms"]
        return
    if (
        lot.get("move") != m["id"]
        or lot["slot_rev"] != m["slot_rev"]
        or lot["carrier"] != m["carrier"]
    ):
        raise ValueError("TRANSFER_CONFLICT")
    if op == "PICKUP":
        m.update(state="MOVING", picked_ms=s["ms"])
        lot.update(location=m["vehicle"], state="MOVING", port=None)
    else:
        m.update(state="DONE", delivered_ms=s["ms"])
        lot.pop("move")
        lot.update(location=m["dest"], port=m["port"], state="READY", wait=None)
        if m["manual"]:
            lot.update(state="STORED", lifecycle="STORED", wait="STOCKED")
    lot["rev"] += 1


def cancel(s, m, actor, reason):
    lot = s["lots"][m["lot"]]
    lot.pop("move")
    lot.update(
        state=m["prior_state"],
        rev=lot["rev"] + 1,
        wait="STOCKED" if lot["lifecycle"] == "STORED" else None,
    )
    m.update(
        state="CANCELLED",
        rev=m["rev"] + 1,
        generation=m["generation"] + 1,
        cancellation={"actor": actor, "reason": reason, "ms": s["ms"]},
    )
    if "vehicle" in m and m["start_ms"] >= s["ms"] and "paused_ms" not in m and not m.get("legacy"):
        # No physical departure. Release the calendar without disturbing other vehicles.
        car = s["vehicles"][m["vehicle"]]
        car.update(active=None, rev=car["rev"] + 1)
        s["free"].pop(car["id"], None)
        for nodes, _, _ in m["guards"]:
            for node in nodes:
                s["free"].pop(node, None)
        for other in bookings(s):
            for nodes, _, end in other["guards"]:
                if end > s["ms"]:
                    for node in nodes:
                        s["free"][node] = max(end, s["free"].get(node, 0))
    elif "vehicle" in m and "paused_ms" not in m:
        # An approaching empty vehicle keeps its protected itinerary until home.
        enqueue(s, m)
    schedule(s, s["ms"] + 1, 50, "DISPATCH", lot["id"])


def bookings(s):
    # Older runs could reserve several successive trips on a single vehicle.
    active = {v["active"] for v in s["vehicles"].values()}
    return [
        m
        for m in s["moves"].values()
        if m["id"] in active or (m.get("legacy") and "returned_ms" not in m)
    ]


def halt(s, car, cause, actor):
    now = s["ms"]
    car.update(status="DOWN", cause=cause, failed_ms=now, actor=actor)
    if not car["active"]:
        return
    # Freeze bookings sharing a remaining section, not unrelated vehicles.
    blocked = set()
    trips = bookings(s)
    while True:
        changed = False
        for m in trips:
            if "paused_ms" in m:
                continue
            remaining = {n for nodes, _, b in m["guards"] if b > now for n in nodes}
            if car["id"] != m["vehicle"] and not remaining.intersection(blocked):
                continue
            section = next((nodes for nodes, a, b in m["guards"] if a <= now < b), [])
            m.setdefault("interruptions", []).append(
                {
                    "ms": now,
                    "cause": cause,
                    "vehicle": car["id"],
                    "section": section,
                    "generation": m["generation"],
                    "old_drop_ms": m["drop_ms"],
                    "old_return_ms": m["return_ms"],
                    "guards": m["guards"],
                }
            )
            m.update(
                paused_ms=now, section=section, generation=m["generation"] + 1, rev=m["rev"] + 1
            )
            if m["state"] in ("RESERVED", "MOVING"):
                lot = s["lots"][m["lot"]]
                lot.update(wait="OHT_DOWN", rev=lot["rev"] + 1)
            blocked.update(remaining)
            changed = True
        if not changed:
            break
    s["blocked_nodes"] = sorted(blocked.union(s["blocked_nodes"]))


def recover(s):
    paused = [m for m in bookings(s) if "paused_ms" in m]
    still_down = {
        m["interruptions"][-1]["vehicle"]
        for m in paused
        if s["vehicles"][m["vehicle"]]["status"] != "IDLE"
    }
    blocked = set()
    now = s["ms"]
    for m in paused:
        if m["interruptions"][-1]["vehicle"] in still_down:
            blocked.update(n for nodes, _, b in m["guards"] if b > m["paused_ms"] for n in nodes)
            continue
        stopped = m.pop("paused_ms")
        delay = now - stopped + 1
        m.pop("section")
        m["interruptions"][-1]["resumed_ms"] = now + 1
        for field in ("start_ms", "pickup_ms", "drop_ms", "return_ms"):
            if m[field] > stopped:
                m[field] += delay
        spans = []
        for nodes, a, b in m["guards"]:
            if b > stopped:
                a = a + delay if a > stopped else a
                b += delay
                for node in nodes:
                    s["free"][node] = max(s["free"].get(node, 0), b)
            spans.append([nodes, a, b])
        m["guards"] = spans
        s["free"][m["vehicle"]] = max(m["return_ms"], s["free"].get(m["vehicle"], 0))
        m["rev"] += 1
        if m["state"] in ("RESERVED", "MOVING"):
            lot = s["lots"][m["lot"]]
            lot.update(wait=None, rev=lot["rev"] + 1)
        enqueue(s, m)
    s["blocked_nodes"] = sorted(blocked)
