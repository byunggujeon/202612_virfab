"""Published inline metrology, with one statistical observation per wafer visit."""

import csv
import io
from collections import Counter, defaultdict
from itertools import pairwise
from math import isfinite
from statistics import fmean, stdev

import numpy as np

from . import data, monitoring, p2, quality, study, utilization
from .commands import identifier, integer, require

REV = "INLINE@1"
SOURCES = {
    "M03.19": "M03.15",
    "M05.03": "M05.02",
    "M06.02": "M06.01",
    "M07.09": "M07.06",
    "M10.02": "M10.01",
    "M11.02": "M11.01",
    "M12.02": "M12.01",
    "M14.02": "M14.01",
    "M15.08": "M15.05",
    "M16.02": "M16.01",
    "M18.01": "M17.05",
    "M21.02": "M21.01",
}
CATALOG = {
    step: {
        "source": SOURCES[step],
        "metrics": {**fields, **({"RESIDUE": "enum"} if step == "M15.08" else {})},
    }
    for step, fields in data.MEASURE.items()
}
DIMENSIONS = (
    "tool",
    "chamber",
    "recipe",
    "source_tool",
    "source_chamber",
    "source_recipe",
    "model",
)
LIMITS = ("lsl", "target", "usl", "lcl", "cl", "ucl")


def validate(master, filters, ms):
    require(
        isinstance(filters, dict)
        and filters.keys()
        <= {
            "step",
            "metric",
            "source",
            "lots",
            "uid",
            "experiment",
            "start",
            "end",
            "last_hours",
            *DIMENSIONS,
            *LIMITS,
        },
        "FIELD",
    )
    f = dict(filters)
    if "last_hours" in f:
        hours = f.pop("last_hours")
        require(
            type(hours) is int and hours in (8, 24, 72) and not {"start", "end"} & f.keys(),
            "INVALID_WINDOW",
        )
        f.update(start=max(0, ms - hours * 3600000), end=ms)
    step = f.get("step")
    require(isinstance(step, str) and step in CATALOG, "FIELD")
    require(isinstance(f.get("metric"), str) and f["metric"] in CATALOG[step]["metrics"], "FIELD")
    f.setdefault("source", SOURCES[step])
    require(
        isinstance(f["source"], str) and f["source"] in master.steps and f["source"] != step,
        "FIELD",
    )
    lots = f.get("lots", [])
    require(isinstance(lots, list) and all(identifier(k) for k in lots), "FIELD")
    for key in ("uid", "experiment", *DIMENSIONS):
        if key in f:
            require(isinstance(f[key], str) and 0 < len(f[key]) <= 512, "FIELD")
    require(
        integer(f.get("start", 0))
        and integer(f.get("end", ms))
        and f.get("start", 0) <= f.get("end", ms),
        "INVALID_WINDOW",
    )
    for k in LIMITS:
        if k in f:
            v = f[k]
            require(
                f["metric"] != "RESIDUE"
                and type(v) in (int, float)
                and abs(v) <= 1e15
                and isfinite(v),
                "INVALID_LIMIT",
            )
    spec = [f[k] for k in ("lsl", "target", "usl") if k in f]
    require(all(a < b for a, b in pairwise(spec)), "INVALID_LIMIT")
    if any(k in f for k in ("lcl", "cl", "ucl")):
        require("lcl" in f and "ucl" in f, "INVALID_LIMIT")
        f.setdefault("cl", (f["lcl"] + f["ucl"]) / 2)
        require(f["lcl"] < f["cl"] < f["ucl"], "INVALID_LIMIT")
    return f


def stats(values):
    xs = [x for x in values if x is not None]
    quartiles = np.quantile(xs, [0, 0.25, 0.5, 0.75, 1]).tolist() if xs else [None] * 5
    return dict(
        n=len(xs),
        mean=fmean(xs) if xs else None,
        sd=stdev(xs) if len(xs) > 1 else None,
        **dict(zip(("min", "q1", "median", "q3", "max"), quartiles)),
        span=max(xs) - min(xs) if xs else None,
    )


