"""Compare published wafer cohorts. Never use unobserved physical arrays in a report."""

import csv
import io
from collections import Counter, defaultdict
from statistics import fmean

import numpy as np

from . import analysis, data, lineage, monitoring, p2
from .commands import require

FIELDS = analysis.ELECTRICAL
SOURCES = {key: step for step, metrics in data.MEASURE.items() for key in metrics}


def describe(values):
    result = analysis.die_statistics(values)
    valid = [x for x in values if isinstance(x, (int, float))]
    q = np.quantile(valid, [0, 0.25, 0.75, 1]).tolist() if valid else [None] * 4
    return dict(result, **dict(zip(("min", "q1", "q3", "max"), q)))


def correlation(points):
    if len(points) < 3:
        return None
    x, y = np.array(points).T
    if not np.ptp(x) or not np.ptp(y):
        return None
    return float(np.corrcoef(x, y)[0, 1])


def visits(s, lot, uid, ms):
    for name in lineage.genealogy(s, lot, uid):
        for key in s["lots"][name]["jobs"]:
            j = s["jobs"][key]
            if uid in j["completed"] and j["completed"][uid] <= ms:
                yield j


def report(db, s, m, q, ms, *, collect=None):
    step = q.get("step", "M21.01")
    metric = q.get("metric", "ion_uA")
    require(
        step in m.steps
        and metric in FIELDS
        and q.keys() <= {"step", "metric", "lot", "uid", "experiment", "as_of", "control"},
        "FIELD",
    )
    wanted = q.get("experiment")
    por = m.steps[step]["recipe"]
    by_uid = defaultdict(list)
    for p in s["publications"]:
        if p["published_ms"] <= ms:
            by_uid[p["uid"]].append(p)
    selected = []
    control = []
    for uid, pubs in by_uid.items():
        if q.get("uid", uid) != uid:
            continue
        test = next(
            (p for p in pubs if p["step"] == "M23.01" and q.get("lot", p["lot"]) == p["lot"]), None
        )
        if not test:
            continue
        path = list(visits(s, s["lots"][test["lot"]], uid, test["measured_ms"]))
        source = next((j for j in reversed(path) if j["step"] == step), None)
        if not source:
            continue
        job = s["jobs"][test["job"]]
        require(
            test["step"] == job["step"]
            and test["lot"] == job["lot"]
            and uid in job["completed"]
            and test["recipe"] == job["recipe"]
            and test["tool"] == job["tool"]
            and test["eps"] == job.get("started_eps", job["eps"]),
            "SOURCE_MISMATCH",
            409,
        )
        member = not wanted or p2.linked(s, test, wanted, ms)
        if not member and (q.get("control") != "include" or source["recipe"] != por):
            continue
        group = selected if member else control
        group.append((test, path, source, member))
    lots = {p["lot"] for p, *_ in selected}
    selected.extend(item for item in control if item[0]["lot"] in lots)
    groups = defaultdict(list)
    grid = defaultdict(lambda: defaultdict(list))
    reasons = defaultdict(Counter)
    values = defaultdict(list)
    wafers = []
    profiles = defaultdict(set)
    for test, path, source, member in selected:
        uid = test["uid"]
        label = source["recipe"]
        actual = {j["step"]: j["recipe"] for j in path}
        for k, v in actual.items():
            profiles[k].add(v)
        deviations = [
            j["step"] + "=" + j["recipe"]
            for j in path
            if j["step"] != step and j["recipe"] != m.steps[j["step"]]["recipe"]
        ]
        row = {
            "lot": test["lot"],
            "uid": uid,
            "recipe": label,
            "role": "대상" if member else "동일 Lot POR",
            "experiments": ", ".join(test.get("experiments", [])),
            "job": source["id"],
            "tool": source["tool"],
            "parameters": data.encode(source["params"]),
            "eps": ", ".join(source.get("lot_eps", {}).get(uid, [])) or source.get("eps"),
            "other": " / ".join(deviations),
            "sample": test["id"],
        }
        for p in by_uid[uid]:
            if p["step"] not in data.MEASURE or p["measured_ms"] > test["measured_ms"]:
                continue
            reads = defaultdict(list)
            for point in monitoring.measurements(db, s, p, ms):
                if "open_review" in point:
                    row.update(
                        open_review=point["open_review"], bridge_review=point["bridge_review"]
                    )
                if point.get("quality") == "OK" and isinstance(point["value"], (float, int)):
                    reads[point["metric"]].append(point["value"])
            row.update({k: fmean(vs) for k, vs in reads.items()})
        dies = monitoring.measurements(db, s, test, ms)
        raw = defaultdict(list)
        counts = Counter()
        for d in dies:
            counts[d["bin"]] += 1
            if d["bin"] == "HOLD":
                continue
            reasons[label].update(d["reasons"])
            for field in FIELDS:
                raw[field].append(d[field])
            v = d[metric]
            if collect is None and isinstance(v, (int, float)):
                grid[label][d["die_x"], d["die_y"]].append(v)
                values[label].append(v)
        for field in FIELDS:
            summary = analysis.die_statistics(raw[field])
            row[field] = summary["mean"]
            row[field + "_lt"] = summary["below_limit"]
        valid = counts["PASS"] + counts["FAIL"]
        row.update(
            valid=valid,
            passed=counts["PASS"],
            held=counts["HOLD"],
            yield_pct=100 * counts["PASS"] / valid if valid else None,
        )
        if collect is not None:
            collect(row, test, path, dies)
            continue
        groups[label].append(row)
        wafers.append(row)
    if collect is not None:
        return
    output = []
    maps = {}
    for label, items in sorted(groups.items(), key=lambda pair: (pair[0] != por, pair[0])):
        passed = sum(w["passed"] for w in items)
        valid = sum(w["valid"] for w in items)
        desc = describe([w[metric] for w in items])
        nums = values[label]
        hist = []
        if nums:
            freq, bins = np.histogram(nums, bins=12 if min(nums) != max(nums) else 1)
            hist = [
                {"lo": float(bins[i]), "hi": float(bins[i + 1]), "n": int(n)}
                for i, n in enumerate(freq)
            ]
        output.append(
            dict(
                recipe=label,
                wafers=len(items),
                valid=valid,
                passed=passed,
                yield_pct=100 * passed / valid if valid else None,
                reasons=dict(reasons[label]),
                stats=desc,
                histogram=hist,
                die_stats=describe(nums),
                **{k: analysis.die_statistics([w[k] for w in items])["mean"] for k in FIELDS},
                censored=sum(w[metric + "_lt"] for w in items),
            )
        )
        maps[label] = [fmean(grid[label][xy]) if grid[label][xy] else None for xy in m.grid]
    correlations = []
    for x, visit in SOURCES.items():
        pairs = [(w[x], w[metric]) for w in wafers if x in w and w[metric] is not None]
        if pairs:
            correlations.append(
                {
                    "step": visit,
                    "metric": x,
                    "unit": data.MEASURE[visit][x],
                    "n": len(pairs),
                    "r": correlation(pairs),
                }
            )
    return {
        "run": s["id"],
        "base_model": s["model"],
        "model": s.get("rms",{}).get("model") or s.get("response", s["model"]),
        "run_rev": s["rev"],
        "settings": s.get("settings", {}),
        "master": s["master_rev"],
        "seed": s["seed"],
        "as_of": ms,
        "step": step,
        "metric": metric,
        "por": por,
        "groups": output,
        "wafers": wafers,
        "grid": m.grid,
        "maps": maps,
        "correlations": correlations,
        "filters": q,
        "confounds": sorted(k for k, vs in profiles.items() if k != step and len(vs) > 1),
    }


