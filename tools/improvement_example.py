"""Reproduce a full-route factorial Lot, without accessing the user's DB."""

import csv

from tests.scenario import Scenario
from tests.test_improvement import THREE, design, submit
from tools.outputs import example_path
from virfab import improvement


def example():
    a = Scenario("Yield-Screen")
    try:
        a.lot("Trial", 24, "FULL")
        q = design(a, THREE)
        trial = a.get("yield-screen", changes=THREE, target=99, reason="SS")
        plan = submit(a, q)
        a.send("ADVANCE", args={"until": 1_000_000_000})
        result = a.get("yield-insights", experiment="Screen", reason="SS")
        review = result["verification"]
        assert review["matched"] == review["planned"] == 24
        assert review["baseline"] == 3
        path = example_path("yield_experiment.xlsx")
        path.write_bytes(improvement.workbook(result, trial, plan, {"target": 99, "plan": q}))
        print(path)
        for row in review["rows"]:
            print(row["recipes"], row["wafers"], row["yield_pct"], row["p"])
    finally:
        a.tmp.cleanup()


def window():
    """Compare the same four virtual wafers under all eight settings for each seed."""
    path = example_path("yield_window.csv")
    steps = sorted(THREE)
    with path.open("w", encoding="utf-8", newline="") as out:
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow([
            "seed", *steps, "valid", "passed", "yield_pct", "SS_fail", "IG_fail",
            "ss_mVdec", "ig_pA", "wafer_yield_pct",
        ])
        for seed in (1, 42, 101, 2026, 81220):
            a = Scenario(seed=seed)
            try:
                result = a.get("yield-screen", reason="SS", target=99, changes=THREE)
                for row in sorted(result["rows"], key=lambda r: r["combination"]):
                    writer.writerow([
                        seed, *[row["changes"].get(step, f"R-{step}@1") for step in steps],
                        row["valid"], row["passed"], row["yield_pct"],
                        row["failures"]["SS"], row["failures"]["IG"],
                        row["ss_mVdec"], row["ig_pA"], row["yields"],
                    ])
            finally:
                a.tmp.cleanup()
    print(path)


if __name__ == "__main__":
    example()
    window()