def site_means(raw):
    # Later successful retries fill the original (site, repeat) slot.
    current = {}
    for row in raw:
        k = (row.get("x_mm"), row.get("y_mm"), row.get("repeat_id", 1))
        if row["quality"] != "FAILED" or k not in current:
            current[k] = row
    sites = defaultdict(list)
    excluded = 0
    for (x, y, _), row in current.items():
        nums = sites[x, y]
        v = row["value"]
        if type(v) in (int, float) and isfinite(v) and row["quality"] != "FAILED":
            nums.append(v)
        else:
            excluded += 1
    points = [
        {"x": x, "y": y, "v": fmean(vals) if vals else None, "n": len(vals)}
        for (x, y), vals in sites.items()
    ]
    return points, excluded, len(current) - excluded


def point_stats(raw):
    points, excluded, valid = site_means(raw)
    summary = stats([p["v"] for p in points])
    center = next((p["v"] for p in points if p["x"] == p["y"] == 0), None)
    outer = [p["v"] for p in points if p["v"] is not None and p["x"] ** 2 + p["y"] ** 2 >= 120**2]
    edge = fmean(outer) if outer else None
    nu = (
        50 * summary["span"] / abs(summary["mean"])
        if summary["n"] >= 2 and summary["mean"]
        else None
    )
    return dict(
        summary,
        points=points,
        center=center,
        edge=edge,
        delta=edge - center if edge is not None and center is not None else None,
        nu=nu,
        excluded=excluded,
        valid=valid,
    )


def machine(master, s, job, uid, ms, cache):
    if not job:
        return {}
    key = job["id"]
    if key not in cache:
        units = defaultdict(list)
        for unit, _, a, b, target, process in utilization.spans(master, job, ms):
            if process and a < b and unit not in units[target]:
                units[target].append(unit)
        cache[key] = units
    units = cache[key]
    chambers = list(dict.fromkeys(units.get(None, []) + units.get(uid, [])))
    tool = job["tool"]
    pm = sorted(b for _, b in s["equipment"][tool]["pm"] if b <= job["start_ms"])
    return {
        "tool": tool,
        "recipe": job["recipe"],
        **({"condition_hash":job["condition_hash"],"effective_parameters":job["params"]} if "condition_hash" in job else {}),
        "job": key,
        "chamber": " → ".join(chambers) or None,
        "basis": "PVD 이력" if "cluster" in job else "시간 모델",
        "age": job.get("age"),
        "offset_pct": job.get("wafer_offsets", {}).get(uid),
        "excursion": job.get("tool_effect", {}).get("event"),
        "pm": len(pm),
        "last_pm": pm[-1] if pm else None,
        "start_ms": job["start_ms"],
        "completed_ms": job["completed"][uid],
    }


