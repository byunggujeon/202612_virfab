"""Read-only, opt-in reference mode. No imports of this module from the server."""

import csv
import hashlib
import io
import json
from collections import Counter
from zipfile import ZipFile

import numpy as np

from virfab.master import ARCHIVE, Master, rows
from virfab.physics import Model, devices


def fixture(name):
    with ZipFile(ARCHIVE) as package:
        return rows(package.read(f"fixtures/{name}.csv"))


def verify_archive():
    with ZipFile(ARCHIVE) as package:
        manifest = rows(package.read("manifest.csv"))
        assert set(package.namelist()) == {r["path"] for r in manifest} | {"manifest.csv"}
        for entry in manifest:
            path = entry["path"]
            data = package.read(path)
            assert len(data) == int(entry["bytes"])
            assert hashlib.sha256(data).hexdigest() == entry["sha256"]
            if path.endswith(".json"):
                json.loads(data)
            if path.endswith(".csv"):
                reader = csv.reader(io.StringIO(data.decode("utf-8-sig")))
                width = len(next(reader))
                assert all(len(row) == width for row in reader), path
        return len(manifest)


def f08(case):
    model = Model(Master().grid)
    temps = {r["wafer_id"]: float(r["slot_est_C"]) for r in fixture("M21_Paired_Monitor")}
    main = sorted(
        (r for r in fixture("intervals") if r["case"] == "MET" and r["op"] == "MAIN"),
        key=lambda r: int(r["a"]),
    )
    age = {row["w"]: i + 50 for i, row in enumerate(main)}
    counts = Counter()
    checks = {(r["uid"], r["field"]): r for r in fixture("F08_checkpoints") if r["case"] == case}
    mismatches = []
    checked = 0
    for row in sorted(fixture("trace"), key=lambda r: int(r["root_slot"])):
        w, uid = row["wafer"], row["uid"]
        params = {
            5: {"tox_nm": 84 if case == "OX84" else 80},
            10: {"soak_s": 45 if case == "RTA45" else 30},
            15: {"age": age[w], "select": 0.95 if case == "SELECT" else 1},
            16: {"condition": "LOW" if case == "LOW16" else row["M16_condition"]},
            17: {"condition": row["M17_condition"]},
            21: {"temp_C": temps.get(w), "gas": "FGA" if case == "FGA" else row["gas"]},
        }
        state = {}
        for m in [*range(1, 22), 23]:
            if w == "W25" and m > 15:
                break
            hit = model.center if w == "W04" and case == "PARTICLE" else None
            model.apply(
                state, m, 81220, uid, params.get(m, {}), root_slot=int(row["root_slot"]), hit=hit
            )
        for field, value in state.items():
            expected = checks.get((uid, field))
            if expected:
                arr = np.broadcast_to(value, len(model.grid)).astype(float)
                for col, number in zip(
                    ("center", "avg", "minimum", "maximum"),
                    (arr[model.center], arr.mean(), arr.min(), arr.max()),
                ):
                    checked += 1
                    if abs(number - float(expected[col])) > 5.1e-8:
                        mismatches.append((uid, field, col, number, expected[col]))
        if w == "W25":
            continue
        failed = [(-8, 4)] if w in ("W01", "W13", "W24") else []
        result, _ = devices(state, model.grid, reference=True, failed=failed, die_spec=1)
        counts.update(r["bin"] for r in result)
        if w == "W04":
            center = (round(float(state["Lg"][model.center]), 4), result[model.center]["reasons"])
    return {
        "counts": counts,
        "center": center,
        "checked": checked,
        "mismatches": len(mismatches),
        "first": mismatches[:1],
    }


def replay_load(cells, cycles=1, holds=None):
    with ZipFile(ARCHIVE) as z:
        jobs = json.loads(z.read("fixtures/loads.json"))
    ready = [(n * 43200000 + j["arrive"], j["lot"], j) for n in range(cycles) for j in jobs]
    free = [0] * cells
    result = []
    while ready:
        earliest = min(max(t, (holds or {}).get(name, 0)) for t, name, _ in ready)
        now = max(earliest, min(free))
        index = next(i for i, f in enumerate(free) if f <= now)
        pending = next(
            row for row in ready if row[0] <= now and (holds or {}).get(row[1], 0) <= now
        )
        ready.remove(pending)
        _, name, job = pending
        free[index] = now + job["busy"]
        result.append((name, now, free[index], [now + x for x in job["done"]]))
    return result


