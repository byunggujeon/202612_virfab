from collections import defaultdict
from math import atan2, degrees, dist
from statistics import fmean


def group_means(rows, keys):
    """Collapse from repeats up through each level, preserving equal parent weights."""
    values = defaultdict(list)
    for row in rows:
        if row["status"] == "OK":
            values[tuple(row[k] for k in keys)].append(float(row["value_nm"]))
    for _ in range(len(keys) - 1):
        parents = defaultdict(list)
        for key, items in values.items():
            parents[key[:-1]].append(fmean(items))
        values = parents
    return {key[0]: fmean(v) for key, v in values.items()}


def paired_ss(rows, pairs, membership):
    before = {}
    after = defaultdict(dict)
    gases_used = {}
    for row in rows:
        if row["stage"] not in ("M18", "M21") or row["status"] != "OK":
            continue
        uid = row["uid"]
        point = row["die_x"], row["die_y"]
        ss = float(row["ss_mVdec"])
        if row["stage"] == "M18":
            before[uid, point] = ss
        else:
            gases_used[uid] = row["gas"]
            after[uid][point] = ss
    effects, common = [], []
    for pair in pairs:
        groups = defaultdict(dict)
        for uid, sites in after.items():
            assignment = membership[uid]
            if assignment["run"] not in pair:
                continue
            key = assignment["arm"], assignment["boat_slot"]
            groups[key][gases_used[uid]] = {
                p: v - before[uid, p] for p, v in sites.items() if (uid, p) in before
            }
        differences = []
        count = 0
        for gases in groups.values():
            if set(gases) != {"FGA", "N2"}:
                continue
            common_points = gases["FGA"].keys() & gases["N2"].keys()
            if common_points:
                differences.append(fmean(gases["FGA"][p] - gases["N2"][p] for p in common_points))
                count += len(common_points)
        if len(differences) == 4:
            effects.append(fmean(differences))
            common.append(count)
    return common, fmean(effects) if effects else None


def classify_inspection(signals):
    locations = defaultdict(list)
    for row in signals:
        locations[row["stage"]].append(
            ((float(row["x_mm"]), float(row["y_mm"])), row["signal_class"])
        )
    for point, kind in locations["M19"]:
        matches = sum(dist(point, xy) <= 0.003 for xy, _ in locations["M17"])
        if matches:
            yield "existing" if matches == 1 else "review"
        elif kind == "LINEAR" and any(dist(point, xy) <= 0.003 for xy, _ in locations["M18"]):
            yield "touch"
        elif 18 <= degrees(atan2(point[1], point[0])) < 54:
            yield "uncovered"
        else:
            yield "new"


ELECTRICAL = ("ion_uA", "vth_V", "ss_mVdec", "ioff_pA", "ig_pA")


def die_statistics(rows):
    import numpy as np

    values = np.fromiter((row for row in rows if isinstance(row, (int, float))), dtype=float)
    censored = sum(row == "LT_0.50" for row in rows)
    n = len(values)
    q = np.quantile(values, [0.05, 0.50, 0.95]).tolist() if n else [None] * 3
    return {
        "n": n,
        "below_limit": censored,
        "missing": len(rows) - censored - n,
        "mean": float(values.mean()) if n else None,
        "sd": float(values.std(ddof=1)) if n >= 2 else None,
        "p05": q[0],
        "median": q[1],
        "p95": q[2],
    }


def yield_report(db, state, pubs, ms, group, step, metric):
    """Compare published die results using actual upstream execution, including parent lots."""
    import json
    from collections import Counter

    from .data import summary
    from .lineage import genealogy

    groups = defaultdict(list)
    for p in pubs:
        if p["step"] != "M23.01":
            continue
        if group in ("lot", "uid"):
            label = p[group]
        else:
            path = genealogy(state, state["lots"][p["lot"]], p["uid"])
            visit = next(
                (
                    state["jobs"][key]
                    for lot in reversed(path)
                    for key in reversed(state["lots"][lot]["jobs"])
                    if state["jobs"][key]["step"] == step
                    and p["uid"] in state["jobs"][key]["completed"]
                ),
                None,
            )
            label = visit.get(group) if visit else None
            if visit and group == "eps" and p["uid"] in visit.get("lot_eps", {}):
                label = ", ".join(visit["lot_eps"][p["uid"]])
        groups[label].append(p)
    output = []
    for label, samples in groups.items():
        reasons = Counter()
        # Keep only the selected metric for the current group.
        measurements = []
        for p in samples:
            raw = db.execute(
                "SELECT data FROM samples WHERE run=? AND id=? AND published<=?",
                (state["id"], p["id"], ms),
            ).fetchone()
            for row in json.loads(raw[0]):
                reasons.update(row["reasons"])
                measurements.append(row[metric])
        output.append(
            dict(
                group=label,
                wafers=len(samples),
                reasons=reasons,
                samples=[p["id"] for p in samples],
                **summary(samples),
                **die_statistics(measurements),
            )
        )
    return {
        "items": output,
        "as_of_ms": ms,
        "group_by": group,
        "source_step": step,
        "metric": metric,
    }
