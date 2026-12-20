"""Manufacturing release evidence and independent receiving records."""

from .lineage import verified_path


def contents(lot):
    return {"carrier": lot["carrier"], "slot_map": dict(lot["slot_map"])}


def cleared(state, lot):
    if lot["holds"] or lot.get("blocked") or lot["lifecycle"] != "ACTIVE":
        return False
    if lot["plan_rev"] != "FULL" and not lot["snapshot"]:
        return False
    if set(lot["uids"]) != lot["slot_map"].keys() or lot["qty"] != len(lot["slot_map"]):
        return False
    for key in lot["jobs"]:
        job = state["jobs"][key]
        if job["eps"]:
            eps = state["eps"][job["eps"]]
            experiment = state["experiments"][eps["issue"]]
            approved = {experiment["approval"]["id"]}
            approved.update(
                c["hash"] for c in experiment.get("history", []) if c["status"] == "ISSUED"
            )
            if (
                experiment["status"] != "ISSUED"
                or eps["slot_map"] != lot["slot_map"]
                or eps["hash"] not in approved
                or job.get("started_eps", job["eps"]) != job["eps"]
                or eps["job"] != key
                or any(eps[k] != job[k] for k in ("tools", "recipe", "params"))
            ):
                return False
    if lot.get("trial_ids"):
        from .lot_trials import cleared as trials_cleared

        if not trials_cleared(state, lot):
            return False
    return verified_path(state, lot)


def approve(state, lot, actor, evidence):
    lot["wait"] = None
    lot["manifest"] = dict(lot["slot_map"])
    lot["transfer"] = {
        "id": lot["id"],
        "rev": 1,
        "manifest_rev": 1,
        "manifest": contents(lot),
        "slot_rev": lot["slot_rev"],
        "approval": {
            "actor": actor,
            "evidence": evidence,
            "ms": state["ms"],
            "plan": lot["plan_rev"],
            "jobs": list(lot["jobs"]),
        },
        "status": "APPROVED",
        "attempts": [],
    }


def authorized(lot):
    transfer = lot["transfer"]
    return (
        transfer["manifest"] == contents(lot)
        and transfer["slot_rev"] == lot["slot_rev"]
        and transfer["approval"]["jobs"] == lot["jobs"]
        and transfer["approval"]["plan"] == lot["plan_rev"]
    )


def receive(state, lot, scan, actor, hold):
    transfer = lot["transfer"]
    expected = transfer["manifest"]
    diff = []
    if scan["carrier"] != expected["carrier"]:
        diff.append({"field": "FOUP", "expected": expected["carrier"], "actual": scan["carrier"]})
    for uid in sorted(expected["slot_map"].keys() | scan["slot_map"].keys()):
        home, actual = expected["slot_map"].get(uid), scan["slot_map"].get(uid)
        if home != actual:
            diff.append({"field": uid, "expected": home, "actual": actual})
    transfer["attempts"].append({"scan": scan, "actor": actor, "ms": state["ms"], "diff": diff})
    transfer["rev"] += 1
    lot["rev"] += 1
    if diff or not authorized(lot):
        if "hold" not in transfer:
            transfer["hold"] = hold(state, lot, "SCAN_MISMATCH", "SYSTEM")
        transfer.update(status="QUARANTINE")
        lot["wait"] = "SCAN_MISMATCH"
        return
    if "hold" in transfer:
        key = transfer.pop("hold")
        lot["holds"].remove(key)
        record = state["holds"][key]
        record.update(
            released_ms=state["ms"], released_by=actor, evidence="RESCAN", rev=record["rev"] + 1
        )
    transfer["status"] = "RECEIVED"
    lot.update(lifecycle="RECEIVED", received_ms=state["ms"], wait=None)