def reference_tests(check):
    from virfab.analysis import classify_inspection, group_means, paired_ss
    from virfab.batch import rewash_review
    from virfab.physics import NITRIDE_NM

    print("Manifest", verify_archive())
    check(84, rewash_review(938.5, 0.9), {"remaining_nm": 937.6, "decision": "BLOCK"})
    check(82, (NITRIDE_NM, 601.5 <= NITRIDE_NM <= 661.1), (630, True))
    trace = {r["uid"]: r for r in fixture("trace")}
    ledger = fixture("route_ledger")
    route = Master().tables["visits"]
    for uid, r in trace.items():
        visits = [v for v in ledger if v["uid"] == uid]
        expected = [v for v in route if r["wafer"] != "W25" or v["module"] <= "M15"]
        assert [(v["module"], v["group"]) for v in visits] == [
            (str(int(v["module"][1:])), v["group"]) for v in expected
        ]
    check(9, len(ledger), 2678)
    schedule = replay_load(2, holds={"L21-03": 16000000})
    check(21, schedule[2][:2], ("L21-04", 10493600))
    loads = [replay_load(n, 60) for n in range(1, 4)]
    check(
        79,
        [
            (sum(r[2] <= 2592000000 for r in group), sum(len(r[3]) for r in group))
            for group in loads
        ],
        [(259, 1440), (360, 1440), (360, 1440)],
    )
    events = sorted(
        fixture("mes_events"), key=lambda e: tuple(int(e[k]) for k in ("ms", "phase", "seq"))
    )
    times = {int(e["ms"]) for e in events}

    def at(ms):
        return [e["op"] for e in events if int(e["ms"]) == ms]

    check(25, (len(events), len(times), at(8820000)), (262, 191, ["AVAILABLE", "TRACK_IN"]))
    following = min(t for t in times if t > 43785593)
    check(26, (following, at(following)), (43785594, ["WAFER_END", "PUBLISH"]))
    gas = fixture("gas_observations")
    base = [r for r in gas if r["stream"] == "BASE"]

    def bins(rows, ms):
        products = [r for r in rows if r["stage"] == "M23" and int(r["available_ms"]) <= ms]
        return len({r["uid"] for r in products}), Counter(r["status"] for r in products)

    check(60, bins(base, 56546344), (12, {"PASS": 5061, "FAIL": 2389, "HOLD": 2}))
    check(61, (bins(base, 71357494)[0], max(times), events[-1]["op"]), (24, 71387494, "LOT_END"))
    pairs = [("R1", "R2"), ("R3", "R4"), ("R5", "R6")]
    common, effect = paired_ss(base, pairs, trace)
    check(
        62,
        (sum(r["stage"] == "M21" and r["status"] == "OK" for r in base), common, round(effect, 6)),
        (119, [20, 19, 20], -9.871275),
    )
    revision = [r for r in gas if r["stream"] == "REV2"]
    changes = {(r["run"], r["stage"]) for r in revision}
    old = [r for r in base if (r["run"], r["stage"]) in changes]
    check(63, [sum(r["stage"] == key for r in old) for key in ("M21", "M23")], [40, 4968])
    updated = [r for r in base if (r["run"], r["stage"]) not in changes] + revision
    _, effect = paired_ss(updated, pairs, trace)
    check(
        64,
        (*bins(updated, max(times)), round(effect, 6)),
        (24, {"PASS": 9849, "FAIL": 5052, "HOLD": 3}, -9.827725),
    )
    attempts = fixture("met_attempts")
    first = [r for r in attempts if int(r["available_ms"]) <= 25298000]
    check(
        65,
        (len(first), [r["obs_id"] for r in first if r["status"] != "OK"]),
        (624, ["C04-W06-S06-A2"]),
    )
    last = [r for r in attempts if int(r["available_ms"]) <= 26498000]
    means = group_means(
        [dict(r, site=(r["x_mm"], r["y_mm"])) for r in last], ["arm", "lot", "wafer", "site"]
    )
    check(
        66,
        (
            len(last),
            sum(r["status"] == "OK" for r in last),
            round(means["EXP"] - means["REF"], 5),
            "RESIDUE_REQUIRED" if "residue" not in last[0] else "REVIEW",
        ),
        (625, 624, -1.16411, "RESIDUE_REQUIRED"),
    )
    check(
        83,
        Counter(classify_inspection(fixture("M19_Wafer_Observations"))),
        {"existing": 80, "touch": 20, "uncovered": 8, "new": 40},
    )
    legacy = fixture("legacy_Device_results")
    check(
        85,
        Counter(r["hard_bin"] if r["device"] == "NMOS_01" else "CHAR" for r in legacy),
        {"PASS": 9470, "FAIL": 5431, "HOLD": 3, "CHAR": 720},
    )
    expected = {r["measurement_id"] for r in legacy if r["hard_bin"] != "HOLD"}
    with ZipFile(ARCHIVE) as z, z.open("fixtures/legacy_IdVg_linear_A.csv") as f:
        reader = csv.reader(io.TextIOWrapper(f, encoding="utf-8-sig"))
        labels = next(reader)
        ids = [r[0] for r in reader if len(r) == len(labels)]
    check(86, (len(ids), len(labels) - 1, set(ids) == expected), (15621, 201, True))
    cases = {r["case"]: r for r in fixture("summary")}
    computed = {case: f08(case) for case in cases}
    counts = {
        k: [v["counts"][key] for key in ("PASS", "FAIL", "HOLD")] for k, v in computed.items()
    }
    expected = {
        k: [int(row[key]) for key in ("passed", "failed", "held")] for k, row in cases.items()
    }
    check(53, (counts, sum(v["mismatches"] for v in computed.values())), (expected, 0))
    check(
        55,
        (computed["BASE"]["center"], computed["PARTICLE"]["center"]),
        ((9.7778, []), (13.2778, ["ION"])),
    )
