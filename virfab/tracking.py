"""Read-only Lot forecasts and publication-bounded Wafer history."""

from collections import defaultdict

from . import lineage, p2, utilization
from .commands import require
from .monitoring import measurements
from .scheduling import duration


def owners(s, job, uid=None):
    rights = job.get("lot_eps", {})
    eps = rights.get(uid, []) if uid else [k for keys in rights.values() for k in keys]
    return list(dict.fromkeys([*job.get("owners", []), *(s["eps"][k]["issue"] for k in eps)]))


def journey(master, s, key):
    lot = s["lots"].get(key)
    require(lot, "NOT_FOUND", 404)
    now = s["ms"]
    jobs = [s["jobs"][k] for k in lot["jobs"]]
    ends = {k: t for t, _, _, op, k, _ in s["queue"] if op == "LOT_END"}
    pending = defaultdict(list)
    gates = set()
    for exp_id, exp in s["experiments"].items():
        if key not in exp["lots"]:
            continue
        change = exp.get("change")
        if change:
            gates.update(change.get("gates", []))
            steps = change.get("steps", []) or [
                s["jobs"][k]["step"]
                for k in change.get("affected", [])
                if s["jobs"][k]["lot"] == key
            ]
        elif exp["status"] in ("SUBMITTED", "RESERVED", "ALLOCATED", "APPROVED", "DRAFT"):
            gates.update(exp.get("gates", []))
            steps = [r["step"] for r in exp["rows"] if r["lot"] == key]
        else:
            continue
        for step in steps:
            pending[step].append(exp_id)
    cursor = lot["cursor"]
    timeline = []
    clock = max(now, lot.get("ready_ms") or now)
    blocked = bool(
        (not jobs and pending)
        or (lot["plan_rev"] != "FULL" and not lot["snapshot"] and not jobs)
        or lot["holds"]
        or lot["state"] in ("STORED", "INTERRUPTED", "AT_SORTER", "PR_REVIEW", "PARTIAL_END")
        or lot.get("sorting")
        or lot.get("disposition")
        or lot.get("wait")
        in (
            "Q_SPLIT_REQUIRED",
            "FAB_OUT",
            "RECEIPT",
            "PM_REQUIRED",
            "TRIAL_APPROVAL",
            "DUMMY_REQUIRED",
            "Q_REVIEW",
        )
    )
    for i, step in enumerate(lot["steps"]):
        job = jobs[i] if jobs else {}
        spec = master.steps[step]
        ids = owners(s, job)
        row = {
            "index": i,
            "step": step,
            "action": spec["action_ko"],
            "state": job.get("state", "PLANNED"),
            "tool": job.get("tool"),
            "recipe": job.get("recipe", spec["recipe"]),
            "start": job.get("start_ms"),
            "end": job.get("end_ms"),
            "experiments": ids,
            "pending": sorted(set(pending[step])) if i >= cursor else [],
            "visit": job.get("visit", 1),
            "cohort": job.get("cohort"),
            "cost": 0,
            "wait": 0,
        }
        timeline.append(row)
        if i < cursor or row["state"] in ("CANCELLED", "DONE"):
            continue
        if row["pending"] or step in gates or job.get("lock"):
            blocked = True
        params = job["params"] if job else master.recipe(step, {}, s.get("settings"))[1]
        qty = 1 if job.get("rework") else len(job.get("batch_uids", lot["uids"]))
        options = []
        if not qty:
            blocked = True
            continue
        for tool in [row["tool"]] if row["tool"] else job.get("tools", spec["choices"].split("|")):
            asset = s["equipment"].get(tool)
            if not asset or asset["status"] not in ("IDLE", "RUN") or asset.get("unavailable"):
                continue
            length = duration(master, step, params, tool, asset, qty)[0]
            start = clock
            if row["start"] is not None:
                pauses = sum(
                    g.get("resumed_ms", now) - g["ms"] for g in job.get("interruptions", [])
                )
                length = max(0, ends.get(job["id"], row["start"] + length + pauses) - now)
            else:
                start = max(start, ends.get(asset["job"], 0))
                for a, b in sorted(asset["pm"]):
                    if start < b and start + length > a:
                        start = b
            options.append((start + length, tool, length, start - clock))
        if not options:
            blocked = True
            row["unavailable"] = True
            continue
        clock, row["candidate"], row["cost"], row["wait"] = min(options)
        if not blocked:
            row["eta"] = clock
    done = lot["state"] == "DONE"
    end = max((r["end"] for r in timeline if r["end"] is not None), default=None)
    if lot["lifecycle"] == "TRANSFERRED":
        end = next(
            (
                order["end_ms"]
                for order in s.get("sorts", {}).values()
                if order["status"] == "DONE" and key in order["sources"]
            ),
            end,
        )
    return {
        "lot": key,
        "ms": now,
        "cursor": cursor,
        "steps": timeline,
        "blocked": blocked and not done,
        "eta": end if done else None if blocked or cursor >= len(timeline) else clock,
        "done": done,
        "remaining": sum(r["cost"] for r in timeline),
    }


