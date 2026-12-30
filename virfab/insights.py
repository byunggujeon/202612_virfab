"""M23 yield review over published samples and the actual ancestry of each wafer."""

from bisect import bisect_right
from collections import Counter, defaultdict
from itertools import combinations
from math import comb, isfinite
from random import Random
from statistics import fmean

from . import data, electrical, inline, monitoring, p2, quality, study
from .commands import identifier, require

DAY = 86_400_000
FIELDS = [key for key, _, _ in electrical.COLUMNS]
REASONS = [reason for _, reason, _ in electrical.COLUMNS] + ["OTHER"]
METRICS = {
    key: (step, unit) for step, fields in data.MEASURE.items() for key, unit in fields.items()
}
YIELD = "yield_pct"


def mean(values):
    values = [x for x in values if x is not None]
    return fmean(values) if values else None


def change(new, old):
    return new - old if new is not None and old is not None else None


def summarize(rows):
    result = quality.totals(rows)
    result["failed"] = result["valid"] - result["passed"]
    result["lots"] = len({w["lot"] for w in rows})
    for field in FIELDS:
        n = sum(w["counts"][field] for w in rows)
        result[field] = sum((w[field] or 0) * w["counts"][field] for w in rows) / n if n else None
    return result


def dies(raw):
    values = {k: [] for k in FIELDS}
    failed, single, allocated, bins = Counter(), Counter(), Counter(), Counter()
    for die in raw:
        bins[die["bin"]] += 1
        if die["bin"] == "HOLD":
            continue
        if die["bin"] == "FAIL":
            reasons = {k if k in REASONS else "OTHER" for k in die["reasons"]} or {"OTHER"}
            failed.update(reasons)
            if len(reasons) == 1:
                single.update(reasons)
            for k in reasons:
                allocated[k] += 1 / len(reasons)
        for k in FIELDS:
            v = die[k]
            if type(v) in (float, int) and isfinite(v):
                values[k].append(v)
    valid = bins["PASS"] + bins["FAIL"]
    return {
        "valid": valid,
        "passed": bins["PASS"],
        "held": bins["HOLD"],
        "failed": bins["FAIL"],
        YIELD: 100 * bins["PASS"] / valid if valid else None,
        "counts": {k: len(v) for k, v in values.items()},
        "reasons": dict(failed),
        "single": dict(single),
        "allocated": dict(allocated),
        **{k: mean(v) for k, v in values.items()},
    }


def breakdown(rows, total):
    result = []
    for key in REASONS:
        count = sum(w["reasons"].get(key, 0) for w in rows)
        if not count and key == "OTHER":
            continue
        alone = sum(w["single"].get(key, 0) for w in rows)
        weight = sum(w["allocated"].get(key, 0) for w in rows)
        result.append(
            {
                "reason": key,
                "count": count,
                "single": alone,
                "shared": count - alone,
                "share_pct": 100 * weight / total["failed"] if total["failed"] else None,
                "loss_pp": 100 * weight / total["valid"] if total["valid"] else None,
            }
        )
    return sorted(result, key=lambda r: -(r["loss_pp"] or 0))


def measurements(db, s, ms, pubs, test, path):
    # A re-read belongs to its original visit. A rework is a separate job.
    groups = defaultdict(list)
    visits = {j["id"]: j for j in path}
    for p in pubs:
        if p["measured_ms"] <= test["measured_ms"] and p["job"] in visits:
            groups[p["job"]].append(p)
    metrics, sources = {}, {}
    for job in path:
        samples = groups.get(job["id"])
        if not samples:
            continue
        step = job["step"]
        originals = set()
        points = defaultdict(list)
        for p in sorted(samples, key=lambda x: (x["measured_ms"], "retry_of" in x)):
            check_source(job, p)
            if "retry_of" in p:
                require(p["retry_of"] in originals, "SOURCE_MISMATCH", 409)
            for r in monitoring.measurements(db, s, p, ms):
                if "retry_of" not in p:
                    originals.add(r["obs_id"])
                if p["model"] == p2.MODEL:
                    r = p2.revised(s["lots"][p["lot"]], r, ms)
                if r["metric"] in data.MEASURE[step]:
                    points[r["metric"]].append(r)
        for k in data.MEASURE[step]:
            sites, _, _ = inline.site_means(points[k])
            metrics[k] = mean(p["v"] for p in sites)
        sources[step] = {
            "lot": job["lot"],
            "job": job["id"],
            "tool": job["tool"],
            "samples": [x["id"] for x in samples],
        }
    return metrics, sources


def check_source(job, p):
    require(
        all(job[k] == p[k] for k in ("lot", "step", "tool", "recipe"))
        and job.get("started_eps", job["eps"]) == p["eps"]
        and ("retry_of" in p or job["completed"].get(p["uid"]) == p["measured_ms"]),
        "SOURCE_MISMATCH",
        409,
    )


