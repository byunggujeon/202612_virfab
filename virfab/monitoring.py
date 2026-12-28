"""Issued measurement coverage and versioned, publication-bounded electrical reports."""

import json
from collections import Counter, defaultdict

import numpy as np

from . import data, p2
from .analysis import ELECTRICAL, die_statistics
from .commands import integer, require

UNITS = dict(zip(ELECTRICAL, ("µA", "V", "mV/dec", "pA", "pA")))
METRIC_REV = "M23-DIE@1"
FILTERS = {"lot", "uid", "experiment", "tool", "recipe", "eps"}


def matches(item, query, keys):
    return all(
        item.get(k) == query[k] or (k == "eps" and query[k] in item.get("trial_eps", []))
        for k in keys
        if k in query
    )


def measurements(db, s, pub, ms):
    raw = db.execute(
        "SELECT data FROM samples WHERE run=? AND id=? AND published<=?", (s["id"], pub["id"], ms)
    ).fetchone()
    require(raw, "NOT_FOUND", 404)
    return json.loads(raw[0])


def plans(s, wanted, ms):
    for eps in s["eps"].values():
        if (
            not eps.get("lot_scope")
            and not eps.get("previous")
            and eps["issued_ms"] <= ms
            and (not wanted or wanted in eps.get("owners", [eps["issue"]]))
        ):
            yield eps
    for lot in s["lots"].values():
        if not lot.get("trial_route"):
            continue
        links = {}
        jobs = [s["jobs"][key] for key in lot["jobs"]]
        for revision in reversed(lot.get("trial_plans", [])):
            if revision["ms"] <= ms:
                break
            start = revision["start"]
            jobs[start : start + revision["count"]] = revision["jobs"]
        for job in jobs:
            key = job["id"]
            for uid, rights in job.get("lot_eps", {}).items():
                for right in rights:
                    e = s["eps"][right]
                    if e["issued_ms"] <= ms and (not wanted or e["issue"] == wanted):
                        links[uid] = right
            if job["step"] not in data.MEASURE and job["step"] != "M23.01":
                continue
            for uid in job.get("batch_uids", lot["uids"]):
                if uid in links:
                    yield {
                        "job": key,
                        "trial_snapshot": job,
                        "slot_map": {uid: lot["slot_map"][uid]},
                        "id": links[uid],
                    }


