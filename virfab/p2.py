"""Dynamic M15 single-module experiment. The F07 streams are independent of F08."""

import hashlib
import json
from collections import defaultdict
from math import sqrt
from statistics import fmean

import numpy as np

from .analysis import group_means
from .physics import DomainError, etch

MODEL = "F07-UID@1"
SITES = [
    (0, 0),
    (6, 0),
    (-6, 0),
    (0, 6),
    (0, -6),
    (12, 0),
    (-12, 0),
    (0, 12),
    (0, -12),
    (9, 9),
    (-9, 9),
    (-9, -9),
    (9, -9),
]
RETRY_DELAY = 1_200_000
READ_MS = 45_000


def rng(seed, kind, key):
    digest = hashlib.sha256(json.dumps([MODEL, seed, kind, key]).encode()).digest()
    return np.random.default_rng(int.from_bytes(digest[:16], "big"))


def stack(model, seed, lot, uid, fw):
    l1, l2, l3 = rng(seed, "lot", lot["id"]).standard_normal(3)
    w1, w2, w3, w4 = rng(seed, "wafer", uid).standard_normal(4)
    d1, d2, d3, d4 = rng(seed, "die", uid).standard_normal((4, len(model.grid)))
    prior = 1 if fw == "FW-01" else -1
    unit = 1 if lot["uids"].index(uid) % 2 == 0 else -1
    f, e = model.f, model.e
    return {
        "Al": 1000
        + 8 * prior
        + 2 * unit
        + 3.8 * l1
        + 3 * w1
        + 20 * f
        + 7 * model.x
        + 9 * e
        + 2.2 * d1,
        "TiN": 80 + 0.9 * l1 + 0.7 * w2 + 4 * f + 0.7 * d2,
        "Ti": 25 + 0.35 * l1 + 0.3 * w2 + 1.4 * f + 0.28 * d3,
        "baseline": 1
        + 0.0028 * l2
        + 0.002 * w3
        - 0.017 * f
        - 0.006 * model.y
        - 0.012 * e
        + 0.002 * d4,
        "bias": 0.12 + 0.08 * l3 + 0.045 * w4,
    }


def process(physical, age, select):
    if not 0 <= age < 127:
        raise DomainError("PM_REQUIRED")
    rate = physical["baseline"] + 0.00060 * (age - 88) - 0.007 * np.exp(-age / 4)
    clear, loss = etch(physical["Al"], physical["TiN"], physical["Ti"], rate, select)
    return {"clear": clear, "loss": loss}


def measure(model, seed, physical, uid, failed=False, retry=False):
    rows = []
    for index, (x, y) in enumerate(SITES, 1):
        for repeat in (1, 2):
            if retry and (index, repeat) != (6, 2):
                continue
            attempt = 3 if retry else repeat
            missing = failed and (index, attempt) == (6, 2)
            value = None
            if not missing:
                z = rng(seed, "reading", [uid, index, attempt]).standard_normal()
                value = round(
                    float(physical["loss"][model.grid.index((x, y))] + physical["bias"] + 0.18 * z),
                    3,
                )
            rows.append(
                {
                    "site": f"S{index:02}",
                    "x_mm": x * 10,
                    "y_mm": y * 10,
                    "repeat_id": repeat,
                    "attempt": attempt,
                    "metric": "loss_obs",
                    "unit": "nm",
                    "value": value,
                    "quality": "FAILED" if missing else "OK",
                    "reason": "READ_ERROR" if missing else None,
                }
            )
    if not retry:
        review = bool(np.any(physical["clear"] > 122))
        rows.append(
            {
                "metric": "RESIDUE",
                "unit": "enum",
                "quality": "MODEL_SCREEN",
                "value": "REVIEW" if review else "UNKNOWN",
                "reason": "CLEAR_TIME" if review else "NO_INSPECTION",
            }
        )
    return rows


def observation_id(sample, index):
    return "O" + hashlib.sha256(f"{sample}/{index}".encode()).hexdigest()[:32]


def revised(lot, row, ms):
    """Keep the physical read immutable. Select its last approved version at the cutoff."""
    row = dict(row, rev=1, version=row["obs_id"] + "@1")
    history = []
    for edit in lot.get("corrections", {}).get(row["obs_id"], []):
        if edit["ms"] <= ms:
            history.append(
                {k: row.get(k) for k in ("rev", "value", "reason", "source", "ms", "actor")}
            )
            row.update(edit, quality="QA", reason=edit["reason"])
    if history:
        row["revisions"] = history
    return row