def record_change(add, lot, exp_id, step, c, detail):
    fields = {"experiment": [exp_id], "step": step}
    add(
        c["ms"],
        "변경 신청",
        lot,
        actor=c.get("author", c.get("actor")),
        detail=detail + " · " + c["reason"],
        **fields,
    )
    if c.get("approval") and c["status"] != "CONFIRMED":
        approval = c["approval"]
        add(approval["ms"], "변경 승인", lot, actor=approval["actor"], detail=detail, **fields)
    add(
        c.get("closed_ms"),
        "변경",
        lot,
        actor=c.get("closed_by"),
        detail=c["status"] + " · " + detail,
        **fields,
    )


def wafer(master, db, s, uid):
    w = lineage.inventory(s)["wafers"].get(uid)
    require(w, "NOT_FOUND", 404)
    now = s["ms"]
    events = []

    def add(ms, kind, lot, **fields):
        if ms is not None and ms <= now:
            events.append(dict(ms=ms, kind=kind, lot=lot, **fields))

    for key in w["path"]:
        lot = s["lots"][key]
        for name in lot["jobs"]:
            j = s["jobs"][name]
            if j["start_ms"] is None or uid not in j.get("slot_map", {}):
                continue
            if uid not in j.get("batch_uids", [uid]) or (
                j.get("rework") and j["target_uid"] != uid
            ):
                continue
            spans = [
                (unit, a, b)
                for unit, op, a, b, target, process in utilization.spans(master, j, now)
                if process and target in (None, uid) and a < b
            ]
            units = list(dict.fromkeys(unit for unit, _, _ in spans))
            rights = j.get("lot_eps", {}).get(uid, [])
            add(
                j["start_ms"],
                "재작업" if j.get("rework") else "공정",
                key,
                step=j["step"],
                job=name,
                action=master.steps[j["step"]]["action_ko"],
                tool=j.get("tool"),
                chambers=units,
                source="PVD 이력" if "cluster" in j else "시간 모델",
                process_start=min((a for _, a, _ in spans), default=None),
                end=j["completed"].get(uid),
                lot_end=j.get("end_ms"),
                recipe=j["recipe"],
                params=j["params"],
                experiment=owners(s, j, uid),
                eps=rights or ([j["eps"]] if j["eps"] else []),
                attempt=j.get("attempt", 1),
                visit=j.get("visit", 1),
                status=j["state"],
            )
        for h in s["holds"].values():
            if h["target"] == key and (not h.get("uid") or h["uid"] == uid):
                add(
                    h["placed_ms"],
                    "보류",
                    key,
                    detail=h["code"],
                    actor=h["actor"],
                    end=h["released_ms"],
                )
        for rec in s.get("dispositions", {}).values():
            if rec.get("uid") == uid and rec["lot"] == key:
                add(
                    rec.get("executed_ms", rec.get("ms")),
                    "처분",
                    key,
                    detail=rec["status"],
                    actor=rec.get("operator"),
                )
    for order in s.get("sorts", {}).values():
        if order["status"] != "DONE":
            continue
        for dest in order["destinations"]:
            if uid in dest["slot_map"]:
                source = next(
                    k for k, original in order["original"].items() if uid in original["slot_map"]
                )
                add(
                    order["end_ms"],
                    "재편",
                    dest["id"],
                    actor=order["actor"],
                    tool=order["tool"],
                    detail=f"{order['op']} · {source} → {dest['id']} · Slot {dest['slot_map'][uid]}",
                )
    decisions = defaultdict(list)
    for ms, actor, op, target in db.execute(
        "SELECT ms,actor,op,target FROM audit WHERE run=? AND code='OK' "
        "AND op IN ('SUBMIT','RETURN','CANCEL') ORDER BY position",
        (s["id"],),
    ):
        decisions[target].append((ms, actor, op))
    for e in s["experiments"].values():
        original = (e.get("versions") or [e])[0]
        relevant = [row for row in original.get("rows", []) if uid in row.get("target", [])]
        if relevant:
            key = relevant[0]["lot"]
            revision = original["plan_rev"]
            if e.get("history"):
                revision = e["history"][0]["version"] - 1
            if e.get("requested_ms") is not None:
                add(
                    e["requested_ms"],
                    "신청",
                    key,
                    experiment=[e["id"]],
                    actor=e["pi"],
                    detail=e["title"],
                )
            for ms, actor, op in decisions[e["id"]]:
                if op != "SUBMIT" and e["status"] not in ("RETURNED", "CANCELLED"):
                    continue
                add(
                    ms,
                    {"SUBMIT": "신청", "RETURN": "반려", "CANCEL": "취소"}[op],
                    key,
                    experiment=[e["id"]],
                    actor=actor,
                    detail=e.get("feedback") if op == "RETURN" else e["title"],
                )
            if original.get("approval"):
                approval = original["approval"]
                add(
                    approval["ms"],
                    "승인",
                    key,
                    experiment=[e["id"]],
                    actor=approval["actor"],
                    detail="개정 " + str(revision),
                )
            add(
                original.get("issued_ms"),
                "발행",
                key,
                experiment=[e["id"]],
                actor=original.get("issuer"),
                detail="개정 " + str(revision),
            )
        changes = e.get("trial_history", []) + e.get("history", [])
        if e.get("change"):
            changes.append(e["change"])
        for c in changes:
            for edit in c.get("edits", []):
                if edit["uid"] == uid:
                    detail = f"{edit['before'] or '미지정'} → {edit['after'] or edit['action']}"
                    record_change(add, e["lots"][0], e["id"], edit["step"], c, detail)
            for name in c.get("affected", []):
                job = s["jobs"][name]
                if not any(row["lot"] == job["lot"] for row in relevant):
                    continue
                after = c["after"][name]
                value = after["recipe"] if isinstance(after, dict) else after
                record_change(
                    add,
                    job["lot"],
                    e["id"],
                    job["step"],
                    c,
                    c["before"][name]["recipe"] + " → " + value,
                )
    for pub in s["publications"]:
        if pub["uid"] != uid or pub["published_ms"] > now:
            continue
        bins = pub["bins"]
        valid = bins.get("PASS", 0) + bins.get("FAIL", 0)
        metrics = defaultdict(list)
        if not bins:
            for r in measurements(db, s, pub, now):
                if pub["model"] == p2.MODEL:
                    r = p2.revised(s["lots"][pub["lot"]], r, now)
                if isinstance(r.get("value"), (int, float)) and r.get("quality") != "FAILED":
                    metrics[(r.get("metric", ""), r.get("unit", ""))].append(r["value"])
        add(
            pub["published_ms"],
            "전기검사" if bins else "계측",
            pub["lot"],
            sample=pub["id"],
            step=pub["step"],
            tool=pub["tool"],
            recipe=pub["recipe"],
            count=pub["count"],
            experiment=pub.get("experiments", []),
            bins=bins,
            ratio=bins.get("PASS", 0) / valid if valid else None,
            detail=" · ".join(
                f"{m} {sum(vals) / len(vals):.5g} {unit}" for (m, unit), vals in metrics.items()
            ),
        )
    return {"wafer": w, "ms": now, "events": sorted(events, key=lambda e: e["ms"])}
