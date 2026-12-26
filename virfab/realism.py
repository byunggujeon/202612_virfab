"""Optional run-local tool effects. All draws have independent, restart-stable keys."""

from hashlib import sha256
from random import Random

import numpy as np

from . import data, p2
from .scheduling import LIMIT, schedule

TEMP = {"M05.02", "M10.01", "M21.01"}
# Process setpoints with physical responses in F08. Percent offsets are relative to the Recipe.
SETPOINT = {
    4: ("dose_pct", 100),
    5: ("tox_nm", 80),
    6: ("poly_nm", 350),
    7: ("Lg_um", 10),
    8: ("dose_pct", 100),
    9: ("dose_pct", 100),
    10: ("soak_s", 30),
    11: ("ild_nm", 900),
    12: ("remove_nm", 550),
    14: ("AlCu_nm", 1000),
    16: ("oxide_nm", 300),
    17: ("oxide_s", 121),
    21: ("temp_C", 400),
}
DEFAULT = {
    "enabled": False,
    "bias_pct": None,
    "drift_pct": 0.5,
    "mtbf_h": 0,
    "mttr_min": 30,
    "event": "NONE",
    "chance_pct": 0,
    "magnitude": 0,
    "review": False,
}


def rng(s, *key):
    return Random(sha256(data.encode([s["seed"], "tool-v1", *key]).encode()).digest())


def configure(engine, asset, args, actor):
    from .commands import require

    s = engine.s
    settings = {**DEFAULT, **args["settings"]} if isinstance(args["settings"], dict) else {}
    require(settings.keys() == DEFAULT.keys())

    def bounded(key, lo, hi):
        x = settings[key]
        return type(x) in (float, int) and lo <= x <= hi

    require(
        type(settings["enabled"]) is bool
        and type(settings["review"]) is bool
        and (settings["bias_pct"] is None or bounded("bias_pct", -3, 3))
        and bounded("drift_pct", -5, 5)
        and bounded("mtbf_h", 0, 1e6)
        and bounded("mttr_min", 0.01, 10080)
        and bounded("chance_pct", 0, 100)
    )
    event = settings["event"]
    require(event in ("NONE", "PARTICLE", "TEMPERATURE", "MEASUREMENT"))
    if event == "PARTICLE":
        require(bounded("magnitude", 0.01, 100))
    elif event == "TEMPERATURE":
        require(bounded("magnitude", -10, 10) and settings["magnitude"] != 0)
    else:
        require(bounded("magnitude", 0, 0))
    targets = [asset]
    if "fleet_rev" in args:
        require(type(args["fleet_rev"]) is int and s["rev"] == args["fleet_rev"], "STALE", 409)
        targets = list(s["equipment"].values())
    for tool in targets:
        bias = settings["bias_pct"]
        if bias is None:
            bias = round(rng(s, tool["id"], "bias").uniform(-0.4, 0.4), 6)
        tool["realism"] = {**settings, "offset": bias, "actor": actor, "ms": s["ms"]}
        tool["rev"] += 1


def start(engine, asset, job, length):
    s = engine.s
    cfg = asset.get("realism")
    if not cfg or not cfg["enabled"]:
        return
    step = job["step"]
    inline = step in data.MEASURE and job["model"] != p2.MODEL
    event = cfg["event"]
    eligible = {
        "PARTICLE": step in data.EFFECT
        and step not in ("M18.01", "M23.01")
        and job["model"] != p2.MODEL,
        "TEMPERATURE": step in TEMP,
        "MEASUREMENT": inline,
        "NONE": False,
    }
    key = (asset["id"], job["id"], s["ms"])
    active = eligible[event] and rng(s, *key, "event").random() * 100 < cfg["chance_pct"]
    effect = {
        "bias_pct": cfg["offset"],
        "drift_pct": cfg["drift_pct"],
        "limit": asset["auto_pm"]["limit_wafers"],
        "event": event if active else "NONE",
        "magnitude": cfg["magnitude"] if active else 0,
        "review": inline and cfg["review"],
    }
    job["tool_effect"] = effect
    if active:
        engine.log(50, "PROCESS_EXCURSION", job["id"], event)
    # Exponential operating time. Idle intervals do not consume tool life.
    if cfg["mtbf_h"] and not any(b > s["ms"] for _, b in asset["pm"]):
        delay = max(1, round(rng(s, *key, "failure").expovariate(1) * cfg["mtbf_h"] * 3600000))
        repair = max(1, round(rng(s, *key, "repair").expovariate(1) * cfg["mttr_min"] * 60000))
        if delay <= length and s["ms"] + delay + repair < LIMIT:
            schedule(s, s["ms"] + delay, 1, "RANDOM_FAIL", job["id"], str(repair))


