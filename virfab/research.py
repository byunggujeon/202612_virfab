"""Restricted bearer projections. Only same-scope parametric runs are reachable."""

from . import inline, parameters
from .commands import require

OPS = {
    "ENABLE_RECIPE",
    "APPLY_LOT",
    "AUTO_ALLOCATE",
    "APPROVE",
    "ISSUE",
    "RELEASE_LOT",
    "ADVANCE",
    "STEP",
    "REVISE",
    "CO_APPROVE",
    "REQUEST_CANCEL",
    "CONFIRM_CANCEL",
    "RETURN",
    "CANCEL",
    "REOPEN",
    "RETRY_INLINE",
    "CREATE_LOT",
    "IMPORT_STATE",
    "PLAY",
    "PAUSE",
    "RATE",
}
READ = {
    "",
    "clock",
    "lots",
    "jobs",
    "eps",
    "experiments",
    "equipment",
    "holds",
    "masters",
    "observations",
    "results",
    "m23-summary",
    "yield",
    "statistics",
    "inline",
    "doe",
    "parameter-catalog",
    "recipes",
    "trace",
    "journey",
    "wafer",
}
FIELDS = {
    "equipment": "id status job rev",
    "holds": "id lot code status released_ms ms",
    "lots": "id rev state plan_rev lifecycle steps cursor slot_rev slot_map uids holds jobs trial_ids carrier",
    "experiments": "id rev status change title objective scope lots rows plan_rev slot_rev slots hash approval issuer issued_ms lot_revs rights requested_ms",
    "jobs": "id lot state rev step recipe params condition_hash content_hash por_recipe_id tool tools start_ms completed batch_uids eps lot_eps owners experiment retry_of rewash_of",
    "eps": "id issue lot job step visit_id recipe params condition_hash content_hash por_recipe_id tools slot_map hash issued_ms",
    "publications": "id uid lot step recipe job tool measured_ms published_ms eps trial_eps trial_jobs experiment experiments attempt count bins condition_hash retry_of",
}


def pick(doc, keys):
    return {k: doc[k] for k in keys.split() if k in doc}


def check(db, scope, run):
    require(
        db.execute(
            "SELECT 1 FROM runs WHERE id=? AND json_extract(state,'$.rms.scope')=?", (run, scope)
        ).fetchone(),
        "NOT_FOUND",
        404,
    )


def trace(s, q, ms):
    offset = int(q.get("after", 0))
    limit = int(q.get("limit", 100))
    require(offset >= 0 and 1 <= limit <= 1000)
    items = []
    for j in s["jobs"].values():
        if any(k in q and q[k] != j.get(k) for k in ("step", "lot", "recipe", "condition_hash")):
            continue
        for uid, end in j["completed"].items():
            if end > ms or ("uid" in q and uid != q["uid"]):
                continue
            items.append(
                dict(
                    pick(
                        j,
                        "id lot step tool start_ms recipe params condition_hash content_hash por_recipe_id experiment eps retry_of rewash_of",
                    ),
                    uid=uid,
                    completed_ms=end,
                    trial_eps=j.get("lot_eps", {}).get(uid, []),
                )
            )
    items.sort(key=lambda x: (x["completed_ms"], x["id"], x["uid"]))
    return dict(
        items=items[offset : offset + limit],
        next_cursor=offset + limit if len(items) > offset + limit else None,
        as_of_ms=ms,
    )


def project(endpoint, s, result):
    if endpoint in ("", "clock"):
        out = pick(s, "id rev epoch ms status rate master_rev die_spec")
        for key, keys in FIELDS.items():
            if key != "publications":
                out[key] = {k: pick(v, keys) for k, v in s[key].items()}
        out.update(
            model=parameters.MODEL,
            catalog_rev=s["rms"]["rev"],
            publications=[
                pick(r, FIELDS["publications"])
                for r in s["publications"]
                if r["published_ms"] <= s["ms"]
            ],
        )
        return out
    if endpoint == "masters":
        return dict(
            steps={
                k: pick(v, "step module action_ko recipe choices group mode ordinal")
                for k, v in result["steps"].items()
            },
            flows=result["flows"],
            variants=result["variants"],
            inline=inline.CATALOG,
            die_spec=result["die_spec"],
            spec=result["spec"],
        )
    if endpoint in ("results", "observations", *FIELDS):
        keys = FIELDS.get(endpoint, FIELDS["publications"])
        if endpoint == "observations":
            keys += " obs_id x_mm y_mm x y index metric unit quality value reason bin reasons vth_V ss_mVdec ion_uA ig_pA ioff_pA die"
        return dict(
            pick(result, "as_of_ms next_cursor counts bins valid yield_ratio"),
            items=[pick(row, keys) for row in result["items"]],
        )
    if endpoint == "statistics":
        return pick(
            result,
            "run as_of_ms x y time units trend points histogram summary pair_count correlation reason filters excluded_pairs policy lots",
        )
    if endpoint == "inline":
        columns = "tool recipe condition_hash effective_parameters job chamber basis pm last_pm start_ms completed_ms"
        fields = (
            columns
            + " "
            + " ".join("source_" + k for k in columns.split())
            + " lot uid sample measured_ms published_ms model visit experiments result mean points excluded valid sd min max"
        )
        result["rows"] = [
            dict(
                pick(row, fields),
                raw=[
                    pick(
                        v,
                        "sample obs_id measured_ms published_ms metric unit value quality x_mm y_mm reason retry_of",
                    )
                    for v in row["raw"]
                ],
            )
            for row in result["rows"]
        ]
        return pick(
            result,
            "metric_rev run as_of_ms filters unit rows chart summary groups options lots uids excluded attempts",
        )
    if endpoint == "m23-summary":
        return pick(result, "run as_of_ms filters lots wafers metrics")
    if endpoint == "yield":
        return pick(result, "items as_of_ms group_by source_step metric")
    if endpoint == "doe":
        return result
    raise ValueError("endpoint")
