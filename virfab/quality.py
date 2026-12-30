"""Lot and run comparisons from published M23 results only."""

from collections import Counter, defaultdict
from statistics import fmean, stdev

from . import rms, data, study
from .commands import identifier, integer, require
from .physics import DIE_LIMITS, DIE_SPEC

# NMOS_01 product limits. IG uses the absolute current.
LIMITS = DIE_LIMITS[DIE_SPEC]


def capability(values, metric, excluded, *, die_spec=DIE_SPEC):
    """Descriptive die capability. Censoring prevents a complete estimate."""
    result = limit_indices(values, *DIE_LIMITS[die_spec][metric], excluded)
    result["die_mean"] = result.pop("mean")
    return result


def limit_indices(values, low, high, excluded):
    n = len(values)
    mean = fmean(values) if n else None
    sigma = stdev(values) if n >= 2 else None
    result = {
        "n": n,
        "excluded": excluded,
        "lsl": low,
        "usl": high,
        "mean": mean,
        "sd": sigma,
        "cp": None,
        "cpk": None,
        "cpu": None,
        "cpl": None,
    }
    if excluded or not sigma:
        return result
    if low is not None:
        result["cpl"] = (mean - low) / (3 * sigma)
    if high is not None:
        result["cpu"] = (high - mean) / (3 * sigma)
    if low is not None and high is not None:
        result["cp"] = (high - low) / (6 * sigma)
        result["cpk"] = min(result["cpu"], result["cpl"])
    return result


def control(rows):
    """Individuals and two-point moving range chart for chronological wafer means."""
    series = []
    prev = None
    for w in sorted(rows, key=lambda v: (v["measured_ms"], v["uid"])):
        x = w["value"]
        mr = abs(x - prev) if x is not None and prev is not None else None
        series.append(
            {
                "uid": w["uid"],
                "measured_ms": w["measured_ms"],
                "value": x,
                "mr": mr,
                "alarm": "",
            }
        )
        prev = x
    xs = [p["value"] for p in series if p["value"] is not None]
    ranges = [p["mr"] for p in series if p["mr"] is not None]
    avg = fmean(xs) if xs else None
    mr = fmean(ranges) if ranges else None
    chart = {
        "center": avg,
        "mr_mean": mr,
        "lcl": None,
        "ucl": None,
        "mr_ucl": None,
        "points": series,
        "alerts": 0,
    }
    if not mr or len(ranges) < 2:
        return chart
    width = 3 * mr / 1.128
    chart.update(lcl=avg - width, ucl=avg + width, mr_ucl=3.267 * mr)
    for p in series:
        alarm = []
        if p["value"] is not None and not chart["lcl"] <= p["value"] <= chart["ucl"]:
            alarm.append("I")
        if p["mr"] is not None and p["mr"] > chart["mr_ucl"]:
            alarm.append("MR")
        p["alarm"] = "+".join(alarm)
        chart["alerts"] += bool(alarm)
    return chart


def totals(rows):
    valid = sum(r["valid"] for r in rows)
    passed = sum(r["passed"] for r in rows)
    return {
        "wafers": len(rows),
        "effective": sum(r["valid"] > 0 for r in rows),
        "valid": valid,
        "held": sum(r["held"] for r in rows),
        "passed": passed,
        "yield_pct": 100 * passed / valid if valid else None,
    }


def collect(metric, buckets, master, row, test, path, dies):
    profile = tuple(
        (j["step"], j["recipe"])
        for j in path
        if j["recipe"] != master.steps[j["step"]]["recipe"]
    )
    key = (tuple(j["step"] for j in path), profile)
    b = buckets[key]
    nums = []
    failures = Counter()
    for d in dies:
        if d["bin"] == "HOLD":
            continue
        x = d[metric]
        if isinstance(x, (float, int)):
            nums.append(abs(x) if metric == "ig_pA" else x)
        for reason in d["reasons"]:
            failures[reason] += 1
            b["bad"][reason, d["die_x"], d["die_y"]] += 1
    b["nums"].extend(nums)
    b["reasons"].update(failures)
    b["rows"].append(
        dict(
            row,
            measured_ms=test["measured_ms"],
            failures=dict(failures),
            value=fmean(nums) if nums and len(nums) == row["valid"] else None,
        )
    )