def service(engine, op, job, detail):
    from .commands import equipment

    s = engine.s
    asset = s["equipment"][job["tool"]]
    if op == "RANDOM_FAIL":
        if (
            job["state"] != "RUNNING"
            or asset["job"] != job["id"]
            or job.get("interruptions")
            or asset.get("unavailable")
        ):
            return
        equipment(
            engine,
            asset,
            "FAIL",
            {"scope": "TOOL", "affected": [job["id"]], "cause": "MTBF"},
            "SYSTEM",
            "MTBF",
        )
        at = s["ms"] + int(detail)
        asset["auto_repair"] = {"job": job["id"], "due_ms": at}
        schedule(s, at, 5, "AUTO_REPAIR", job["id"])
    elif asset.get("auto_repair", {}).get("job") == job["id"] and asset["status"] == "DOWN":
        equipment(engine, asset, "REPAIR", {"repair_record": "MTTR"}, "SYSTEM", "MTTR")
        equipment(
            engine, asset, "QUALIFY", {"scope": "TOOL", "test_result": "PASS"}, "SYSTEM", "MTTR"
        )


def offset(effect, age):
    return effect["bias_pct"] + effect["drift_pct"] * min(1, age / effect["limit"])


def inputs(job, age, params):
    effect = job.get("tool_effect")
    if not effect:
        return
    module = data.EFFECT[job["step"]]
    pct = offset(effect, age)
    if module in SETPOINT and (pct or effect["event"] == "TEMPERATURE"):
        name, base = SETPOINT[module]
        value = float(params.get(name, base)) * (1 + pct / 100)
        params[name] = value
    if module in (2, 20) and pct:
        params["removal_pct"] = min(99.9, max(1, float(params.get("removal_pct", 89.97)) + pct))
    if effect["event"] == "TEMPERATURE":
        delta = effect["magnitude"]
        if module == 5:
            params["tox_nm"] *= 1 + delta * 0.002
        elif module == 10:
            params["thermal_shift"] = delta
        elif module == 21:
            params["temp_C"] += delta


def response(s, job, age, uid, physical):
    effect = job.get("tool_effect")
    step = job["step"]
    if effect:
        scale = 1 + offset(effect, age) / 100
        if step == "M03.18":
            physical["STI"] *= scale
        if step == "M13.08":
            physical["Rc"] *= scale
        if step == "M15.05":
            physical["loss"] *= scale
            physical["loss_obs"] += physical["loss"] * (1 - 1 / scale)
            physical["margin"] = physical["cap"] - physical["loss"]
        if step == "M23.01":
            physical["beta"] *= scale
        if effect["event"] == "PARTICLE":
            key = "particles_" + str(job["start_ms"])
            gen = np.random.default_rng(rng(s, job["id"], uid, "particles").getrandbits(64))
            physical[key] = gen.random(len(physical["Na15"])) < effect["magnitude"] / 100
    if step == "M23.01":
        for k, v in physical.items():
            if k.startswith("particles_"):
                physical["off"][v] = np.maximum(physical["off"][v], 150.0)


def readings(s, job, uid, age, rows, retry):
    effect = job.get("tool_effect")
    if not effect or job["step"] not in data.MEASURE:
        return
    gain = 1 + offset(effect, age) / 100
    noise = rng(s, job["id"], uid, "reread")
    for row in rows:
        if type(row["value"]) in (float, int):
            row["value"] *= gain * (1 + noise.gauss(0, 0.0002) if retry else 1)
            if not retry and effect["event"] == "MEASUREMENT":
                row.update(value=None, quality="FAILED", reason="MEASUREMENT")


def review_inline(s, lot, job, pub, failed):
    from .engine import hold

    if pub.get("retry_of") or not (failed or job.get("tool_effect", {}).get("review")):
        return
    if "inline_review" not in lot:
        key = hold(s, lot, "INLINE_REVIEW", "SYSTEM")
        lot["inline_review"] = {"hold": key, "job": job["id"], "samples": {}}
    lot["inline_review"]["samples"][pub["uid"]] = {"source": pub["id"], "failed": failed}
    lot["rev"] += 1


