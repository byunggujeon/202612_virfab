"""Per-unit half-open execution intervals from the same clocks used by dispatch."""

from .commands import require
from .scheduling import duration


def union(intervals):
    right = total = 0
    for start, end in sorted(intervals):
        total += max(0, end - max(right, start))
        right = max(right, end)
    return total


def stages(master, job):
    """Serial stage offsets in active time, before pauses. Parallel S lanes share a cycle."""
    tool = job["tool"]
    step = job["step"]
    policy = master.steps[step]["timing_policy"]
    info = master.tools[tool]
    uids = (
        [job["target_uid"]]
        if job.get("rework")
        else job.get("batch_uids") or sorted(job["slot_map"], key=job["slot_map"].get)
    )
    setup = job["setup_ms"]
    if setup:
        yield "ALL", "SETUP", 0, setup, None, False
    t = setup
    if policy == "FGA":
        for op, minutes in master.timing[tool]["cycle_min"]:
            if op == "SOAK":
                minutes = int(job["params"].get("soak_min", minutes))
            end = t + minutes * 60000
            yield "CH1", op, t, end, None, op in ("STABLE", "RAMP", "SOAK", "COOL")
            t = end
    elif policy == "MET":
        yield "CH1", "VERIFY", t, t + 30000, None, False
        t += 30000
        # Match the serial budget of 3 six-second moves plus 60 s for pressure changes.
        for uid in uids:
            for op, seconds in [("LOAD", 39), *master.timing[tool]["stages"][0], ("UNLOAD", 39)]:
                if op in ("MAIN", "FINISH"):
                    seconds = int(job["params"].get(op.lower() + "_s", seconds))
                end = t + seconds * 1000
                yield "CH1", op, t, end, uid, op not in ("LOAD", "UNLOAD")
                t = end
        yield "CH1", "CHECK", t, t + 30000, None, False
    else:
        length, ends, _ = duration(master, step, job["params"], tool, {}, len(uids))
        if not ends:
            yield "CH1", policy, t, length, None, True
            return
        lanes = int(info["units"]) if info["mode"] == "S" else 1
        for i, (uid, end) in enumerate(zip(uids, ends)):
            start = ends[i - lanes] if i >= lanes else t
            if policy in ("BUDGET_C", "BUDGET_T"):
                middle = start + (end - start) // (4 if policy == "BUDGET_T" else 2)
                first, second = (
                    ("PREPARE", "PROCESS") if policy == "BUDGET_T" else ("OXIDE", "NITRIDE")
                )
                yield "CH1", first, start, middle, uid, policy == "BUDGET_C"
                yield "CH2", second, middle, end, uid, True
            elif policy == "TEST":
                yield "CH1", "LOAD", start, start + 100000, uid, False
                yield "CH1", "PROBE", start + 100000, end, uid, True
            elif policy == "DRY":
                yield "CH1", "CLEAN_DRY", start, end - 15000, uid, True
                yield "CH1", "UNLOAD", end - 15000, end, uid, False
            else:
                yield f"CH{i % lanes + 1}", policy, start, end, uid, True
        if length > ends[-1]:
            yield "CH1", "CHECK", ends[-1], length, None, False


def spans(master, job, now):
    begin = job["start_ms"]
    finish = min(job["end_ms"] or now, now)
    gaps = [
        (r["ms"], min(r.get("resumed_ms", now), now))
        for r in job.get("interruptions", [])
        if r["ms"] < finish
    ]
    for a, b in gaps:
        yield "ALL", "BLOCKED", a, b, None, False
    if "cluster" in job:
        history = job["cluster"]["history"]
        # A completed wafer holds its chamber until the vacuum robot takes it out.
        ready = {}
        for row in history:
            unit = row["unit"]
            if row["src"] in ready:
                a, uid = ready.pop(row["src"])
                yield row["src"], "WAIT_PICK", a, row["start_ms"], uid, False
            if unit.startswith("CH") and row["end_ms"] is not None:
                ready[unit] = row["end_ms"], row["uid"]
            if not (unit.startswith("CH") or unit == "TOOL"):
                continue
            left = row["start_ms"]
            right = min(row["end_ms"] or now, now)
            for a, b in gaps:
                if a < right and b > left:
                    if left < a:
                        yield unit, row["op"], left, a, row["uid"], unit != "TOOL"
                    left = b
            if left < right:
                yield unit, row["op"], left, right, row["uid"], unit != "TOOL"
        for unit, (a, uid) in ready.items():
            yield unit, "WAIT_PICK", a, finish, uid, False
        return
    for unit, op, start, end, uid, process in stages(master, job):
        left, right = begin + start, begin + end
        for a, b in gaps:
            if right <= a:
                break
            if left < a:
                yield unit, op, left, a, uid, process
                left = a
            left += b - a
            right += b - a
        if left < finish:
            yield unit, op, left, min(right, finish), uid, process


def report(master, s, query):
    now = s["ms"]
    lo, hi = int(query.get("from_ms", 0)), int(query.get("to_ms", now))
    focus = query.get("tool")
    require(0 <= lo < hi <= now, "INVALID_WINDOW")
    require(focus is None or focus in master.tools, "NOT_FOUND", 404)
    units = {
        tool: {f"CH{i + 1}": [] for i in range(int(v["units"]))}
        for tool, v in master.tools.items()
        if not focus or tool == focus
    }
    history = []

    def add(job, unit, op, a, b, uid, process):
        a, b = max(lo, a), min(hi, b)
        if a >= b:
            return
        tool = job["tool"]
        for name, rows in units[tool].items():
            if unit in ("ALL", "TOOL", name):
                rows.append((a, b, process))
        if focus:
            history.append(
                {
                    "unit": unit,
                    "op": op,
                    "start_ms": a,
                    "end_ms": b,
                    "uid": uid,
                    "job": job["id"],
                    "process": process,
                }
            )

    for job in s["jobs"].values():
        if (
            job.get("tool") not in units
            or job["start_ms"] is None
            or job["start_ms"] >= hi
            or (job["end_ms"] or now) <= lo
        ):
            continue
        for row in spans(master, job, now):
            add(job, *row)
    for lot in s["lots"].values():
        for retry in [
            lot.get("remeasure", {}),
            *lot.get("inline_retries", []),
            *lot.get("inline_queue", []),
        ]:
            if "start_ms" in retry:
                job = s["jobs"][retry["job"]]
                if job["tool"] in units:
                    add(
                        job,
                        "CH1",
                        "REMEASURE",
                        retry["start_ms"],
                        retry.get("end_ms", now),
                        retry["uid"],
                        True,
                    )
    items = []
    for tool, lanes in units.items():
        details = []
        for name, rows in lanes.items():
            active = union((a, b) for a, b, p in rows if p)
            busy = union((a, b) for a, b, _ in rows)
            details.append(
                {
                    "unit": name,
                    "run_ms": active,
                    "busy_ms": busy,
                    "utilization": active / (hi - lo),
                    "occupancy": busy / (hi - lo),
                }
            )
        capacity = (hi - lo) * len(lanes)
        items.append(
            {
                "tool": tool,
                "units": details,
                "capacity_ms": capacity,
                "utilization": sum(v["run_ms"] for v in details) / capacity,
                "occupancy": sum(v["busy_ms"] for v in details) / capacity,
            }
        )
    history.sort(key=lambda r: (r["start_ms"], r["unit"]), reverse=True)
    offset = int(query.get("after", 0))
    require(offset >= 0)
    return {
        "from_ms": lo,
        "to_ms": hi,
        "items": items,
        "intervals": history[offset : offset + 200],
        "total": len(history),
    }