def collect(db, s, master, f, ms):
    pool = defaultdict(list)
    lots = set(f.get("lots", []))
    for pub in s["publications"]:
        if pub["step"] == f["step"] and pub["published_ms"] <= ms:
            # retry_of identifies a failed reading, not a sample. A re-read
            # reuses the original job and UID. Rework has a new job.
            pool[pub["job"], pub["uid"]].append(pub)
    cache = {}
    options = {k: set() for k in DIMENSIONS}
    rows = []
    for samples in pool.values():
        pub = samples[0]
        uid, lot, t = pub["uid"], pub["lot"], pub["measured_ms"]
        if (
            lots
            and lot not in lots
            or f.get("uid", uid) != uid
            or not f.get("start", 0) <= t <= f.get("end", ms)
            or ("experiment" in f and not p2.linked(s, pub, f["experiment"], ms))
        ):
            continue
        job = s["jobs"][pub["job"]]
        require(
            "retry_of" not in pub
            and job["lot"] == lot
            and job["step"] == pub["step"]
            and job["recipe"] == pub["recipe"]
            and job["tool"] == pub["tool"]
            and job.get("started_eps", job["eps"]) == pub["eps"]
            and job["completed"].get(uid) == t,
            "SOURCE_MISMATCH",
            409,
        )
        source = None
        for j in study.visits(s, s["lots"][lot], uid, job["start_ms"]):
            if j["step"] == f["source"]:
                source = j
        row = machine(master, s, job, uid, ms, cache)
        src = machine(master, s, source, uid, ms, cache)
        row.update({"source_" + key: value for key, value in src.items()})
        row.update(
            lot=lot,
            uid=uid,
            sample=pub["id"],
            measured_ms=t,
            published_ms=pub["published_ms"],
            model=pub["response"] if "rms" in s else pub["model"],
            visit=pub.get("visit", 1),
            experiments=pub.get("experiments", []),
        )
        for k in DIMENSIONS:
            if row.get(k):
                options[k].add(row[k])
        if any(k in f and f[k] != row.get(k) for k in DIMENSIONS):
            continue
        raw = []
        originals = set()
        for sample in samples:
            if "retry_of" in sample:
                require(sample["retry_of"] in originals, "SOURCE_MISMATCH", 409)
            for reading in monitoring.measurements(db, s, sample, ms):
                if sample is pub:
                    originals.add(reading["obs_id"])
                if reading["metric"] != f["metric"]:
                    continue
                if pub["model"] == p2.MODEL:
                    reading = p2.revised(s["lots"][lot], reading, ms)
                raw.append(
                    {
                        **reading,
                        "sample": sample["id"],
                        "measured_ms": sample["measured_ms"],
                        "published_ms": sample["published_ms"],
                    }
                )
        if not raw:
            continue
        row["raw"] = raw
        if f["metric"] == "RESIDUE":
            row.update(result=raw[-1]["value"], mean=None, points=[], excluded=0, valid=0)
        else:
            row.update(point_stats(raw))
        rows.append(row)
    rows.sort(key=lambda r: (r["measured_ms"], r["uid"], r["sample"]))
    return rows, {k: sorted(v) for k, v in options.items()}


def spc(rows, f):
    complete = [
        {
            "uid": r["uid"],
            "measured_ms": r["measured_ms"],
            "value": r["mean"] if not r["excluded"] else None,
        }
        for r in rows
    ]
    chart = quality.control(complete)
    if "cl" in f:
        chart.update(center=f["cl"], lcl=f["lcl"], ucl=f["ucl"])
    xs = []
    for i, (r, p) in enumerate(zip(rows, chart["points"])):
        x = p["value"]
        alerts = []
        if x is None:
            xs = []
        else:
            xs.append(x)
            if x < f.get("lsl", -float("inf")) or x > f.get("usl", float("inf")):
                alerts.append("규격 이탈")
            if chart["lcl"] is not None and not chart["lcl"] <= x <= chart["ucl"]:
                alerts.append("관리한계 이탈")
            if p["mr"] is not None and chart["mr_ucl"] is not None and p["mr"] > chart["mr_ucl"]:
                alerts.append("MR 이탈")
            if len(xs) >= 6:
                if all(a < b for a, b in pairwise(xs[-6:])):
                    alerts.append("6점 상승")
                if all(a > b for a, b in pairwise(xs[-6:])):
                    alerts.append("6점 하락")
            if len(xs) >= 8 and (min(xs[-8:]) > chart["center"] or max(xs[-8:]) < chart["center"]):
                alerts.append("중심선 한쪽 8점")
        r.update(alerts=alerts, mr=p["mr"], order=i + 1)
    valid = [p["value"] for p in chart.pop("points") if p["value"] is not None]
    chart["alerts"] = sum(bool(r["alerts"]) for r in rows)
    chart["capability"] = quality.limit_indices(
        valid, f.get("lsl"), f.get("usl"), len(rows) - len(valid)
    )
    return chart


