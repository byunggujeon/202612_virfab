"""Wafer ownership and physical location from the current Run and immutable sort records."""

from collections import Counter

STOPS = ("M01.02", "M07.05", "M15.09", "M16.03", "M19.02")
PR_ROUTE = ["M07.07", "M07.08", "M07.01", "M07.02", "M07.03", "M07.04", "M07.05"]


def entry(lot):
    return lot.get("entry_map", lot["slot_map"])


def genealogy(state, lot, uid):
    path = [lot["id"]]
    while lot.get("parents"):
        parent = next(k for k in lot["parents"] if uid in entry(state["lots"][k]))
        path.append(parent)
        lot = state["lots"][parent]
    return path[::-1]


def inventory(state):
    wafers = {}
    duplicate = set()
    roots = [u for lot in state["lots"].values() if not lot.get("parents") for u in entry(lot)]
    for lot in state["lots"].values():
        order = state.get("sorts", {}).get(lot.get("sorting"))
        positions = {}
        if lot["state"] in ("RUNNING", "INTERRUPTED") and lot["jobs"]:
            positions = (
                state["jobs"][lot["jobs"][lot["cursor"]]].get("cluster", {}).get("positions", {})
            )
        for uid, slot in (lot["slot_map"] | lot.get("scrapped", {})).items():
            if uid in wafers:
                duplicate.add(uid)
            path = genealogy(state, lot, uid)
            root = state["lots"][path[0]]
            status = lot["lifecycle"]
            location = lot["location"]
            carrier = lot["carrier"]
            actual_slot = slot
            if uid in positions and positions[uid] not in ("HOME", "OUT"):
                location += "." + positions[uid]
                carrier = actual_slot = None
            if uid in lot.get("scrapped", {}):
                status = location = "SCRAPPED"
                carrier = actual_slot = None
            elif order and uid in order["moved"]:
                dest = next(d for d in order["destinations"] if uid in d["slot_map"])
                location = "STAGED"
                carrier, actual_slot = dest["carrier"], dest["slot_map"][uid]
            wafers[uid] = {
                "uid": uid,
                "root_lot": path[0],
                "root_slot": entry(root)[uid],
                "lot": lot["id"],
                "home_slot": slot,
                "location": location,
                "carrier": carrier,
                "slot": actual_slot,
                "lifecycle": status,
                "path": path,
                "rev": lot["rev"],
            }
    counts = Counter(r["lifecycle"] for r in wafers.values())
    return {
        "wafers": wafers,
        "counts": dict(counts),
        "total": len(roots),
        "balanced": not duplicate
        and len(roots) == len(wafers)
        and set(roots) == wafers.keys()
        and all(
            l["qty"] == len(l["uids"]) == len(l["slot_map"])
            and set(l["uids"]) == l["slot_map"].keys()
            for l in state["lots"].values()
        ),
    }


def verified_path(state, lot):
    """All completed segments must cover each surviving UID in process order."""
    for uid in lot["uids"]:
        steps = []
        for key in genealogy(state, lot, uid):
            segment = state["lots"][key]
            for job_id in segment["jobs"][: segment["cursor"]]:
                job = state["jobs"][job_id]
                if job["step"] >= "M22.01":
                    continue
                if "batch_uids" in job and uid not in job["batch_uids"]:
                    continue
                if job.get("rework") and job["target_uid"] != uid:
                    continue
                if (
                    job["state"] != "DONE"
                    or uid not in job["completed"]
                    or job["slot_map"].get(uid) != entry(segment)[uid]
                    or job["tool"] not in job["tools"]
                ):
                    return False
                if job.get("rewash_of"):
                    original = state["jobs"][job["rewash_of"]]
                    if not any(
                        job_id in r["jobs"] and r["remaining_nm"].get(uid, 0) >= 938
                        for r in segment.get("rewashes", [])
                    ) or any(
                        job[k] != original[k] for k in ("step", "lot", "recipe", "tools", "params")
                    ):
                        return False
                elif not job.get("rework"):
                    steps.append(job["step"])
        planned = [
            state["jobs"][k]["step"]
            for k in lot["jobs"]
            if not state["jobs"][k].get("rework") and not state["jobs"][k].get("rewash_of")
        ]
        planned = lot.get("trial_route", planned)
        if steps != lot.get("prior_steps", []) + [step for step in planned if step < "M22.01"]:
            return False
    return True
