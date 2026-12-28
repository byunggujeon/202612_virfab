"""Millisecond resource calendars and directed rail routing."""

from heapq import heappop, heappush
from math import ceil, sqrt

HOMES = {"FE1": "N19", "BE1": "S7", "BE2": "S13", "TS1": "S23"}
LIMIT = (1 << 63) - 1
Q_LIMIT = 7_200_000
Q_WARN = 600_000
POLICIES = ('CONSTRAINT', 'FIFO', 'EDD', 'SPT')


def schedule(state, ms, phase, op, target, detail=None):
    state["seq"] += 1
    heappush(state["queue"], [ms, phase, state["seq"], op, target, detail])


def travel(distance, speed):
    seconds = distance / speed + speed if distance >= speed**2 else 2 * sqrt(distance)
    return ceil(seconds * 1000)


def route(master, source, dest, permit, blocked=()):
    if source in blocked:
        raise ValueError("ACCESS")
    heap = [(0, [source])]
    seen = set()
    while heap:
        distance, path = heappop(heap)
        node = path[-1]
        if node == dest:
            return path
        if node in seen:
            continue
        seen.add(node)
        for other, length, policy in master.links[node]:
            if (
                other not in seen
                and other not in blocked
                and (policy == "BOTH" or permit == "EMPTY" or policy == permit)
            ):
                heappush(heap, (distance + length, path + [other]))
    raise ValueError("ACCESS")


def plan_move(master, state, source, dest, permit):
    zone = (
        master.tools[source]["access"]
        if source in master.tools
        else state["stations"][source]["zone"]
    )
    blocked = state.get("blocked_nodes", ())

    def path_between(a, b, access):
        if blocked:
            return route(master, a, b, access, blocked)
        # The topology is immutable within a resolved master revision.
        paths = master.paths
        key = (a, b, access)
        if key not in paths:
            paths[key] = route(master, a, b, access)
        return paths[key]

    loaded = None
    options = []
    for vehicle, home in HOMES.items():
        if not vehicle.startswith("TS" if zone == "TEST" else zone):
            continue
        car = state.get("vehicles", {}).get(vehicle, {})
        if car.get("status", "IDLE") != "IDLE" or car.get("active"):
            continue
        try:
            if loaded is None:
                loaded = path_between(source, dest, permit)
            approach = path_between(home, source, "EMPTY")
            back = path_between(dest, home, "EMPTY")
        except ValueError:
            continue
        start = max(state["ms"], state["free"].get(vehicle, 0))
        spans = []
        offset = travel(4, 3)

        def segment(path, speed, spans=spans):
            nonlocal offset
            begin = 0
            coords = master.coordinates
            for i in range(1, len(path)):
                if i + 1 < len(path):
                    prev, here, nxt = [coords[n] for n in path[i - 1 : i + 2]]
                    if prev[0] == here[0] == nxt[0] or prev[1] == here[1] == nxt[1]:
                        continue
                nodes = path[begin : i + 1]
                length = sum(abs(a - b) for a, b in zip(coords[nodes[0]], coords[nodes[-1]]))
                end = offset + travel(length, speed)
                # Reserve the entire straight section including its guarded nodes.
                spans.append((nodes, offset, end + 500))
                begin, offset = i, end

        segment(approach, 3)
        spans.append(([source], offset, offset + 12500))
        offset += 12000
        pickup = offset
        segment(loaded, 2)
        spans.append(([dest], offset, offset + 12500))
        offset += 12000
        drop = offset
        segment(back, 3)
        for nodes, a, _ in spans:
            start = max(start, max(state["free"].get(n, 0) for n in nodes) - a)
        end = start + offset + travel(4, 3)
        options.append((start + drop, start, vehicle, start + pickup, end, spans))
    if not options:
        return None
    drop, start, vehicle, pickup, end, spans = min(options)
    for nodes, _, b in spans:
        for node in nodes:
            state["free"][node] = start + b
    state["free"][vehicle] = end
    return {
        "source": source,
        "dest": dest,
        "vehicle": vehicle,
        "path": loaded,
        "start_ms": start,
        "pickup_ms": pickup,
        "drop_ms": drop,
        "return_ms": end,
        "guards": [[nodes, start + a, start + b] for nodes, a, b in spans],
    }