def grouped(rows, key):
    bins = defaultdict(list)
    for row in rows:
        label = row.get(key)
        if key in ("chamber", "source_chamber", "pm", "source_pm"):
            tool = row.get(key.replace("chamber", "tool").replace("pm", "tool"))
            if label is not None:
                label = (
                    tool
                    + " / "
                    + (
                        f"PM {label}회 후"
                        if "pm" in key and label
                        else "첫 PM 전"
                        if "pm" in key
                        else label
                    )
                )
        bins[label or "연결 없음"].append(row)
    return [
        dict(
            group=k,
            visits=len(batch),
            **stats([r["mean"] for r in batch]),
            results=dict(Counter(r.get("result") for r in batch if "result" in r)),
        )
        for k, batch in sorted(bins.items())
    ]


def report(db, s, master, filters, ms):
    f = validate(master, filters, ms)
    rows, options = collect(db, s, master, f, ms)
    chart = spc(rows, f) if f["metric"] != "RESIDUE" else None
    groups = {k: grouped(rows, k) for k in ("lot", *DIMENSIONS, "pm", "source_pm")}
    return {
        "metric_rev": REV,
        "run": s["id"],
        "as_of_ms": ms,
        "filters": f,
        "unit": CATALOG[f["step"]]["metrics"][f["metric"]],
        "rows": rows,
        "chart": chart,
        "summary": stats([r["mean"] for r in rows]),
        "groups": groups,
        "options": options,
        "lots": sorted({r["lot"] for r in rows}),
        "uids": len({r["uid"] for r in rows}),
        "excluded": sum(r["excluded"] for r in rows),
        "attempts": sum(len(r["raw"]) for r in rows),
    }


def flat(row):
    return {k: data.encode(v) if isinstance(v, (list, dict)) else v for k, v in row.items()}


def export(report, fmt):
    require(report["rows"], "NO_DATA")
    f = report["filters"]
    visits = []
    readings = []
    for row in report["rows"]:
        base = {
            "run": report["run"],
            "step": f["step"],
            "metric": f["metric"],
            "unit": report["unit"],
            "source": f["source"],
        }
        visits.append(
            flat({**base, **{k: v for k, v in row.items() if k not in ("raw", "points")}})
        )
        for item in row["raw"]:
            readings.append(
                flat(
                    {
                        **base,
                        **{k: row.get(k) for k in ("lot", "uid", "job", "source_job", *DIMENSIONS, *(("source_condition_hash","source_effective_parameters") if "source_condition_hash" in row else ()))},
                        **item,
                    }
                )
            )
    if fmt == "csv":
        out = io.StringIO()
        writer = csv.writer(out)
        cols = list(dict.fromkeys(k for row in readings for k in row))
        writer.writerow(cols)
        for row in readings:
            writer.writerow(
                [
                    "'" + v
                    if isinstance(v, str) and v.lstrip().startswith(("=", "+", "-", "@"))
                    else v
                    for v in (row.get(k) for k in cols)
                ]
            )
        return out.getvalue().encode("utf-8-sig")
    chart = report["chart"] or {}
    return study.workbook(
        {
            "Wafer": visits,
            "측정 원본": readings,
            "그룹 비교": [
                flat(dict(dimension=k, **r)) for k, items in report["groups"].items() for r in items
            ],
            "이상 이력": [r for r in visits if r.get("alerts", "[]") != "[]"],
            "분석 기준": [
                flat(
                    dict(
                        run=report["run"],
                        as_of_ms=report["as_of_ms"],
                        **f,
                        **{k: v for k, v in chart.items() if k not in ("capability", "lcl", "ucl")},
                        control_lcl=chart.get("lcl"),
                        control_ucl=chart.get("ucl"),
                    )
                )
            ],
            "공정 능력": [chart["capability"]] if chart else [],
        }
    )
