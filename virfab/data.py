import io
import json
from collections import Counter

import numpy as np

from . import p2, response
from .physics import DIE_SPEC, VG, current, devices

EFFECT = {
    "M01.01": 1,
    "M02.01": 2,
    "M03.18": 3,
    "M04.02": 4,
    "M05.02": 5,
    "M06.01": 6,
    "M07.06": 7,
    "M08.06": 8,
    "M09.05": 9,
    "M10.01": 10,
    "M11.01": 11,
    "M12.01": 12,
    "M13.08": 13,
    "M14.01": 14,
    "M15.05": 15,
    "M16.01": 16,
    "M17.05": 17,
    "M18.01": 18,
    "M19.01": 19,
    "M20.01": 20,
    "M21.01": 21,
    "M23.01": 23,
}
MEASURE = {
    "M03.19": {"STI": "nm"},
    "M05.03": {"tox": "nm"},
    "M06.02": {"poly": "nm"},
    "M07.09": {"Lg": "μm"},
    "M10.02": {"Rsheet": "Ω/□"},
    "M11.02": {"ILD": "nm"},
    "M12.02": {"cap": "nm"},
    "M14.02": {"Al": "nm", "Ti": "nm", "TiN": "nm"},
    "M15.08": {"loss_obs": "nm"},
    "M16.02": {"ox": "nm", "nit": "nm"},
    "M18.01": {"sspre": "mV/dec", "vtpre": "V", "igpre": "pA"},
    "M21.02": {"sspost": "mV/dec", "vtpost": "V", "igpost": "pA"},
}
SITES = [(0, 0), (12, 0), (-12, 0), (0, 12), (0, -12)]


def encode(obj):
    return json.dumps(
        obj, sort_keys=True, allow_nan=False, ensure_ascii=False, separators=(",", ":")
    )


def save_state(db, run, uid, step, state):
    stream = io.BytesIO()
    # NPZ member order affects the stored bytes even when field values are identical.
    np.savez(stream, **{name: state[name] for name in sorted(state)})
    db.execute("INSERT INTO physical VALUES(?,?,?,?)", (run, uid, step, stream.getvalue()))


def read_state(db, run, uid):
    state = {}
    for (blob,) in db.execute(
        "SELECT fields FROM physical WHERE run=? AND uid=? ORDER BY step", (run, uid)
    ):
        with np.load(io.BytesIO(blob), allow_pickle=False) as data:
            state.update(data)
    return state


def upstream(db, state, model, lot, prior=None):
    prefix = [module for step, module in EFFECT.items() if step < lot["steps"][0]]
    for i, uid in enumerate(lot["uids"]):
        if prior:
            save_state(
                db,
                state["id"],
                uid,
                "INPUT",
                p2.stack(model, state["seed"], lot, uid, prior),
            )
            continue
        physical = {}
        for module in prefix:
            if state.get("response"):
                response.apply(
                    model,
                    physical,
                    module,
                    state["seed"],
                    uid,
                    {"age": 50 + i},
                    state["settings"],
                )
            else:
                model.apply(physical, module, state["seed"], uid, {"age": 50 + i})
        save_state(db, state["id"], uid, "INPUT", physical)


def sites(params):
    positions = list(SITES)
    # Add complete symmetric rings on the die grid without dropping the paired monitor sites.
    for x, y in ((8, 8), (6, 0), (4, 4), (9, 9), (9, 0)):
        if len(positions) >= int(params.get("sites", 5)):
            break
        positions.extend([(x, y), (-y, x), (-x, -y), (y, -x)])
    return positions


def measure(model, step, physical, params=None, *, die_spec=DIE_SPEC):
    rows = []
    if step == "M23.01":
        return devices(physical, model.grid, die_spec=die_spec)
    for field, unit in MEASURE.get(step, {}).items():
        for x, y in sites(params or {}):
            i = model.grid.index((x, y))
            value = float(physical[field][i])
            if field.startswith("ss"):
                value = round(value, 3)
            if field.startswith("vt"):
                value = round(value, 5)
            if unit == "pA" and value < 0.5:
                value = "LT_0.50"
            rows.append(
                {
                    "metric": field,
                    "unit": unit,
                    "value": value,
                    "x_mm": x * 10,
                    "y_mm": y * 10,
                    "quality": "OK",
                }
            )
    if step == "M15.08":
        review = bool(
            np.any(physical["clear"] > physical.get("finish_s", 122))
            or np.any(physical["margin"] <= 0)
        )
        rows.append(
            {
                "metric": "RESIDUE",
                "unit": "enum",
                "value": "REVIEW" if review else "CLEAR",
                "quality": "MODEL_SCREEN",
            }
        )
        if "open_risk" in physical:
            rows[-1].update(
                open_review=int(np.count_nonzero(physical["open_risk"])),
                bridge_review=int(np.count_nonzero(physical["bridge_risk"])),
            )
            if rows[-1]["open_review"] or rows[-1]["bridge_review"]:
                rows[-1]["value"] = "REVIEW"
    return rows, None


