"""Fab flow, tool demand and daily output from a single live Run snapshot."""

from collections import defaultdict

from . import lineage, transport, utilization
from .commands import require
from .maintenance import maximum, settings

DAY = 86_400_000
HOUR = 3_600_000
QUEUE_WAITS = {
    "PORT_FULL",
    "UNIT_BUSY",
    "PM",
    "PM_REQUIRED",
    "UNIT_DOWN",
    "RESOURCE",
    "OHT_WAIT",
    "SOURCE_PORT",
    "Q_WINDOW",
    "Q_PM",
    "Q_PORT",
    "Q_PRIORITY",
    "BE_CAPACITY",
}


def releases(s):
    # Old manual releases have no permanent ready timestamp. Mark first track-in estimates.
    booked = {
        row["lot"]: row["ms"]
        for row in s.get("intake", {}).get("history", [])
        if row["kind"] in ("NEW", "BOOKED")
    }
    times, estimates = {}, set()
    for name, lot in s["lots"].items():
        if (
            lot["state"] == "CREATED"
            or not lot["jobs"]
            or (
                lot.get("origin_sort")
                and not s["sorts"][lot["origin_sort"]].get("pre_release")
            )
        ):
            continue
        at = lot.get("release_ms", booked.get(name))
        if at is None:
            first = s["jobs"][lot["jobs"][0]]
            at = first.get("ready_ms")
            if at is None:
                at = first["start_ms"]
                if at is not None:
                    estimates.add(name)
                elif not lot["cursor"] and lot["state"] != "DONE":
                    at = lot.get("ready_ms")
        if at is not None and at <= s["ms"]:
            times[name] = at
    return times, estimates


