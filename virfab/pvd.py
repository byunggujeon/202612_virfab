"""Independent PVD clusters. Millisecond handling times follow the PVD intervals in F05."""

from .scheduling import schedule

PATH = ("HOME", "AL", "LI", "CH1", "CH2", "CH3", "CH4", "LO", "OUT")
CHAMBERS = PATH[3:7]
UNITS = (*CHAMBERS, "LI", "LO", "AL", "VR", "ATM")
RESET = {"LI": 16000, "LO": 20000}
HANDLING = {"AL": ("ALIGN", 6000), "LI": ("PUMP", 20000), "LO": ("VENT", 16000)}


def operation(state, job, resource, op, length, uid=None, src=None, dst=None):
    cluster = job["cluster"]
    index = len(cluster["history"])
    cluster["busy"][resource] = index
    cluster["history"].append(
        {
            "unit": resource,
            "op": op,
            "uid": uid,
            "src": src,
            "dst": dst,
            "start_ms": state["ms"],
            "end_ms": None,
        }
    )
    schedule(state, state["ms"] + length, 20, "PVD_END", job["id"], str(index))


def start(state, job, lot):
    job["cluster"] = {
        "positions": dict.fromkeys(job.get("batch_uids", lot["uids"]), "HOME"),
        "ready": {},
        "busy": {},
        "history": [],
    }
    operation(state, job, "TOOL", "SETUP", job["setup_ms"])


def occupied(cluster):
    # A moving wafer retains its source until delivery and reserves the destination.
    result = set(cluster["positions"].values()) | set(cluster["busy"])
    for index in cluster["busy"].values():
        task = cluster["history"][index]
        if task["op"] == "MOVE":
            result.update((task["src"], task["dst"]))
    return result


def dispatch(state):
    for asset in state["equipment"].values():
        if asset["status"] == "RUN" and asset["job"] in state["jobs"]:
            dispatch_cluster(state, asset)


def dispatch_cluster(state, asset):
    job = state["jobs"][asset["job"]]
    cluster = job.get("cluster")
    if not cluster or "TOOL" in cluster["busy"]:
        return
    lot = state["lots"][job["lot"]]
    positions = cluster["positions"]
    if all(loc == "OUT" for loc in positions.values()) and not cluster["busy"]:
        operation(state, job, "TOOL", "VERIFY", 30000)
        return
    down = set(asset.get("unavailable", {}))
    lot["wait"] = "UNIT_DOWN" if down else None
    for i in reversed(range(len(PATH) - 1)):
        src, dst = PATH[i : i + 2]
        robot = "ATM" if src in ("HOME", "AL", "LO") else "VR"
        used = occupied(cluster)
        if robot in down or robot in used or (dst != "OUT" and dst in used) or dst in down:
            continue
        if src == "HOME":
            uid = next(
                (u for u in job.get("batch_uids", lot["uids"]) if positions[u] == "HOME"), None
            )
        else:
            uid = cluster["ready"].pop(src, None)
        if uid:
            positions[uid] = robot
            operation(state, job, robot, "MOVE", 6000 if robot == "ATM" else 8000, uid, src, dst)


def finish(engine, job, index):
    state = engine.s
    cluster = job["cluster"]
    item = cluster["history"][int(index)]
    unit, op, uid = item["unit"], item["op"], item["uid"]
    del cluster["busy"][unit]
    item["end_ms"] = state["ms"]
    if op == "MOVE":
        src, dst = item["src"], item["dst"]
        cluster["positions"][uid] = dst
        if src in RESET:
            operation(state, job, src, "RESET", RESET[src])
        if dst == "OUT":
            schedule(state, state["ms"], 20, "WAFER_END", job["id"], uid)
        elif dst in CHAMBERS:
            name, seconds = engine.master.timing[job["tool"]]["stages"][CHAMBERS.index(dst)][0]
            seconds = job["params"].get(name.lower()+"_s", seconds)
            operation(state, job, dst, name, seconds * 1000, uid)
        else:
            name, duration = HANDLING[dst]
            operation(state, job, dst, name, duration, uid)
    elif op == "VERIFY":
        schedule(state, state["ms"], 20, "LOT_END", job["id"])
    elif uid:
        cluster["ready"][unit] = uid