def finish_wafer(db, state, model, job, uid, age, *, retry=False, cache=None):
    from . import realism

    step = job["step"]
    carry = {"M03.08": "trench_nm", "M08.01": "screen_s"}.get(step)
    linked = state.get("response") and job.get("model") != p2.MODEL
    added = response.inputs(step, job["params"], state["response"]) if linked else {}
    if added and step not in EFFECT:
        save_state(db, state["id"], uid, job["id"].split("/", 1)[-1], added)
        if cache is not None:
            cache.pop(uid, None)
    dynamic = "rms" in state
    if not dynamic and carry and carry in job["params"]:
        # Persist the applied value until its module response is calculated.
        fields = {carry: float(job["params"][carry])}
        save_state(db, state["id"], uid, step, fields)
        if cache is not None:
            cache.pop(uid, None)
    transition = dynamic and bool(job["params"]) and step not in MEASURE and step not in EFFECT and set(job["params"])!={"extra_ms"}
    if step not in EFFECT and step not in MEASURE and not transition:
        return
    run = state["id"]
    single = job.get("model") == p2.MODEL
    # Engine-local only. Never reuse arrays after a commit, rollback, or reinstallation.
    if single:
        cache = None
    physical = cache.pop(uid, None) if cache is not None else None
    if physical is None:
        physical = read_state(db, run, uid)
    # M18 combines calculation with Inline. A second reading uses the saved device state.
    if transition and not retry:
        from . import parametric
        prior = dict(physical)
        parametric.apply(model,state,job,uid,age,physical)
        delta = {k:v for k,v in physical.items() if k not in prior or prior[k] is not v}
        if delta:
            save_state(db,run,uid,job["id"].split("/",1)[-1],delta)
    if step in EFFECT and not retry:
        if single:
            fields = p2.process(physical, age, float(job["params"]["select"]))
            save_state(db, run, uid, step, fields)
            return
        previous_surface = physical.get("surface20")
        before = set(physical)
        params = dict(job["params"], age=age)
        if not dynamic:
            realism.inputs(job, age, params)
        if dynamic:
            from . import parametric
            params = parametric.apply(model,state,job,uid,age,physical)
        elif linked:
            physical.update(added)
            response.apply(
                model,
                physical,
                EFFECT[step],
                state["seed"],
                uid,
                params,
                state["settings"],
            )
        else:
            model.apply(physical, EFFECT[step], state["seed"], uid, params)
        realism.response(state, job, age, uid, physical)
        if job.get("rewash_of"):
            # A second wash acts on the surviving particles. Keep the first visit immutable.
            physical["surface20"] = previous_surface & (
                np.random.default_rng(
                    realism.rng(state, job["id"], uid, "wash").getrandbits(64)
                ).random(len(model.grid))
                < (1 - float(params.get("removal_pct", 90)) / 100)
            )
        fields = {k: physical[k] for k in physical.keys() - before}
        if job.get("rewash_of"):
            fields["surface20"] = physical["surface20"]
        save_state(db, run, uid, step + ("~wash" if job.get("rewash_of") else ""), fields)
    if cache is not None and step != "M23.01":
        # Match np.load's 0-dimensional arrays even for scalar model outputs.
        cache[uid] = {name: np.asarray(value) for name, value in physical.items()}
        if len(cache) > 512:
            cache.popitem(last=False)
    if step not in MEASURE and step != "M23.01":
        return
    if single:
        lot = state["lots"][job["lot"]]
        source = next(
            state["jobs"][k]
            for k in lot["jobs"]
            if state["jobs"][k]["step"] == "M15.05" and uid in state["jobs"][k]["completed"]
        )
        failed = lot["snapshot"].get("fail_uid") == uid
        rows = p2.measure(model, state["seed"], physical, uid, failed, retry)
        curves = None
    else:
        rows, curves = measure(model, step, physical, job["params"], die_spec=state.get("die_spec", 1))
        if retry:
            rows = [r for r in rows if r["metric"] != "RESIDUE"]
        realism.readings(state, job, uid, age, rows, retry)
    metadata = {
        "uid": uid,
        "lot": job["lot"],
        "job": job["id"],
        "step": step,
        "tool": job["tool"],
        "eps": job["eps"],
        "experiment": job["experiment"],
        "experiments": job.get("owners", [job["experiment"]] if job["experiment"] else []),
        "recipe": job["recipe"],
        "model": job["model"],
        "attempt": 1,
        "measured_ms": state["ms"],
        "arrived_ms": state["ms"],
    }
    if dynamic:
        metadata.update(response=state["rms"]["model"],condition_hash=job["condition_hash"])
    if linked:
        metadata.update(response=state["response"], settings=state["settings"])
    if state["lots"][job["lot"]].get("trial_ids"):
        from .lot_trials import trace

        rights = trace(state, state["lots"][job["lot"]], uid)
        if rights:
            names = list(dict.fromkeys(state["eps"][k]["issue"] for k in rights))
            metadata.update(
                trial_eps=rights,
                trial_jobs=[state["lots"][job["lot"]]["trial_jobs"][k][uid] for k in rights],
                experiments=names,
                experiment=names[0],
            )
    for field in ("group_id", "visit", "source_lot", "position"):
        if field in job:
            metadata[field] = job[field]
    obs = f"{job['id']}/{uid}"
    if job.get("tool_effect") and not single:
        effect = job["tool_effect"]
        metadata.update(
            offset_pct=realism.offset(effect, age),
            equipment_age=age,
            excursion="NONE" if retry else effect["event"],
        )
    if retry and not single:
        obs += "/retry"
        metadata.update(retry_of=state["lots"][job["lot"]]["inline_queue"][0]["id"], attempt=2)
    if single:
        metadata.update(
            arm=source["arm"],
            prior=lot["snapshot"]["prior"],
            etch_recipe=source["recipe"],
            etch_eps=next(iter(source.get("lot_eps", {}).get(uid, [])), source["eps"]),
            etch_tool=source["tool"],
            chamber="CH1",
            age=source["age"] + source.get("batch_uids", lot["uids"]).index(uid),
        )
        if retry:
            obs += "/retry"
            metadata["retry_of"] = lot["remeasure"]["id"]
    for i, row in enumerate(rows):
        row["obs_id"] = p2.observation_id(obs, i) if single else f"{obs}/{i}"
    return record_sample(
        db,
        run,
        obs,
        uid,
        step,
        encode(metadata),
        encode(rows),
        curves.tobytes() if curves is not None else None,
        len(rows),
    )