def coverage(db, s, query, ms, dies):
    # Preserve original rights even after a revision or a joint participant's withdrawal.
    wanted = query.get("experiment")
    publications = defaultdict(list)
    for pub in s["publications"]:
        if pub["published_ms"] <= ms:
            publications[pub["job"], pub["uid"]].append(pub)
    excluded = {}
    for exp in s["experiments"].values():
        for change in exp.get("history", []):
            if change["status"] == "CONFIRMED" and change["closed_ms"] <= ms:
                for job, kind in change["after"].items():
                    if kind == "CANCEL" or (kind == "DETACH" and wanted == exp["id"]):
                        excluded[job] = change["reason"]
    totals = Counter()
    items = []
    spare = 0
    for exp in s["experiments"].values():
        if exp.get("issued_ms", ms + 1) <= ms and (not wanted or exp["id"] == wanted):
            for row in exp["rows"]:
                if row.get("spare") and (
                    "lot" not in query or row["destination"]["id"] == query["lot"]
                ):
                    spare += sum("uid" not in query or query["uid"] == uid for uid in row["target"])
    for eps in plans(s, wanted, ms):
        job = eps.get("trial_snapshot") or s["jobs"][eps["job"]]
        step = job["step"]
        if step != "M23.01" and step not in data.MEASURE:
            continue
        if not matches(job, query, ("lot", "step")):
            continue
        single = job.get("model") == p2.MODEL
        expected = (
            dies
            if step == "M23.01"
            else (
                2 * len(p2.SITES)
                if single
                else len(data.MEASURE[step]) * len(data.sites(job["params"]))
            )
        )
        for uid in eps["slot_map"]:
            if "uid" in query and uid != query["uid"]:
                continue
            reason = excluded.get(job["id"])
            pubs = [] if reason else publications[job["id"], uid]
            valid = received = attempts = retry = quarantine = held = 0
            mismatch = any(
                p["eps"] != job.get("started_eps", job["eps"])
                or p["step"] != step
                or p["lot"] != job["lot"]
                or p["tool"] != job.get("tool")
                or p["recipe"] != job["recipe"]
                for p in pubs
            )
            if mismatch:
                received = quarantine = expected
                attempts = sum(
                    p["count"] - int(step == "M15.08" and not p.get("retry_of")) for p in pubs
                )
                pubs = []
            elif single:
                good = set()
                seen = set()
                for pub in pubs:
                    for row in measurements(db, s, pub, ms):
                        if row["metric"] == "RESIDUE":
                            continue
                        point = row["site"], row["repeat_id"]
                        seen.add(point)
                        attempts += 1
                        if p2.revised(s["lots"][job["lot"]], row, ms)["quality"] != "FAILED":
                            good.add(point)
                valid, received, retry = len(good), len(seen), len(seen - good)
            elif (
                pubs
                and step in data.MEASURE
                and (len(pubs) > 1 or pubs[0].get("excursion") == "MEASUREMENT")
            ):
                latest = {}
                for pub in pubs:
                    for row in measurements(db, s, pub, ms):
                        if row["metric"] == "RESIDUE":
                            continue
                        attempts += 1
                        key = (row["metric"], row["x_mm"], row["y_mm"])
                        if row["quality"] != "FAILED" or key not in latest:
                            latest[key] = row["quality"]
                received = len(latest)
                retry = sum(status == "FAILED" for status in latest.values())
                valid = received - retry
            elif pubs:
                pub = pubs[0]
                received = attempts = pub["count"] - int(step == "M15.08")
                held = pub["bins"].get("HOLD", 0)
                valid = received - held
            counts = {
                "planned": expected,
                "received": received,
                "valid": valid,
                "attempts": attempts,
                "missing": 0 if reason else expected - received,
                "excluded": expected if reason else 0,
                "retry": retry,
                "quarantine": quarantine,
                "held": held,
            }
            totals.update(counts)
            items.append(
                dict(
                    **counts,
                    job=job["id"],
                    lot=job["lot"],
                    uid=uid,
                    step=step,
                    visit=job.get("visit", 1),
                    original_eps=eps["id"],
                    reason=reason
                    or (
                        "READ_ERROR"
                        if retry
                        else "SOURCE_MISMATCH"
                        if quarantine
                        else "HOLD"
                        if held
                        else None
                    ),
                    samples=[p["id"] for p in pubs],
                )
            )
    return {"items": items, "as_of_ms": ms, "totals": dict(totals), "spare_wafers": spare}


def metric_summary(values):
    result = die_statistics(values)
    count = result["below_limit"]
    if count:
        n = result["n"] + count
        total = sum(v for v in values if isinstance(v, (float, int)))
        result["mean_bounds"] = [total / n, (total + 0.50 * count) / n]
    return result


