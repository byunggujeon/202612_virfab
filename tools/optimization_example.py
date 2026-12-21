"""Reproduce a three-factor screening experiment in a disposable Fab."""

import csv
from pathlib import Path

from tests.scenario import Scenario
from tests.test_lot_trials import issue
from virfab import quality, response, study

ROOT = Path(__file__).resolve().parents[1]
FACTORS = {
    "M16.01": ["R-M16.01@1", "M16.LOW@1"],
    "M17.05": ["R-M17.05@1", "M17.LOW@1"],
    "M21.01": ["R-M21.01@1", "M21.FGA@1"],
}


def main():
    a = Scenario()
    try:
        sources = []
        jobs = [("Baseline", {}), ("Factorial", None)]
        query = {
            "sources": sources,
            "step": "M21.01",
            "metric": "ss_mVdec",
            "minimum": 3,
        }
        for name, conditions in jobs:
            a.run = name
            a.send(
                "CREATE_RUN",
                args={
                    "master_rev": a.store.master.version,
                    "seed": 101,
                    "mode": "DYNAMIC",
                    "response": response.STRIP_VERSION,
                },
                rev=0,
            )
            a.lot("L", 24, "FULL")
            if name == "Factorial":
                design = a.get(
                    "doe",
                    lot={"id": "L", "slot_rev": 1},
                    seed=101,
                    shuffle=True,
                    repeats=3,
                    start=1,
                    factors=FACTORS,
                )
                a.send(
                    "APPLY_LOT",
                    "Screen",
                    {
                        "lot": "L",
                        "title": "DOE",
                        "objective": "SS",
                        "rows": design["rows"],
                        "slot_rev": 1,
                    },
                )
            else:
                uid_list = a.get()["lots"]["L"]["uids"]
                rows = [
                    {"step": k, "recipe": conditions.get(k, v[0]), "target": uid_list}
                    for k, v in FACTORS.items()
                ]
                a.send(
                    "APPLY_LOT",
                    "Screen",
                    {
                        "lot": "L",
                        "title": name,
                        "objective": "SS",
                        "rows": rows,
                        "slot_rev": 1,
                    },
                )
            issue(a, "Screen")
            a.release("L")
            a.send("ADVANCE", args={"until": 1_000_000_000})
            snap = a.get()
            assert snap["results"]["valid"] == 24 * 621, snap["lots"]["L"]["state"]
            sources.append({"run": name, "lot": "L"})
            if name == "Factorial":
                trial = a.store.query(a.token, ["compare"], query)["sources"][1]
                plan = {r["uid"]: r["recipes"] for r in design["assignments"]}
                for g in trial["groups"]:
                    if g["best"]:
                        setting = plan[g["chart"]["points"][0]["uid"]]
                        jobs.append(("Confirm" + g["id"].replace(".", "_"), setting))
        result = a.store.query(a.token, ["compare"], query)
        groups = result["sources"][1]["groups"]
        assert (
            len(groups) == 8
            and len(result["pairs"]) == 24 * (len(jobs) - 1)
            and all(g["wafers"] == 3 for g in groups)
        )
        rows = {w["uid"]: w for w in result["sources"][1]["wafers_detail"]}
        with (ROOT / "doe_assignments.csv").open(
            "w", encoding="utf-8-sig", newline=""
        ) as file:
            writer = csv.writer(file, lineterminator="\n")
            writer.writerow(
                [
                    "Slot",
                    "UID",
                    "반복",
                    "조합",
                    *FACTORS,
                    "분석 그룹",
                    "SS (mV/dec)",
                    "수율 (%)",
                ]
            )
            for item in design["assignments"]:
                w = rows[item["uid"]]
                writer.writerow(
                    [
                        item["slot"],
                        item["uid"],
                        item["block"],
                        item["combination"],
                        *(item["recipes"][k] for k in FACTORS),
                        w["group"],
                        w["value"],
                        w["yield_pct"],
                    ]
                )
        (ROOT / "doe_quality.xlsx").write_bytes(study.workbook(quality.sheets(result)))
        for s in result["sources"]:
            print(s["run"], s["valid"], s["passed"], s["yield_pct"])
            for g in s["groups"]:
                print(
                    g["id"],
                    g["profile"],
                    g["passed"],
                    g["yield_pct"],
                    g["cap"]["die_mean"],
                    g["reasons"],
                )
    finally:
        a.tmp.cleanup()


if __name__ == "__main__":
    main()
