"""Run reproducible full-route virtual experiments in disposable databases."""

import csv
from itertools import product
from pathlib import Path
from statistics import fmean

from tests.scenario import Scenario
from tests.test_lot_trials import issue, request
from virfab import response, study

ROOT = Path(__file__).resolve().parents[1]


def simulate(label, conditions, step, metric, n=4):
    a = Scenario(seed=101)
    try:
        a.run = label
        a.send(
            "CREATE_RUN",
            args={
                "response": response.VERSION,
                "master_rev": a.store.master.version,
                "mode": "DYNAMIC",
                "seed": 101,
            },
            rev=0,
        )
        a.lot("L", n, "FULL")
        for name, k, v, slots in conditions:
            request(a, name, k, v, slots)
            issue(a, name)
        a.release("L")
        state = a.finish()
        assert state["lots"]["L"]["lifecycle"] == "CLOSED"
        assert state["results"]["valid"] == 621 * n
        return a.get("study", step=step, metric=metric)
    finally:
        a.tmp.cleanup()


def main():
    gate = simulate(
        "GateCD", [("Dose", "M07.02", "M07.02.extra_ms.500@1", range(5, 9))], "M07.02", "ion_uA", 8
    )
    for fmt in ("xlsx", "csv"):
        (ROOT / ("gate_study." + fmt)).write_bytes(study.export(gate, gate["por"], fmt))
    print([(g["recipe"], g["ion_uA"], g["yield_pct"]) for g in gate["groups"]])
    matched = simulate("GateControl", [], "M07.02", "ion_uA", 8)
    ref = {w["uid"]: w for w in matched["wafers"]}
    pairs = []
    for row in gate["wafers"]:
        uid = row["uid"]
        item = {"uid": uid, "recipe": row["recipe"]}
        for key in ("Lg", "ion_uA", "vth_V", "ss_mVdec"):
            item.update(
                {
                    key + "_control": ref[uid][key],
                    key + "_test": row[key],
                    key + "_delta": row[key] - ref[uid][key],
                }
            )
        pairs.append(item)
    assert all(
        p["ion_uA_delta"] > 0 if p["uid"] >= "L-W05" else p["ion_uA_delta"] == 0 for p in pairs
    )
    with (ROOT / "gate_paired.csv").open("w", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(file, fieldnames=list(pairs[0]))
        writer.writeheader()
        writer.writerows(pairs)
    rows = []
    for a, b, c in product((0, 1), repeat=3):
        tests = [
            ("Film", "M16.01", "M16.LOW@1" if a else "R-M16.01@1", range(1, 5)),
            ("Pad", "M17.05", "M17.LOW@1" if b else "R-M17.05@1", range(1, 5)),
            ("Anneal", "M21.01", "M21.FGA@1" if c else "R-M21.01@1", range(1, 5)),
        ]
        r = simulate(f"SS{a}{b}{c}", tests, "M21.01", "ss_mVdec")
        g = r["groups"][0]
        w = r["wafers"]
        row = {
            "run": r["run"],
            "seed": r["seed"],
            "M16.01": tests[0][2],
            "M17.05": tests[1][2],
            "M21.01": tests[2][2],
            "wafers": g["wafers"],
            "valid_die": g["valid"],
            "sspre_mVdec": fmean(v["sspre"] for v in w),
            "sspost_mVdec": fmean(v["sspost"] for v in w),
            "ss_M23_mVdec": g["ss_mVdec"],
            "vth_V": g["vth_V"],
            "ion_uA": g["ion_uA"],
            **{k + "_fail": g["reasons"].get(k, 0) for k in ("SS", "ION", "IG", "VTH", "IOFF")},
            "passed": g["passed"],
            "yield_pct": g["yield_pct"],
        }
        rows.append(row)
        print(r["run"], g["valid"], g["ss_mVdec"], g["reasons"], g["yield_pct"], flush=True)
    with (ROOT / "ss_study.csv").open("w", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    main()