def collect(db, s, m, filters, ms):
    start, step = filters["start"], filters["step"]
    reference = filters.get("reference")
    experiment = filters.get("experiment")
    by_uid = defaultdict(list)
    tests = {}
    for p in s["publications"]:
        if p["published_ms"] > ms:
            continue
        if p["step"] in data.MEASURE:
            by_uid[p["uid"]].append(p)
        elif p["step"] == "M23.01" and start <= p["published_ms"]:
            tests[p["uid"]] = p
    targets = {
        uid
        for uid, p in tests.items()
        if filters.get("lot", p["lot"]) == p["lot"]
        and (not experiment or p2.linked(s, p, experiment, ms))
    }
    selected_lots = {tests[u]["lot"] for u in targets}
    rows, controls = [], []
    for uid, p in sorted(tests.items(), key=lambda x: (x[1]["published_ms"], x[0])):
        lot = p["lot"]
        if uid not in targets and not (
            lot == reference or (not reference and experiment and lot in selected_lots)
        ):
            continue
        path = list(study.visits(s, s["lots"][lot], uid, p["measured_ms"]))
        check_source(s["jobs"][p["job"]], p)
        require(any(j["id"] == p["job"] for j in path), "SOURCE_MISMATCH", 409)
        actual = {j["step"]: j for j in path}
        source = actual.get(step)
        por = source and source["recipe"] == m.steps[step]["recipe"]
        if uid not in targets and lot != reference and not por:
            continue
        row = {
            "lot": lot,
            "uid": uid,
            "published_ms": p["published_ms"],
            "sample": p["id"],
            "experiments": p.get("experiments", []),
            "profile": {k: j["recipe"] for k, j in actual.items()},
            "recipe": source["recipe"] if source else None,
            "tool": source["tool"] if source else None,
            "job": source["id"] if source else None,
            "eps": (
                ", ".join(source.get("lot_eps", {}).get(uid, []))
                or source.get("started_eps", source["eps"])
            )
            if source
            else None,
            "age": source.get("age") if source else None,
            "start_ms": source["start_ms"] if source else None,
            **dies(monitoring.measurements(db, s, p, ms)),
        }
        if uid in targets:
            row["inline"], row["sources"] = measurements(db, s, ms, by_uid[uid], p, path)
            rows.append(row)
        if (reference and reference == lot) or (not reference and por):
            controls.append(row)
    return rows, controls


def group(data, key):
    result = defaultdict(list)
    for w in data:
        result[key(w)].append(w)
    return result


def trend(rows, kind):
    def bucket(w):
        day = w["published_ms"] // DAY
        return w["lot"] if kind == "lot" else day if kind == "day" else day // 7

    result = []
    for label, items in group(rows, bucket).items():
        result.append(
            {
                "bucket": label,
                "first_ms": items[0]["published_ms"],
                "last_ms": items[-1]["published_ms"],
                **summarize(items),
            }
        )
    result.sort(key=lambda r: (r["last_ms"], r["bucket"]))
    for i, r in enumerate(result):
        r["delta_pp"] = change(r[YIELD], result[i - 1][YIELD]) if i else None
    return result


def failure_rate(items, reason):
    valid = sum(w["valid"] for w in items)
    return 100 * sum(w["reasons"].get(reason, 0) for w in items) / valid if valid else None


def candidates(rows, reason, metric):
    ranks = []
    electrical_key = next((k for k, r, _ in electrical.COLUMNS if r == reason), metric)
    for key, (step, unit) in METRICS.items():
        pairs = [
            (w["inline"][key], 100 * w["reasons"].get(reason, 0) / w["valid"], w[metric])
            for w in rows
            if w["valid"] and w["inline"].get(key) is not None
        ]
        valid = [(x, y) for x, _, y in pairs if y is not None]
        readings = [
            (w["inline"][key], w[electrical_key])
            for w in rows
            if w["valid"] and w["inline"].get(key) is not None and w[electrical_key] is not None
        ]
        ranks.append(
            {
                "electrical": electrical_key,
                "n_value": len(readings),
                "r_value": study.correlation(readings),
                "step": step,
                "source": inline.SOURCES[step],
                "field": key,
                "unit": unit,
                "n": len(pairs),
                "r_failure": study.correlation([(x, y) for x, y, _ in pairs]),
                "n_metric": len(valid),
                "r_metric": study.correlation(valid),
            }
        )
    ranks.sort(
        key=lambda x: (
            -(abs(x["r_failure"])) if x["r_failure"] is not None else 1,
            -abs(x["r_value"] or 0),
        )
    )
    # Only observed variation is evidence for a comparison. No model-imputed causes.
    differences = []
    for step in sorted({k for w in rows for k in w["profile"]}):
        groups = group(
            [w for w in rows if step in w["profile"] and w["valid"]],
            lambda w, step=step: w["profile"][step],
        )
        if len(groups) < 2:
            continue
        rates = [
            (failure_rate(items, reason), label, len(items)) for label, items in groups.items()
        ]
        low, high = min(rates), max(rates)
        differences.append(
            {
                "step": step,
                "low": low[1],
                "low_n": low[2],
                "low_pct": low[0],
                "high": high[1],
                "high_n": high[2],
                "high_pct": high[0],
                "gap_pp": high[0] - low[0],
            }
        )
    return ranks, sorted(differences, key=lambda d: -d["gap_pp"])