def linked(state, pub, key, ms):
    exp = state["experiments"].get(key)
    if not exp:
        return False
    if "read_samples" in exp:
        return exp["linked_ms"] <= ms and pub["id"] in exp["read_samples"]
    return key in pub.get("experiments", [pub["experiment"]])


def published(db, state, ms, experiment=None):
    for pub in state["publications"]:
        if (
            pub["model"] != MODEL
            or pub["published_ms"] > ms
            or (experiment and not linked(state, pub, experiment, ms))
        ):
            continue
        lot = state["lots"][pub["lot"]]
        raw = db.execute(
            "SELECT data FROM samples WHERE run=? AND id=? AND published<=?",
            (state["id"], pub["id"], ms),
        ).fetchone()
        for row in json.loads(raw[0]):
            yield {**pub, **revised(lot, row, ms)}


def compare(db, state, exp, ms):
    expected = {
        r.get("destination", {}).get("id", r["lot"]): len(r["target"]) * 26
        for r in exp["rows"]
        if not r.get("spare")
    }
    if exp.get("lot_scope"):
        expected = {exp["lots"][0]: sum(len(r["target"]) for r in exp["rows"]) * 26}
    valid = {}
    residue = {}
    failed = []
    attempts = 0
    for row in published(db, state, ms, exp["id"]):
        if row["metric"] == "RESIDUE":
            residue[row["uid"]] = row["value"]
            continue
        attempts += 1
        key = row["uid"], row["site"], row["repeat_id"]
        if row["quality"] == "FAILED":
            failed.append(row)
        else:
            valid[key] = dict(row, status="OK", value_nm=row["value"])
    readings = list(valid.values())
    by_lot = group_means(readings, ["lot", "uid", "site"])
    lots = []
    for key, count in expected.items():
        lot = state["lots"][key]
        if exp.get("lot_scope"):
            for right in exp["rights"]:
                eps = state["eps"][right]
                batch = [r for r in readings if r["uid"] in eps["slot_map"]]
                lots.append(
                    {
                        "lot": key,
                        "arm": "REF" if float(eps["params"]["select"]) == 1 else "EXP",
                        "prior": lot["snapshot"]["prior"],
                        "recipe": eps["recipe"],
                        "eps": right,
                        "expected": 26 * len(eps["slot_map"]),
                        "valid": len(batch),
                        "mean_nm": group_means(batch, ["lot", "uid", "site"]).get(key),
                    }
                )
            continue
        job = state["jobs"][key + "/M15.05"]
        lots.append(
            {
                "lot": key,
                "arm": job["arm"],
                "prior": lot["snapshot"]["prior"],
                "recipe": job["recipe"],
                "eps": job["eps"],
                "expected": count,
                "valid": sum(r["lot"] == key for r in readings),
                "mean_nm": by_lot.get(key),
            }
        )

    def stats(prior=None):
        pool = [r for r in readings if not prior or r["prior"] == prior]
        means = group_means(pool, ["arm", "lot", "uid", "site"])
        return {
            "prior": prior or "ALL",
            "ref_nm": means.get("REF"),
            "exp_nm": means.get("EXP"),
            "delta_nm": means["EXP"] - means["REF"] if len(means) == 2 else None,
            "valid": len(pool),
            "expected": sum(l["expected"] for l in lots if not prior or l["prior"] == prior),
        }

    paired = defaultdict(list)
    for r in readings:
        paired[r["uid"], r["site"]].append(r["value"])
    squares = [(v[0] - v[1]) ** 2 for v in paired.values() if len(v) == 2]
    needed = sum(expected.values())
    unresolved = [
        {"obs_id": r["obs_id"], "sample": r["id"], "uid": r["uid"], "site": r["site"]}
        for r in failed
        if (r["uid"], r["site"], r["repeat_id"]) not in valid
    ]
    inspected = sum(value == "CLEAR" for value in residue.values())
    status = "RESIDUE_REQUIRED"
    if "REVIEW" in residue.values():
        status = "RESIDUE_REVIEW"
    elif inspected == needed // 26:
        status = "INSPECTED"
    return {
        "as_of_ms": ms,
        "experiment": exp["id"],
        "lots": lots,
        "groups": [stats(), stats("FW-01"), stats("FW-02")],
        "valid": len(valid),
        "attempts": attempts,
        "failed": len(failed),
        "unresolved": unresolved,
        "expected": needed,
        "repeat_sd_nm": sqrt(fmean(squares) / 2) if squares else None,
        "pairs": len(squares),
        "residue": status,
        "inspected": inspected,
    }