def cohort(db, state, master, spec, step, metric, minimum, index):
    die_spec = state.get("die_spec", 1)
    name = spec["lot"]
    lot = state["lots"].get(name)
    require(lot, "NOT_FOUND", 404)
    cutoff = spec.get("as_of", state["ms"])
    require(integer(cutoff) and cutoff <= state["ms"], "FUTURE_DATA")
    filters = {"lot": name, "step": step, "metric": metric}
    if "experiment" in spec:
        exp = spec["experiment"]
        require(identifier(exp) and exp in state["experiments"], "NOT_FOUND", 404)
        filters["experiment"] = exp
    buckets = defaultdict(
        lambda: {"rows": [], "nums": [], "reasons": Counter(), "bad": Counter()}
    )
    study.report(
        db,
        state,
        master,
        filters,
        cutoff,
        collect=lambda *args: collect(metric, buckets, master, *args),
    )
    groups = []
    wafers = []
    for (route, profile), b in sorted(buckets.items()):
        rows = b["rows"]
        number = f"{index}.{len(groups) + 1}"
        for w in rows:
            w["group"] = number
        wafers.extend(rows)
        stats = totals(rows)
        caps = capability(b["nums"], metric, stats["valid"] - len(b["nums"]), die_spec=die_spec)
        chart = control(rows)
        issues = []
        if caps["excluded"]:
            issues.append("검출한계·결측")
        if len(rows) < 20:
            issues.append("소표본")
        if chart["ucl"] is None:
            issues.append("관리한계 미산출")
        if chart["alerts"]:
            issues.append("관리한계 이탈")
        if stats["held"]:
            issues.append("HOLD")
        groups.append(
            dict(
                id=number,
                recipe=rows[0]["recipe"],
                profile=" / ".join(k + "=" + v for k, v in profile) or "POR",
                route=route,
                **stats,
                reasons=dict(b["reasons"].most_common()),
                cap=caps,
                chart=chart,
                notes=issues,
                hotspots=[
                    {"reason": k, "x": x, "y": y, "count": n}
                    for (k, x, y), n in b["bad"].most_common(10)
                ],
                eligible=stats["effective"] >= minimum and not stats["held"],
            )
        )
    # Keep candidates separate for distinct executed routes, even inside one Lot.
    for g in groups:
        peers = [p for p in groups if p["route"] == g["route"] and p["eligible"]]
        g["best"] = bool(
            g["eligible"]
            and len(peers) > 1
            and g["yield_pct"] == max(p["yield_pct"] for p in peers)
        )
        baseline = next(
            (p for p in groups if p["profile"] == "POR" and p["route"] == g["route"]),
            None,
        )
        g["lift_pp"] = (
            study.compare(g["yield_pct"], baseline["yield_pct"]) if baseline else None
        )
    return dict(
        index=index,
        run=state["id"],
        lot=name,
        experiment=spec.get("experiment"),
        as_of=cutoff,
        rev=state["rev"],
        seed=state["seed"],
        master=state["master_rev"],
        base_model=state["model"],
        die_spec=die_spec,
        model=state.get("rms", {}).get("model") or state.get("response", state["model"]),
        settings=state.get("settings", {}),
        plan=lot["plan_rev"],
        groups=groups,
        wafers_detail=wafers,
        **totals(wafers),
    )


MATCH = ("master", "model", "base_model", "die_spec", "settings", "plan", "seed")


def matched_candidates(sources):
    """Confirmations must cover exactly the same UIDs and actual route under one setup."""
    peers = defaultdict(list)
    for source in sources:
        setup = data.encode([source[k] for k in MATCH])
        for g in source["groups"]:
            g["matched_best"] = False
            g["matched_peers"] = ""
            if not g["eligible"]:
                continue
            uids = tuple(sorted(p["uid"] for p in g["chart"]["points"]))
            peers[setup, tuple(g["route"]), uids].append(g)
    for groups in peers.values():
        if len({g["profile"] for g in groups}) < 2:
            continue
        top = max(g["yield_pct"] for g in groups)
        for g in groups:
            g["matched_best"] = g["yield_pct"] == top
            g["matched_peers"] = ", ".join(p["id"] for p in groups if g is not p)


