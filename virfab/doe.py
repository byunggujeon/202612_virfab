"""Balanced full-factorial assignments. A preview never reserves or issues work."""

from itertools import product
from math import prod
from random import Random

from . import issuance, lot_trials, p2
from .commands import identifier, integer, require


def preview(s, master, q):
    require(set(q) == {"lot", "factors", "seed", "repeats", "shuffle", "start"})
    spec = q["lot"]
    require(isinstance(spec, dict))
    lot = None
    if "id" in spec:
        require(
            set(spec) == {"id", "slot_rev"}
            and identifier(spec["id"])
            and integer(spec["slot_rev"])
        )
        lot = s["lots"].get(spec["id"])
        require(lot and lot["slot_rev"] == spec["slot_rev"], "STALE", 409)
        route = lot_trials.base_steps(lot)
        prior = (lot.get("snapshot") or {}).get("model_rev") == p2.MODEL
        slots = lot["slot_map"]
    else:
        require(
            set(spec) == {"qty", "profile", "prior"}
            and integer(spec["qty"], 1)
            and spec["qty"] <= 25
            and identifier(spec["profile"])
            and spec["profile"] in master.flows
            and type(spec["prior"]) is bool
            and (not spec["prior"] or spec["profile"] == "M15")
        )
        route = master.flows[spec["profile"]]
        prior = spec["prior"]
        slots = {f"W{i:02}": i for i in range(1, spec["qty"] + 1)}
    require(not prior or "rms" not in s, "P2_REQUIRED")
    factors = q["factors"]
    require(
        isinstance(factors, dict)
        and 1 <= len(factors) <= 4
        and integer(q["seed"])
        and integer(q["start"], 1)
        and q["start"] <= 25
        and integer(q["repeats"], 1)
        and q["repeats"] <= 25
        and type(q["shuffle"]) is bool
    )
    for step, levels in factors.items():
        require(
            step in master.steps
            and route.count(step) == 1
            and isinstance(levels, list)
            and 2 <= len(levels) <= 6
            and all(
                identifier(k) and issuance.valid_recipe(master, step, k) for k in levels
            )
            and len(set(levels)) == len(levels),
            "DOE_LEVELS",
        )
        if prior:
            require(
                step == "M15.05" and set(levels) == {"R-M15.05@1", "M15.SELECT@1"},
                "P2_REQUIRED",
            )
    available = [u for u in sorted(slots, key=slots.get) if slots[u] >= q["start"]]
    size = prod(map(len, factors.values()))
    need = size * q["repeats"]
    require(need <= len(available), "DOE_CAPACITY", need=need, available=len(available))
    steps = sorted(factors, key=route.index)
    combinations = list(enumerate(product(*(factors[k] for k in steps)), 1))
    rng = Random(q["seed"])
    assignments = []
    for block in range(1, q["repeats"] + 1):
        order = combinations.copy()
        if q["shuffle"]:
            rng.shuffle(order)
        for number, levels in order:
            uid = available[len(assignments)]
            assignments.append(
                {
                    "uid": uid,
                    "slot": slots[uid],
                    "block": block,
                    "combination": number,
                    "recipes": dict(zip(steps, levels)),
                }
            )
    rows = []
    for step in steps:
        for level in factors[step]:
            chosen = {r["uid"] for r in assignments if r["recipes"][step] == level}
            rows.append(
                {
                    "step": step,
                    "recipe": level,
                    "target": [
                        u for u in (lot["uids"] if lot else slots) if u in chosen
                    ],
                }
            )
    if lot:
        lot_trials.check(
            s,
            lot,
            {
                "id": None,
                "slots": slots,
                "slot_rev": lot["slot_rev"],
                "gates": {lot_trials.gate(lot, k) for k in steps},
                "rows": rows,
            },
        )
    return {
        "steps": steps,
        "combinations": size,
        "assignments": assignments,
        "rows": rows,
        "remaining": len(slots) - need,
    }