def by_tool(s, rows, ms, reason):
    tools, services = [], []
    for tool, items in sorted(group([w for w in rows if w["tool"]], lambda w: w["tool"]).items()):
        asset = s["equipment"][tool]
        periods = sorted((a, b) for a, b in asset["pm"] if b <= ms)
        auto = {r["start_ms"] for r in asset.get("automatic_services", [])}
        ends = [b for _, b in periods]
        cycles = defaultdict(list)
        for w in items:
            idx = bisect_right(ends, w["start_ms"])
            w["cycle"] = idx
            cycles[idx].append(w)
        tools.append(
            {
                "tool": tool,
                "pm_count": len(periods),
                "failure_pct": failure_rate(items, reason),
                "recipes": sorted({w["recipe"] for w in items}),
                **summarize(items),
            }
        )
        for i, (a, b) in enumerate(periods):
            before, after = cycles[i], cycles[i + 1]
            if not (before or after):
                continue
            pre, post = summarize(before), summarize(after)
            pre["failure_pct"] = failure_rate(before, reason)
            post["failure_pct"] = failure_rate(after, reason)
            services.append(
                {
                    "tool": tool,
                    "start_ms": a,
                    "end_ms": b,
                    "automatic": a in auto,
                    "before": pre,
                    "after": post,
                    "delta_pp": change(post[YIELD], pre[YIELD]),
                    "recipes_changed": bool(
                        before
                        and after
                        and {w["recipe"] for w in before} != {w["recipe"] for w in after}
                    ),
                }
            )
    return tools, sorted(services, key=lambda r: -r["end_ms"])


def permutation(base, target):
    """Two-sided randomization of wafer labels; preserve the original arm sizes."""
    if min(len(base), len(target)) < 3:
        return None, "표본 부족"
    pool = base + target
    if min(pool) == max(pool):
        return None, "변동 없음"
    observed = abs(fmean(target) - fmean(base))
    n = len(pool)
    k = min(len(base), len(target))
    total = sum(pool)

    def exceeds(indices):
        left = sum(pool[i] for i in indices)
        return abs(left / k - (total - left) / (n - k)) >= observed - 1e-12 * max(1, observed)

    # For k >= 8 even C(16, 8) exceeds the exact enumeration limit.
    if k < 8 and (count := comb(n, k)) <= 5000:
        return sum(exceeds(idx) for idx in combinations(range(n), k)) / count, "전수"
    rng = Random(101)
    hits = sum(exceeds(rng.sample(range(n), k)) for _ in range(4096))
    return (hits + 1) / 4097, "표본 4096"


def effects(rows, controls, filters):
    metric = filters["metric"]
    field = "lot" if filters.get("reference") else "recipe"
    ref = {w["uid"] for w in controls}
    groups = group([w for w in rows if w["uid"] not in ref and w[field]], lambda w: w[field])
    base = summarize(controls)
    left = [w[metric] for w in controls if w[metric] is not None]
    result = []
    for label, items in sorted(groups.items()):
        target = summarize(items)
        right = [w[metric] for w in items if w[metric] is not None]
        p, method = permutation(left, right)
        combined = controls + items
        others = sorted(
            k
            for k in {k for w in combined for k in w["profile"]}
            if k != filters["step"] and len({w["profile"].get(k) for w in combined}) > 1
        )
        result.append(
            {
                "target": label,
                **target,
                "delta_pp": change(target[YIELD], base[YIELD]),
                "relative_pct": 100 * (target[YIELD] / base[YIELD] - 1)
                if base[YIELD] and target[YIELD] is not None
                else None,
                "n_base": len(left),
                "n_target": len(right),
                "mean_base": mean(left),
                "mean_target": mean(right),
                "difference": change(mean(right), mean(left)),
                "p": p,
                "method": method,
                "other_steps": others,
                "recipes": sorted({w["recipe"] for w in items if w["recipe"]}),
            }
        )
    base["recipes"] = sorted({w["recipe"] for w in controls if w["recipe"]})
    return base, result


