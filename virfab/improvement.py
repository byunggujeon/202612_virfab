"""Yield experiment planning. Simulations use a separate, deterministic virtual cohort."""

from collections import defaultdict
from itertools import product

from . import conditions, data, doe, insights, physics, response, study
from .commands import identifier, require

# Starting points for a screening experiment in this simulator, not validated improvements.
SUGGESTIONS = {
    "SS": [
        ("M21.01", "gas=FGA", "열처리 분위기에 따른 손상 회복률과 SS 변화를 비교합니다."),
        ("M16.01", "condition=LOW", "보호막 적층 중 플라즈마 손상을 줄이는 조건입니다."),
        ("M17.05", "condition=LOW", "Pad 개방 손상과 보호막 적층 조건의 상호작용을 확인합니다."),
    ],
    "IG": [
        ("M02.01", "removal_pct=96", "초기 입자 제거율과 매몰 입자에 따른 누설을 비교합니다."),
        ("M21.01", "gas=FGA", "손상 회복에 따른 게이트 누설 변화를 확인합니다."),
        ("M05.02", "tox_nm=84", "산화막 두께가 Ig와 Ion에 미치는 영향을 함께 봅니다."),
    ],
    "IOFF": [
        ("M20.01", "removal_pct=96", "최종 세정 후 잔류 입자에 따른 Ioff 변화를 비교합니다."),
    ],
    "ION": [
        ("M07.06", "Lg_um=9.8", "유효 채널 길이가 짧아졌을 때 Ion과 Ioff를 함께 확인합니다."),
        ("M10.01", "soak_s=45", "활성화 시간에 따른 유효 채널 길이와 저항 변화를 봅니다."),
        ("M21.01", "gas=FGA", "손상 회복에 따른 이동도와 Ion 변화를 봅니다."),
    ],
    "VTH": [
        (
            "M04.02",
            "dose_pct=98",
            "채널 주입량을 낮춘 조건입니다. Vth가 낮으면 반대 방향도 비교하세요.",
        ),
        ("M05.02", "tox_nm=82", "Gate 산화막 두께 변경 후 Vth와 SS를 함께 확인합니다."),
    ],
}
COHORT = 4


def options(master):
    return {
        k: v
        for k, v in master.variants.items()
        if v["effect"] in (conditions.PHYSICS, conditions.BOTH)
        and v["override"].split("=", 1)[1] != v["nominal"]
        and master.flows.get("FULL", []).count(v["step"]) == 1
    }


def diagnosis(master, report):
    variants = options(master)
    f = report["filters"]
    reason = f["reason"]
    count = next((r["count"] for r in report["reasons"] if r["reason"] == reason), 0)
    vth_center = sum(physics.DIE_LIMITS[report["die_spec"]]["vth_V"]) / 2
    hints = []
    for step, override, why in SUGGESTIONS.get(reason, []) if count else []:
        if step == "M04.02" and (report["totals"]["vth_V"] or 0) < vth_center:
            override = "dose_pct=102"
            why = "채널 주입량을 높인 조건입니다. Vth가 높으면 반대 방향도 비교하세요."
        recipe = next(
            (k for k, v in variants.items() if v["step"] == step and v["override"] == override),
            None,
        )
        if recipe:
            hints.append({"step": step, "recipe": recipe, "why": why})
    return {
        "options": list(variants),
        "suggestions": hints,
        "affected": count,
        "cohort": COHORT,
        "reason": reason,
    }


def simulate(s, master, model, changes, index):
    # No physical state, real UIDs, unpublished readings or scheduling data from the Run.
    uid = f"@screen/{index}"
    physical = {}
    for step in master.flows["FULL"]:
        params = master.recipe(step, changes, s.get("settings"))[1]
        if s.get("response"):
            physical.update(response.inputs(step, params, s["response"]))
        carry = {"M03.08": "trench_nm", "M08.01": "screen_s"}.get(step)
        if carry and carry in params:
            physical[carry] = float(params[carry])
        if step not in data.EFFECT:
            continue
        params["age"] = 50 + index
        args = (physical, data.EFFECT[step], s["seed"], uid, params)
        if s.get("response"):
            response.apply(model, *args, s["settings"])
        else:
            model.apply(*args)
    raw, _ = physics.devices(physical, model.grid, die_spec=s.get("die_spec", 1))
    return {"lot": "screen", "uid": uid, **insights.dies(raw)}


def summary(rows, reason):
    totals = insights.summarize(rows)
    return {
        **totals,
        "failure_pct": insights.failure_rate(rows, reason),
        "failures": {r["reason"]: r["count"] for r in insights.breakdown(rows, totals)},
    }


def validate_changes(master, changes):
    variants = options(master)
    require(
        isinstance(changes, dict)
        and 1 <= len(changes) <= 3
        and all(
            identifier(v) and v in variants and variants[v]["step"] == k for k, v in changes.items()
        ),
        "DOE_LEVELS",
    )