def compare(store, db, q):
    require(set(q) == {"sources", "step", "metric", "minimum"})
    specs, step, metric, minimum = (
        q[k] for k in ("sources", "step", "metric", "minimum")
    )
    require(
        isinstance(specs, list)
        and 1 <= len(specs) <= 25
        and identifier(step)
        and isinstance(metric, str)
        and metric in LIMITS
        and integer(minimum, 1)
        and minimum <= 25
    )
    seen = set()
    sources = []
    pairs = []
    warnings = []
    for i, spec in enumerate(specs, 1):
        require(
            isinstance(spec, dict)
            and {"run", "lot"} <= spec.keys() <= {"run", "lot", "experiment", "as_of"}
            and identifier(spec["run"])
            and identifier(spec["lot"])
        )
        key = (spec["run"], spec["lot"])
        require(key not in seen, "DUPLICATE_SOURCE")
        seen.add(key)
        state = store.load(db, key[0])
        m = rms.resolve(db, store.master, state)
        source = cohort(db, state, m, spec, step, metric, minimum, i)
        sources.append(source)
        ref = sources[0]
        source["delta_pp"] = (
            study.compare(source["yield_pct"], ref["yield_pct"])
            if source["die_spec"] == ref["die_spec"] else None
        )
        if not source["wafers"]:
            warnings.append(f"{i}번 · 공개된 M23 또는 선택한 공정 실적이 없습니다.")
        if i == 1:
            continue
        mismatch = [k for k in MATCH if source[k] != ref[k]]
        if mismatch:
            warnings.append(
                f"{i}번 · 기준과 {', '.join(mismatch)} 차이로 UID 대조 제외"
            )
            continue
        ref_rows = {w["uid"]: w for w in ref["wafers_detail"]}
        routes = {g["id"]: g["route"] for src in (ref, source) for g in src["groups"]}
        for w in source["wafers_detail"]:
            a = ref_rows.get(w["uid"])
            if a and routes[a["group"]] == routes[w["group"]]:
                pairs.append(
                    {
                        "ref": a["group"],
                        "exp": w["group"],
                        "uid": w["uid"],
                        "changed_other": a["other"] != w["other"],
                        "delta": study.compare(w["value"], a["value"]),
                        "delta_pp": study.compare(w["yield_pct"], a["yield_pct"]),
                    }
                )
    matched_candidates(sources)
    return {
        "step": step,
        "metric": metric,
        "minimum": minimum,
        "sources": sources,
        "pairs": pairs,
        "warnings": warnings,
    }


def sheets(report):
    summary, groups, wafers, series, reasons, spots = [], [], [], [], [], []
    for src in report["sources"]:
        summary.append(
            {
                k: data.encode(v) if isinstance(v, dict) else v
                for k, v in src.items()
                if k not in ("groups", "wafers_detail")
            }
        )
        for w in src["wafers_detail"]:
            wafers.append(dict(w, run=src["run"], failures=data.encode(w["failures"])))
        for g in src["groups"]:
            groups.append(
                {
                    **{
                        k: v
                        for k, v in g.items()
                        if not isinstance(v, (dict, list, tuple))
                    },
                    "route": " / ".join(g["route"]),
                    "notes": ", ".join(g["notes"]),
                    **g["cap"],
                    **{k: v for k, v in g["chart"].items() if k != "points"},
                }
            )
            series.extend(dict(group=g["id"], **p) for p in g["chart"]["points"])
            reasons.extend(
                {"group": g["id"], "reason": k, "count": n}
                for k, n in g["reasons"].items()
            )
            spots.extend(dict(group=g["id"], **p) for p in g["hotspots"])
    return {
        "운전과 Lot": summary,
        "실행 조합": groups,
        "Wafer": wafers,
        "동일 UID": report["pairs"],
        "I-MR": series,
        "불량 사유": reasons,
        "반복 위치": spots,
        "기준": [
            {
                "step": report["step"],
                "metric": report["metric"],
                "minimum": report["minimum"],
                "warnings": " / ".join(report["warnings"]),
                "note": "Die 표본 표준편차로 계산한 탐색용 지수. 관리도는 Wafer 평균. HOLD 제외. 불량 사유 중복 가능.",
            }
        ],
    }