def inline_action(engine, lot, op, args, actor):
    from .commands import nonempty, require

    s = engine.s
    review = lot.get("inline_review")
    require(
        review and lot["state"] in ("READY", "WAIT_RESULT") and not lot.get("inline_queue"),
        "PHASE",
        409,
    )
    require(nonempty(args["evidence"]))
    job = s["jobs"][review["job"]]
    require(lot["location"] == job["tool"] and job["state"] == "DONE", "LOCKED", 409)
    if op == "ACCEPT_INLINE":
        require(
            all(not r["failed"] or r.get("retry") for r in review["samples"].values()),
            "REMEASURE_REQUIRED",
            409,
        )
        release(s, lot, review["hold"], actor, args["evidence"])
        lot.setdefault("inline_history", []).append(lot.pop("inline_review"))
        if lot["state"] == "WAIT_RESULT" and not lot["holds"]:
            lot.update(state="DONE", port=None, lifecycle="MODULE_DONE")
    else:
        uids = args["uids"]
        require(
            isinstance(uids, list)
            and uids
            and all(
                isinstance(u, str)
                and u in review["samples"]
                and "retry" not in review["samples"][u]
                for u in uids
            )
            and len(uids) == len(set(uids)),
            "INVALID_TARGET",
        )
        lot["inline_queue"] = [
            {
                "id": review["samples"][u]["source"] + "/0",
                "uid": u,
                "job": job["id"],
                "actor": actor,
                "reason": args["evidence"],
                "requested_ms": s["ms"],
                "status": "WAITING",
                "ready_ms": s["ms"] + 1,
            }
            for u in uids
        ]
    schedule(s, s["ms"] + 1, 50, "DISPATCH", lot["id"])


def release(s, lot, key, actor, evidence):
    lot["holds"].remove(key)
    record = s["holds"][key]
    record.update(released_ms=s["ms"], released_by=actor, evidence=evidence, rev=record["rev"] + 1)


def rewash(engine, lot, args, actor):
    from heapq import heapify

    from .commands import nonempty, require

    s = engine.s
    require(
        lot.get("overdue")
        and lot["state"] in ("READY", "WAIT_MOVE")
        and not lot.get("loaded_ms")
        and len(lot["holds"]) == 1
        and nonempty(args["evidence"]),
        "PHASE",
        409,
    )
    hold = lot["holds"][0]
    require(s["holds"][hold]["code"] == "Q_TIME" and s["holds"][hold]["actor"] == "SYSTEM", "PHASE")
    cursor = lot["cursor"]
    require(lot["steps"][cursor] in ("M20.02", "M21.01"), "PHASE")
    index = cursor - (2 if lot["steps"][cursor] == "M21.01" else 1)
    original = s["jobs"][lot["jobs"][index]]
    targets = original.get("batch_uids", lot["uids"])
    require(
        original["step"] == "M20.01"
        and not original.get("rewash_of")
        and set(targets) == lot["dry"].keys(),
        "REWORK_LIMIT",
    )
    latest = {r["uid"]: r for r in lot.get("reviews", []) if r["ms"] >= original["start_ms"]}
    require(
        all(u in latest and latest[u]["decision"] == "APPROVAL_REQUIRED" for u in targets),
        "THICKNESS_REQUIRED",
        409,
    )
    require(
        not any(s["jobs"][k].get("lock") for k in lot["jobs"][index : index + 3]), "LOCKED", 409
    )
    if lot["state"] == "WAIT_MOVE":
        from . import transport

        move = s["moves"][lot["move"]]
        require(move["state"] == "WAITING" and move["prior_state"] == "READY", "IN_TRANSIT", 409)
        transport.cancel(s, move, actor, args["evidence"])
    copies = []
    for old in lot["jobs"][index:cursor]:
        source = s["jobs"][old]
        key = old + "~wash"
        require(key not in s["jobs"], "REWORK_LIMIT")
        clone = {
            k: source[k]
            for k in (
                "lot",
                "step",
                "recipe",
                "params",
                "tools",
                "eps",
                "experiment",
                "owners",
                "group_id",
                "batch_uids",
                "lot_eps",
                "model",
            )
            if k in source
        }
        # The QA disposition, not a second consumption of the original EPS, authorizes the visit.
        clone["source_eps"] = clone.pop("lot_eps", None) or clone.get("eps")
        clone.update(
            id=key,
            eps=None,
            state="PLANNED",
            rev=1,
            completed={},
            start_ms=None,
            end_ms=None,
            rewash_of=old,
            visit=source.get("visit", 1) + 1,
        )
        s["jobs"][key] = clone
        copies.append(key)
    lot["jobs"][cursor:cursor] = copies
    lot["steps"][cursor:cursor] = [s["jobs"][k]["step"] for k in copies]
    lot.setdefault("rewashes", []).append(
        {
            "actor": actor,
            "ms": s["ms"],
            "evidence": args["evidence"],
            "overdue": lot.pop("overdue"),
            "dry": lot["dry"],
            "jobs": copies,
            "remaining_nm": {uid: latest[uid]["remaining_nm"] for uid in targets},
        }
    )
    s["queue"] = [e for e in s["queue"] if not (e[3] == "Q_EXPIRE" and e[4] in lot["jobs"])]
    heapify(s["queue"])
    lot.update(dry={}, wait=None, ready_ms=s["ms"])
    lot.pop("forecast", None)
    release(s, lot, hold, actor, args["evidence"])
    schedule(s, s["ms"] + 1, 50, "DISPATCH", lot["id"])