def duration(master, step, params, tool, asset, qty):
    v = master.steps[step]
    policy = v["timing_policy"]
    budget = float(v["cohort_min"]) * 60000
    extra = int(params.get("extra_ms", 0)) + 1000 * sum(
        int(v) for k, v in params.items() if k.endswith("extra_s")
    )
    extra += (int(params.get("screen_s", 480)) - 480) * 1000
    extra += (int(params.get("oxidation_s", 1800)) - 1800) * 1000
    if hasattr(master, "schemas"):
        defs = master.schemas[step]["parameter_defs"]
        extra += 1000 * sum(params[k]-defs[k]["por_value"] for k in ("deposition_s","polish_s","ox_s","nit_s") if k in params)
        extra += 250 * (params.get("sites",5)-5)
    per = ceil(budget / 24)
    setup = 0
    post = 0
    if policy == "TEST":
        # One contact attempt per die, no additional recontacts in the initial plan.
        setup, post = 210000, 30000
        per = (
            100000
            + len(master.grid) * (150 + 250 + 3000 + int(params.get("settle_ms", 0)))
            + 7 * 15000
        )
    elif policy in ("MET", "PVD"):
        previous = asset.get("condition")
        condition = "EXP" if float(params.get("select", 1)) != 1 else "POR"
        transitions = {"MET": (90, 30, 390, 540), "PVD": (150, 60, 450, 630)}
        first, same, experiment, baseline = transitions[policy]
        if previous is None:
            setup = first
        elif previous == condition:
            setup = same
        else:
            setup = experiment if condition == "EXP" else baseline
        setup *= 1000
        stages = master.timing[tool]["stages"]
        per = sum(t for chamber in stages for _, t in chamber) * 1000
        if policy == "PVD":
            # F05 pipeline: first wafer handling, then CH4 plus two VR moves per wafer.
            if "alcu_s" in params:
                per = 1000 * (stages[0][0][1]+params["ti_s"]+params["tin_s"]+params["alcu_s"])
            first_out = setup + per + 100000
            cycle = params.get("alcu_s",stages[3][0][1]) * 1000 + 16000
            ends = [first_out + i * cycle for i in range(qty)]
            return ends[-1] + 50000, ends, setup
        # Conservative serial transport, one align and two pressure transitions.
        per += (6 * (len(stages) + 2) + 60) * 1000
        per += (
            int(params.get("main_s", 100)) - 100 + int(params.get("finish_s", 122)) - 122
        ) * 1000
        post = 30000
    elif policy == "FGA":
        cycle = master.timing[tool]["cycle_min"]
        return (sum(t for _, t in cycle) + int(params.get("soak_min", 30)) - 30) * 60000, [], 0
    elif policy == "BUDGET_B":
        return ceil(budget) + extra, [], 0
    elif policy in ("OUT", "RCV"):
        return (300000 if policy == "OUT" else 60000), [], 0
    else:
        per = {"DRY": 180000, "BIM_PRE": 150000, "MON_POST": 180000, "BIM_POST": 75000}.get(
            policy, per
        )
        per += (
            extra
            + (
                int(params.get("soak_s", 30))
                - 30
                + int(params.get("nitride_s", 144))
                - 144
                + int(params.get("oxide_s", 121))
                - 121
            )
            * 1000
        )
    units = int(master.tools[tool]["units"]) if v["mode"] == "S" else 1
    verify = 30000 if policy in ("MET", "PVD") else 0
    ends = [setup + verify + per * (i // units + 1) for i in range(qty)]
    return ends[-1] + post, ends, setup


def q_allowed(dry_ms, load_ms):
    return 0 <= load_ms - dry_ms <= Q_LIMIT


def priority(lot, now):
    margin = q_left(lot, now)
    urgent = margin is not None and margin <= Q_WARN
    rank = 0 if urgent else 1 if lot["priority"] == "HOT" else 2
    return rank, lot.get("due_ms", LIMIT + 1), lot["ready_ms"], lot["id"]


def q_left(lot, now):
    if not lot["dry"] or lot.get("loaded_ms") is not None:
        return None
    return min(lot["dry"].values()) + Q_LIMIT - now


def shortest_processing(master, state, lot):
    """Nominal next-job duration, including setup, before physical admission checks."""
    job = state["jobs"][lot["jobs"][lot["cursor"]]]
    qty = 1 if job.get("rework") else len(job.get("batch_uids", lot["uids"]))
    if not qty or job["state"] == "CANCELLED":
        return None
    candidates = []
    for tool in job["tools"]:
        asset = state["equipment"][tool]
        if (
            asset["status"] not in ("IDLE", "RUN")
            or asset.get("unavailable")
            or asset.get("sorting")
        ):
            continue
        length = duration(master, job["step"], job["params"], tool, asset, qty)[0]
        if tool == lot["location"]:
            return length
        candidates.append((asset["status"] == "RUN" or bool(asset["job"]), length))
    return min(candidates)[1] if candidates else None


def ready_order(master, state, estimates=None):
    """The dispatcher and operator view share exactly one candidate ordering."""
    now = state["ms"]
    policy = state.get("policy", "CONSTRAINT")

    def key(lot):
        fifo = lot["ready_ms"], lot["id"]
        if policy == "FIFO":
            return fifo
        if policy == "EDD":
            return lot.get("due_ms", LIMIT + 1), *fifo
        if policy == "SPT":
            length = shortest_processing(master, state, lot)
            if estimates is not None:
                estimates[lot["id"]] = length
            return length if length is not None else LIMIT + 1, *fifo
        return priority(lot, now)

    return sorted(
        (
            lot
            for lot in state["lots"].values()
            if lot["state"] == "READY" and lot["ready_ms"] <= now and not lot["holds"]
        ),
        key=key,
    )


def dispatch_report(master, state):
    estimates = {}
    ordered = ready_order(master, state, estimates)
    windows = {}
    now = state["ms"]
    for lot in state["lots"].values():
        left = q_left(lot, now)
        if left is None:
            continue
        earliest = min(lot["dry"], key=lambda uid: (lot["dry"][uid], uid))
        windows[lot["id"]] = {
            "uid": earliest,
            "limit_ms": now + left,
            "remaining_ms": left,
            "status": "EXPIRED" if left < 0 else "URGENT" if left <= Q_WARN else "OPEN",
        }
    return {
        "policy": state.get("policy", "CONSTRAINT"),
        "order": [lot["id"] for lot in ordered],
        "estimates_ms": estimates,
        "windows": windows,
        "q_limit_ms": Q_LIMIT,
        "q_warn_ms": Q_WARN,
    }