def screen(s, master, model, q):
    require(set(q) == {"changes", "reason", "target"})
    changes, reason, target = q["changes"], q["reason"], q["target"]
    validate_changes(master, changes)
    require(reason in insights.REASONS and type(target) in (int, float) and 0 <= target <= 100)
    require(
        [step for step in master.flows["FULL"] if step in data.EFFECT] == list(data.EFFECT),
        "INVALID_PLAN",
    )
    steps = sorted(changes, key=master.flows["FULL"].index)
    rows = []
    for bits in product((False, True), repeat=len(steps)):
        recipe = {k: changes[k] for k, on in zip(steps, bits) if on}
        samples = [simulate(s, master, model, recipe, i) for i in range(COHORT)]
        r = summary(samples, reason)
        base = rows[0] if rows else r
        yields = [w["yield_pct"] for w in samples]
        gains = [insights.change(y, v) for y, v in zip(yields, base.get("yields", yields))]
        rows.append(
            {
                "combination": len(rows) + 1,
                "changes": recipe,
                **r,
                "delta_pp": insights.change(r["yield_pct"], base["yield_pct"]),
                "delta_failure_pp": insights.change(r["failure_pct"], base["failure_pct"]),
                "yields": yields,
                "improved": sum(x is not None and x > 0 for x in gains),
                "worse": [
                    key for key, n in r["failures"].items() if n > base["failures"].get(key, 0)
                ],
                "meets": r["yield_pct"] >= target if r["yield_pct"] is not None else None,
            }
        )
    ranked = sorted(
        rows,
        key=lambda r: (
            -(r["yield_pct"] if r["yield_pct"] is not None else -1),
            r["failure_pct"] if r["failure_pct"] is not None else 101,
            len(r["changes"]),
        ),
    )
    return {
        "run": s["id"],
        "base_model": s["model"],
        "die_spec": s.get("die_spec", 1),
        "model": s.get("response") or s["model"],
        "seed": s["seed"],
        "settings": s.get("settings", {}),
        "master_rev": s["master_rev"],
        "equipment_model": "장비 편차·Drift·고장·공정 이상 제외, 초기 누적량 50장",
        "steps": steps,
        "reason": reason,
        "target": target,
        "cohort": COHORT,
        "rows": ranked,
    }


def plan(s, master, q):
    require(set(q) == {"changes", "lot", "seed", "repeats", "start"})
    changes = q["changes"]
    validate_changes(master, changes)
    spec = q["lot"]
    require(
        isinstance(spec, dict)
        and (
            set(spec) == {"id", "slot_rev"}
            or (spec.get("profile") == "FULL" and spec.get("prior") is False)
        )
    )
    factors = {step: [master.steps[step]["recipe"], value] for step, value in changes.items()}
    result = doe.preview(
        s,
        master,
        {
            "lot": spec,
            "factors": factors,
            "shuffle": True,
            **{k: q[k] for k in ("seed", "repeats", "start")},
        },
    )
    if "id" in spec:
        lot = s["lots"][spec["id"]]
        require("M23.01" in lot.get("trial_route", lot["steps"]), "INVALID_PLAN")
    return result


def equipment_trace(path, uid, steps):
    """Use completed visits only. Today's tool settings may differ from the recorded ones."""
    traces = []
    for job in path:
        effect = job.get("tool_effect", {})
        event = effect.get("event", "NONE")
        interruptions = sum(
            item["ms"] <= job["completed"][uid] for item in job.get("interruptions", [])
        )
        rewash = bool(job.get("rewash_of"))
        if (
            job["step"] not in steps
            and job["step"] != "M23.01"
            and not (interruptions or rewash or event != "NONE")
        ):
            continue
        traces.append(
            {
                "step": job["step"],
                "job": job["id"],
                "tool": job["tool"],
                "offset_pct": job.get("wafer_offsets", {}).get(uid),
                "event": event,
                "magnitude": effect.get("magnitude") if event != "NONE" else None,
                "interruptions": interruptions,
                "rewash": rewash,
            }
        )
    return traces