def report(db, s, m, q, ms):
    require(
        q.keys() <= {"start", "as_of", "step", "lot", "experiment", "reference", "metric", "reason"}
    )
    start = str(q.get("start", 0))
    require(
        start.isascii() and start.isdecimal() and len(start) <= 19 and int(start) <= ms,
        "INVALID_WINDOW",
    )
    f = {"step": "M21.01", "metric": YIELD, **q, "start": int(start), "as_of": ms}
    require(f["step"] in m.steps and f["metric"] in [YIELD, *FIELDS])
    for key in ("lot", "experiment", "reference"):
        if key in f:
            require(identifier(f[key]))
    require("reference" not in f or f["reference"] in s["lots"], "NOT_FOUND", 404)
    rows, controls = collect(db, s, m, f, ms)
    totals = summarize(rows)
    reasons = breakdown(rows, totals)
    f.setdefault("reason", reasons[0]["reason"])
    require(f["reason"] in REASONS)
    ranks, diffs = candidates(rows, f["reason"], f["metric"])
    tools, services = by_tool(s, rows, ms, f["reason"])
    base, comparisons = effects(rows, controls, f)
    # Keep route variation in the report but avoid sending the full 108-step POR for every wafer.
    for row in rows:
        row["changes"] = {k: v for k, v in row.pop("profile").items() if m.steps[k]["recipe"] != v}
    return {
        "run": s["id"],
        "die_spec": s.get("die_spec", 1),
        "as_of_ms": ms,
        "filters": f,
        "totals": totals,
        "trends": {k: trend(rows, k) for k in ("day", "week", "lot")},
        "reasons": reasons,
        "correlations": ranks,
        "candidates": diffs,
        "tools": tools,
        "services": services,
        "matched": sum(t["wafers"] for t in tools),
        "reference": f.get("reference", m.steps[f["step"]]["recipe"]),
        "base": base,
        "comparisons": comparisons,
        "wafers": rows,
        "controls": [
            {
                "uid": w["uid"],
                "lot": w["lot"],
                "recipe": w["recipe"],
                "sample": w["sample"],
                "valid": w["valid"],
                YIELD: w[YIELD],
                **{k: w[k] for k in FIELDS},
            }
            for w in controls
        ],
        "spec": {k: electrical.specification(k, s.get("die_spec", 1)) for k in FIELDS},
    }


def sheets(report):
    """Flatten the exact query scope. Keep numbers numeric and include provenance."""
    f = report["filters"]

    def flat(row):
        out = {}
        for k, v in row.items():
            if isinstance(v, dict):
                out.update({f"{k}.{field}": value for field, value in flat(v).items()})
            elif isinstance(v, list):
                out[k] = ", ".join(map(str, v))
            else:
                out[k] = v
        return out

    rows = report["wafers"]
    wafer_keys = (
        "lot",
        "uid",
        "published_ms",
        "valid",
        "passed",
        "failed",
        "held",
        YIELD,
        *FIELDS,
        "recipe",
        "tool",
        "job",
        "eps",
        "start_ms",
        "age",
        "cycle",
        "experiments",
        "sample",
    )
    joined = []
    traces = []
    for w in rows:
        row = {k: w.get(k) for k in wafer_keys}
        for k, (step, unit) in METRICS.items():
            row[f"{step} {k} ({unit})"] = w["inline"].get(k)
        row.update({k + " FAIL": w["reasons"].get(k, 0) for k in REASONS})
        row["조건 변경"] = data.encode(w["changes"])
        joined.append(flat(row))
        for step, info in w["sources"].items():
            traces.append(flat({"lot": w["lot"], "uid": w["uid"], "step": step, **info}))

    return {
        "조회 기준": [
            {
                "Run": report["run"],
                **f,
                "기준": report["reference"],
                "수율 단위": "%",
                "차이 단위": "%p",
                "기간 기준": "M23 공개 시각 (ms)",
                "검정": "Wafer 평균 양측 순열 검정 · 탐색용 · 다중비교 미보정",
                "기여도": "복수 불량은 사유별 균등 배분",
                "PM": "동일 장비의 직전·직후 정비 주기",
            }
        ],
        "전체": [report["totals"]],
        "Die Spec": [report["spec"]],
        **{
            title: report["trends"][key]
            for key, title in (("day", "일별"), ("week", "주별"), ("lot", "Lot별"))
        },
        "불량 기여도": report["reasons"],
        "공정 후보": report["candidates"],
        "Inline 상관": report["correlations"],
        "Wafer 통합표": joined,
        "계측 근거": traces,
        "장비별": [flat(t) for t in report["tools"]],
        "정비 전후": [flat(t) for t in report["services"]],
        "기준군": [flat(report["base"])],
        "기준 Wafer": report["controls"],
        "실험 비교": [flat(t) for t in report["comparisons"]],
    }