def compare(a, b):
    return a - b if a is not None and b is not None else None


def sheets(r, ref):
    headers = ["recipe", "wafers", "valid", "passed", "yield_pct", *FIELDS, "censored"]
    groups = []
    base = next(g for g in r["groups"] if g["recipe"] == ref)
    for g in r["groups"]:
        groups.append(
            {
                **{k: g[k] for k in headers},
                **g["stats"],
                "delta": compare(g["stats"]["mean"], base["stats"]["mean"]),
                "delta_yield_pp": compare(g["yield_pct"], base["yield_pct"]),
                "reasons": data.encode(g["reasons"]),
            }
        )
    metadata = [
        {"field": k, "value": data.encode(v) if isinstance(v, (dict, list)) else v}
        for k, v in r.items()
        if k not in ("groups", "wafers", "grid", "maps", "correlations")
    ]
    metadata.extend(
        [
            {"field": "REF", "value": ref},
            {
                "field": "통계",
                "value": "Wafer 평균에 동일 가중치. HOLD와 검출한계 미만 수치는 평균에서 제외. 수율은 유효 Die 기준.",
            },
        ]
    )
    maps = []
    for i, (x, y) in enumerate(r["grid"]):
        row = {"die_x": x, "die_y": y}
        for key, values in r["maps"].items():
            row[key] = values[i]
            row["Δ " + key] = compare(values[i], r["maps"][ref][i])
        maps.append(row)
    return {
        "조건 비교": groups,
        "Wafer": r["wafers"],
        "물성 상관": r["correlations"],
        "Die 맵": maps,
        "분포": [dict(recipe=g["recipe"], **h) for g in r["groups"] for h in g["histogram"]],
        "분석 기준": metadata,
    }


def export(r, ref, fmt):
    require(ref in r["maps"], "INVALID_TARGET")
    if fmt == "csv":
        buf = io.StringIO()
        writer = csv.writer(buf)
        cols = list(dict.fromkeys(k for row in r["wafers"] for k in row))
        writer.writerow(cols)
        for row in r["wafers"]:
            writer.writerow(
                [
                    ("'" + v if isinstance(v, str) and v.startswith(("=", "+", "-", "@")) else v)
                    for v in (row.get(k) for k in cols)
                ]
            )
        return buf.getvalue().encode("utf-8-sig")
    return workbook(sheets(r, ref))


def workbook(tables):
    import xlsxwriter

    buf = io.BytesIO()
    with xlsxwriter.Workbook(
        buf, {"in_memory": True, "strings_to_formulas": False, "strings_to_urls": False}
    ) as book:
        heading = book.add_format({"bold": True, "bg_color": "#134D63", "font_color": "white"})
        decimal = book.add_format({"num_format": "0.00000"})
        for name, items in tables.items():
            sheet = book.add_worksheet(name)
            if not items:
                sheet.write(0, 0, "공개된 유효 수치 없음")
                continue
            cols = list(dict.fromkeys(k for row in items for k in row))
            sheet.write_row(0, 0, cols, heading)
            sheet.freeze_panes(1, 1)
            sheet.autofilter(0, 0, len(items), len(cols) - 1)
            for col, key in enumerate(cols):
                sheet.set_column(
                    col,
                    col,
                    min(
                        70,
                        max(15, len(key) + 3, max(len(str(row.get(key, ""))) + 2 for row in items)),
                    ),
                )
                for i, row in enumerate(items, 1):
                    v = row.get(key)
                    sheet.write(i, col, v, decimal if isinstance(v, float) else None)
    return buf.getvalue()