def production(s, lo, stamps, estimates):
    now = s["ms"]
    days = {
        d: {
            "day": d,
            "input_wafers": 0,
            "fab_out": 0,
            "tested": 0,
            "scrapped": 0,
            "wip": 0,
            "cycle_ms": 0,
            "input_lots": set(),
            "out_lots": set(),
        }
        for d in range(lo // DAY, now // DAY + 1)
    }
    scrapped = {
        r["uid"]: r["executed_ms"]
        for r in s.get("dispositions", {}).values()
        if r["status"] == "SCRAPPED"
    }
    opening = 0
    sources = set()
    # Follow the physical UID through splits/merges. Count each wafer just once.
    for uid, wafer in lineage.inventory(s)["wafers"].items():
        lot = s["lots"][wafer["lot"]]
        if lot["lifecycle"] == "CLOSED" and lot["jobs"] and lot["steps"][-1] == "M23.01":
            end = s["jobs"][lot["jobs"][-1]]["end_ms"]
            if end is not None and end >= lo and uid not in scrapped:
                days[end // DAY]["tested"] += 1
        source = next((k for k in wafer["path"] if k in stamps), None)
        if source is None or "M22.01" not in s["lots"][source]["steps"]:
            continue
        sources.add(source)
        start = stamps[source]
        out = lot.get("fab_out_ms")
        retired = scrapped.get(uid, out)
        if start < lo:
            opening += int(retired is None or retired >= lo)
        else:
            row = days[start // DAY]
            row["input_wafers"] += 1
            row["input_lots"].add(source)
        if retired is None or retired < lo:
            continue
        row = days[retired // DAY]
        if uid in scrapped:
            row["scrapped"] += 1
        else:
            row["out_lots"].add(lot["id"])
            row["fab_out"] += 1
            row["cycle_ms"] += out - start
    cycle = output = inputs = tested = 0
    wip = opening
    for day, row in days.items():
        inputs += row["input_wafers"]
        tested += row["tested"]
        output += row["fab_out"]
        cycle += row["cycle_ms"]
        wip += row["input_wafers"] - row["fab_out"] - row["scrapped"]
        row["wip"] = wip
        row["input_lots"] = len(row["input_lots"])
        row["out_lots"] = len(row["out_lots"])
        row["cycle_ms"] = row["cycle_ms"] / row["fab_out"] if row["fab_out"] else None
        elapsed = min(DAY, now - day * DAY)
        row["wph"] = row["fab_out"] * HOUR / elapsed if elapsed else None
    return {
        "days": list(days.values()),
        "opening": opening,
        "wip": wip,
        "input_wafers": inputs,
        "fab_out": output,
        "tested": tested,
        "estimated_lots": sorted(sources & estimates),
        "cycle_ms": cycle / output if output else None,
        "wph": output * HOUR / (now - lo) if now > lo else None,
    }


def waiting(s, lo, stamps):
    """Wait from process readiness to track-in, excluding holds and physical moves."""
    transit, holds = defaultdict(list), defaultdict(list)
    samples, queues = defaultdict(list), defaultdict(list)
    for move in s["moves"].values():
        if "picked_ms" in move:
            transit[move["job"]].append((move["picked_ms"], move.get("delivered_ms", s["ms"])))
    for hold in s["holds"].values():
        holds[hold["target"]].append((hold["placed_ms"], hold["released_ms"] or s["ms"]))

    def elapsed(job, ready, start):
        excluded = holds[job["lot"]] + transit[job["id"]]
        return max(
            0,
            start
            - ready
            - utilization.union(
                (max(a, ready), min(b, start)) for a, b in excluded if a < start and b > ready
            ),
        )

    for name, lot in s["lots"].items():
        previous = stamps.get(name)
        if lot.get("origin_sort") and previous is None:
            previous = s["sorts"][lot["origin_sort"]].get("end_ms")
        for key in lot["jobs"]:
            job = s["jobs"][key]
            start = job["start_ms"]
            ready = job.get("ready_ms", previous)
            if start is not None and start >= lo and ready is not None:
                samples[job["tool"]].append(elapsed(job, ready, start))
            previous = job["end_ms"]
        if (
            lot["state"] != "READY"
            or lot["holds"]
            or lot["wait"] not in QUEUE_WAITS
            or lot["ready_ms"] > s["ms"]
            or lot["cursor"] >= len(lot["jobs"])
        ):
            continue
        job = s["jobs"][lot["jobs"][lot["cursor"]]]
        tools = job["tools"]
        if not tools:
            continue
        # Candidates are eligible, not assignments. Avoid double counting a shared queue.
        if lot["location"] in tools:
            tools = [lot["location"]]
        for tool in tools:
            queues[tool].append(
                {
                    "lot": name,
                    "step": job["step"],
                    "location": lot["location"],
                    "wait": lot["wait"],
                    "wait_ms": elapsed(job, lot["ready_ms"], s["ms"]),
                    "choices": len(tools),
                }
            )
    return samples, queues


def report(master, s, query):
    require(query.keys() <= {"days"})
    days = str(query.get("days", 7))
    require(days in ("1", "7", "14", "30", "90"), "INVALID_WINDOW")
    now = s["ms"]
    lo = max(0, now // DAY + 1 - int(days)) * DAY
    stamps, estimates = releases(s)
    result = production(s, lo, stamps, estimates)
    samples, queues = waiting(s, lo, stamps)
    use = {}
    if now > lo:
        use = {r["tool"]: r for r in utilization.report(master, s, {"from_ms": lo})["items"]}
    stations = transport.view(s)
    rows = []
    for key, asset in s["equipment"].items():
        rule = asset["auto_pm"]
        group = master.tools[key]["group"]
        pending = sorted(queues[key], key=lambda w: (-w["wait_ms"], w["lot"]))
        waits = samples[key]
        service_ms = utilization.union(
            (max(lo, a), min(now, b)) for a, b in asset["pm"] if a < now and b > lo
        )
        rows.append(
            {
                "tool": key,
                "group": group,
                "status": asset["status"],
                "age": asset["age"],
                "auto_pm": rule,
                "defaults": settings(group),
                "maximum": maximum(group),
                "service_ms": service_ms,
                "services": sum(r["start_ms"] >= lo for r in asset.get("automatic_services", [])),
                "pm_end_ms": next((b for a, b in asset["pm"] if a <= now < b), None),
                "utilization": use.get(key, {}).get("utilization"),
                "occupancy": use.get(key, {}).get("occupancy"),
                "ports": stations[key]["capacity"],
                "free": stations[key]["free"],
                "queue": pending,
                "current_wait_ms": sum(r["wait_ms"] / r["choices"] for r in pending),
                "starts": len(waits),
                "mean_wait_ms": sum(waits) / len(waits) if waits else None,
                "total_wait_ms": sum(waits),
            }
        )
    rows.sort(key=lambda r: (-r["current_wait_ms"], -r["total_wait_ms"], r["tool"]))
    stores = [
        {
            "id": k,
            "capacity": v["capacity"],
            "free": v["free"],
            "lots": [a["lot"] for a in v["slots"].values()],
        }
        for k, v in stations.items()
        if v["kind"] == "STOCKER"
    ]
    return dict(
        result,
        from_ms=lo,
        as_of_ms=now,
        tools=rows,
        stockers=stores,
        port_waits=sum(
            l["state"] == "READY" and l["wait"] == "PORT_FULL" and not l["holds"]
            for l in s["lots"].values()
        ),
        detours=sum(
            m.get("reason") == "PORT_RELIEF" and m.get("delivered_ms", -1) >= lo
            for m in s["moves"].values()
        ),
    )
