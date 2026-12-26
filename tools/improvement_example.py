"""Reproduce a full-route factorial Lot, without accessing the user's DB."""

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


if __name__ == "__main__":
    example()