def record_sample(db, run, obs, uid, step, meta, rows, curves, count):
    payload = (uid, step, meta, rows, curves, count)
    inserted = db.execute(
        "INSERT INTO samples VALUES(?,?,?,?,?,?,?,?,NULL) ON CONFLICT(run,id) DO NOTHING",
        (run, obs, *payload),
    )
    if inserted.rowcount:
        return obs
    saved = db.execute(
        "SELECT uid,step,meta,data,curves,n FROM samples WHERE run=? AND id=?",
        (run, obs),
    ).fetchone()
    if tuple(saved) != payload:
        raise ValueError("SOURCE_MISMATCH")
    return None


def publish(db, state, obs):
    run, ms = state["id"], state["ms"]
    rows, metadata = db.execute(
        "UPDATE samples SET published=? WHERE run=? AND id=? AND published IS NULL RETURNING data,meta",
        (ms, run, obs),
    ).fetchone()
    data = json.loads(rows)
    meta = json.loads(metadata)
    bins = Counter(r["bin"] for r in data if "bin" in r)
    state["publications"].append(dict(meta, id=obs, published_ms=ms, count=len(data), bins=bins))
    return any(r.get("value") == "REVIEW" for r in data), any(
        r.get("quality") == "FAILED" for r in data
    )


def curve(db, run, obs, index, ms, model):
    sample = db.execute(
        "SELECT uid,curves FROM samples WHERE run=? AND id=? AND published<=?",
        (run, obs, ms),
    ).fetchone()
    if not sample or not sample[1] or not 0 <= index < len(model.grid):
        return None
    values = np.frombuffer(sample[1]).reshape(-1, len(VG))[index]

    def visible(array):
        return [
            None if not np.isfinite(i) else "LT_0.50" if abs(i) < 0.5e-12 else float(i)
            for i in array
        ]

    result = {"vg_V": VG.tolist(), "id_A": visible(values), "vd_V": 0.05}
    if index == model.center:
        s = read_state(db, run, sample[0])
        vd = np.linspace(0, 5, 51)
        result["output"] = {
            "vd_V": vd.tolist(),
            "id_A": {g: visible(current(s, g, vd, index=index)) for g in range(1, 6)},
        }
        result["body"] = {b: visible(current(s, VG, 0.05, b, index=index)) for b in (0, 1, 2)}
    return result


def summary(publications):
    counts = Counter()
    for item in publications:
        counts.update(item["bins"])
    total = counts["PASS"] + counts["FAIL"]
    return {
        "bins": counts,
        "valid": total,
        "yield_ratio": counts["PASS"] / total if total else None,
    }