def verification(s, master, report):
    """Compare only UIDs explicitly assigned at every factor of the issued Lot experiment."""
    exp = s["experiments"].get(report["filters"].get("experiment"))
    ms = report["as_of_ms"]
    if not exp or not exp.get("lot_scope"):
        return None
    version = next(
        (v for v in [exp, *reversed(exp.get("versions", []))] if v.get("issued_ms", ms + 1) <= ms),
        None,
    )
    if not version or not version["rows"]:
        return None
    steps = sorted({r["step"] for r in version["rows"]})
    por = tuple(master.steps[k]["recipe"] for k in steps)
    expected = defaultdict(dict)
    for r in version["rows"]:
        for uid in r["target"]:
            expected[uid][r["step"]] = r["recipe"]
    assigned = defaultdict(list)
    matched = defaultdict(list)
    audit = []
    observed = {w["uid"]: w for w in report["wafers"]}
    for uid, recipes in sorted(expected.items()):
        key = tuple(recipes.get(k) for k in steps)
        w = observed.get(uid)
        path = list(study.visits(s, s["lots"][w["lot"]], uid, w["published_ms"])) if w else []
        actual = {j["step"]: j["recipe"] for j in path if j["step"] in steps}
        other = {k: v for k, v in w["changes"].items() if k not in steps} if w else {}
        if None in key:
            status = "배정 불완전"
        else:
            assigned[key].append(uid)
            if not w:
                status = "조회 범위 내 결과 없음"
            else:
                if actual != recipes:
                    status = "실행 조건 불일치"
                elif not w["valid"]:
                    status = "유효 Die 없음"
                else:
                    matched[key].append(w)
                    status = "일치"
        audit.append(
            {
                "uid": uid,
                "expected": recipes,
                "actual": actual,
                "other": other,
                "equipment": equipment_trace(path, uid, steps),
                "status": status,
                "yield_pct": w["yield_pct"] if w else None,
                "sample": w["sample"] if w else None,
            }
        )
    base = matched.get(por, [])
    base_yield = insights.summarize(base)["yield_pct"]

    def yields(items):
        return [w["yield_pct"] for w in items]

    rows = []
    for key, uids in sorted(assigned.items(), key=lambda item: item[0] != por):
        items = matched[key]
        r = summary(items, report["filters"]["reason"])
        p, method = (
            insights.permutation(yields(base), yields(items)) if key != por else (None, "기준")
        )
        rows.append(
            {
                "recipes": dict(zip(steps, key)),
                "por": key == por,
                "planned": len(uids),
                **r,
                "delta_pp": insights.change(r["yield_pct"], base_yield),
                "p": p,
                "method": method,
            }
        )
    return {
        "steps": steps,
        "version": version["plan_rev"],
        "planned": len(expected),
        "matched": sum(len(v) for v in matched.values()),
        "other": sum(bool(r["other"]) for r in audit),
        "rows": rows,
        "audit": audit,
        "baseline": len(base),
        "incident_wafers": sum(
            any(t["event"] != "NONE" or t["interruptions"] or t["rewash"] for t in r["equipment"])
            for r in audit
        ),
    }


def report(db, s, master, filters, ms):
    result = insights.report(db, s, master, filters, ms)
    result["diagnosis"] = diagnosis(master, result)
    result["verification"] = verification(s, master, result)
    return result


def export(db, s, master, model, request):
    """Recompute all sheets in one database snapshot, including the published cutoff."""
    require(set(request) == {"filters", "target", "screen", "plan"})
    filters = request["filters"]
    target = request["target"]
    require(isinstance(filters, dict) and type(target) in (int, float) and 0 <= target <= 100)
    ms = filters.get("as_of", s["ms"])
    require(type(ms) is int and 0 <= ms <= s["ms"], "FUTURE_DATA")
    results = report(db, s, master, filters, ms)
    screening = assignment = None
    settings = request["screen"]
    design = request["plan"]
    if settings is not None:
        require(
            isinstance(settings, dict)
            and settings.get("target") == target
            and settings.get("reason") == results["filters"]["reason"]
        )
        screening = screen(s, master, model, settings)
    if design is not None:
        require(screening and isinstance(design, dict))
        assignment = plan(s, master, design)
        require(all(settings["changes"].get(k) == v for k, v in design["changes"].items()))
    return workbook(results, screening, assignment, request)


def workbook(report, screen_result, assignment, request):
    """Keep observed results and hypothetical combinations in separate sheets."""
    d = report["diagnosis"]
    sheets = {
        "조회 기준": [
            {
                "run": report["run"],
                **report["filters"],
                "target_pct": request["target"],
                "note": "실제 수율은 공개된 M23 기준. 모의 수율은 별도의 가상 Wafer로 계산.",
            }
        ],
        "실측 요약": [report["totals"]],
        "Die Spec": [report["spec"]],
        "실측 불량": report["reasons"],
        "제안 조건": d["suggestions"],
    }

    def flat(row):
        return {k: data.encode(v) if isinstance(v, (dict, list)) else v for k, v in row.items()}

    if screen_result:
        sheets["모의 조건"] = [flat({k: v for k, v in screen_result.items() if k != "rows"})]
        sheets["모의 비교"] = [flat(row) for row in screen_result["rows"]]
    if assignment:
        sheets["배정 조건"] = [flat(request["plan"])]
        sheets["배정 미리보기"] = [flat(row) for row in assignment["assignments"]]
    review = report["verification"]
    if review:
        sheets["발행 대조"] = [
            flat({k: v for k, v in review.items() if k not in ("rows", "audit")})
        ]
        sheets["실측 조합"] = [
            flat(
                {
                    **row,
                    "meets": row["yield_pct"] >= request["target"]
                    if row["yield_pct"] is not None
                    else None,
                }
            )
            for row in review["rows"]
        ]
        sheets["UID 대조"] = [
            flat({k: v for k, v in row.items() if k != "equipment"}) for row in review["audit"]
        ]
        sheets["장비 이력"] = [
            {"uid": row["uid"], **visit} for row in review["audit"] for visit in row["equipment"]
        ]
    return study.workbook(sheets)