def statistics(db, s, filters, ms):
    require(
        isinstance(filters, dict)
        and filters.keys() <= FILTERS | {"x", "y", "time"}
        and all(isinstance(v, str) and v for v in filters.values())
    )
    x = filters.get("x", "vth_V")
    y = filters.get("y", "ion_uA")
    time = filters.get("time", "measured_ms")
    require(
        x in ELECTRICAL and y in ELECTRICAL and x != y and time in ("measured_ms", "published_ms")
    )
    trend = []
    ys = []
    pairs = []
    lots = set()
    skipped = Counter()
    for p in s["publications"]:
        if (
            p["step"] != "M23.01"
            or p["published_ms"] > ms
            or not matches(p, filters, FILTERS - {"experiment"})
        ):
            continue
        if "experiment" in filters and not p2.linked(s, p, filters["experiment"], ms):
            continue
        job = s["jobs"][p["job"]]
        if (
            p["eps"] != job.get("started_eps", job["eps"])
            or p["tool"] != job["tool"]
            or p["recipe"] != job["recipe"]
        ):
            skipped["SOURCE_MISMATCH"] += p["count"]
            continue
        lots.add(p["lot"])
        raw = measurements(db, s, p, ms)
        batch = []
        for index, row in enumerate(raw):
            if row["bin"] == "HOLD":
                skipped["HOLD"] += 1
                continue
            batch.append(row[y])
            if not all(isinstance(row[m], (int, float)) for m in (x, y)):
                skipped["BELOW_LIMIT" if "LT_0.50" in (row[x], row[y]) else "MISSING"] += 1
                continue
            pairs.append((row[x], row[y], p["id"], index, row["die_x"], row["die_y"]))
        ys.extend(batch)
        trend.append(
            dict(
                sample=p["id"],
                uid=p["uid"],
                lot=p["lot"],
                group=p.get("group_id"),
                measured_ms=p["measured_ms"],
                published_ms=p["published_ms"],
                **metric_summary(batch),
            )
        )
    trend.sort(key=lambda r: (r[time], r["sample"]))
    numeric = [v for v in ys if isinstance(v, (int, float))]
    histogram = []
    if numeric:
        counts, edges = np.histogram(numeric, bins=12 if min(numeric) != max(numeric) else 1)
        histogram = [
            {"lo": float(edges[i]), "hi": float(edges[i + 1]), "count": int(n)}
            for i, n in enumerate(counts)
        ]
    reason = "TOO_FEW"
    corr = None
    if len(pairs) >= 3:
        a, b = np.array([(v[0], v[1]) for v in pairs]).T
        if np.ptp(a) == 0 or np.ptp(b) == 0:
            reason = "ZERO_VARIANCE"
        else:
            corr = float(np.corrcoef(a, b)[0, 1])
            reason = None
    # The plot is bounded, statistics always use the full population.
    points = [
        {"x": a, "y": b, "sample": key, "index": i, "die_x": dx, "die_y": dy}
        for a, b, key, i, dx, dy in (
            pairs[j] for j in np.linspace(0, len(pairs) - 1, min(2000, len(pairs)), dtype=int)
        )
    ]
    return {
        "metric_rev": METRIC_REV,
        "run": s["id"],
        "master_rev": s["master_rev"],
        "base_model": s["model"],
        "model": s.get("rms",{}).get("model") or s.get("response", s["model"]),
        **({"settings": s["settings"]} if "settings" in s else {}),
        "as_of_ms": ms,
        "filters": filters,
        "x": x,
        "y": y,
        "time": time,
        "units": UNITS,
        "excluded_pairs": dict(skipped),
        "policy": "EXCLUDE_HOLD_NUMERIC_ONLY",
        "lots": sorted(lots),
        "trend": trend,
        "points": points,
        "histogram": histogram,
        "summary": metric_summary(ys),
        "pair_count": len(pairs),
        "correlation": corr,
        "reason": reason,
    }


def save(db, s, cmd, actor, master):
    from . import inline

    a = cmd["args"]
    key = cmd["target"]
    require(s["status"] != "CLOSED", "CLOSED", 409)
    require(integer(a["as_of"]) and a["as_of"] <= s["ms"], "FUTURE_DATA")
    require(a["metric_rev"] in (METRIC_REV, inline.REV), "VERSION", 409)
    rev = db.execute(
        "SELECT coalesce(max(rev),0) FROM analyses WHERE run=? AND id=?", (s["id"], key)
    ).fetchone()[0]
    require(rev == cmd["expected_rev"], "STALE", 409, current_rev=rev)
    if rev:
        previous = db.execute(
            "SELECT json_extract(report,'$.metric_rev') FROM analyses WHERE run=? AND id=? AND rev=?",
            (s["id"], key, rev),
        ).fetchone()[0]
        require(previous == a["metric_rev"], "VERSION", 409)
    if a["metric_rev"] == inline.REV:
        report = inline.report(db, s, master, a["filters"], a["as_of"])
        require(report["rows"], "NO_DATA")
    else:
        report = statistics(db, s, a["filters"], a["as_of"])
        require(report["trend"], "NO_DATA")
    db.execute(
        "INSERT INTO analyses VALUES(?,?,?,?,?,?)",
        (s["id"], key, rev + 1, s["ms"], actor, data.encode(report)),
    )
    return {"rev": rev + 1}


def saved(db, s, query):
    if "id" in query:
        row = db.execute(
            "SELECT report FROM analyses WHERE run=? AND id=? AND rev=?",
            (s["id"], query["id"], int(query["rev"])),
        ).fetchone()
        require(row, "NOT_FOUND", 404)
        return json.loads(row[0])
    return {
        "items": [
            dict(r)
            for r in db.execute(
                "SELECT id,rev,ms,actor FROM analyses WHERE run=? AND json_extract(report,'$.metric_rev')=? ORDER BY rowid DESC",
                (s["id"], query.get("metric_rev", METRIC_REV)),
            )
        ]
    }
