"""Reproduce the two-Lot Gate CD example in an isolated temporary Run."""

from tests.scenario import Scenario
from tests.test_lot_trials import issue, request
from tests.test_research import linked
from tools.outputs import example_path
from virfab import inline


def example():
    a = Scenario()
    try:
        linked(a)
        for lot in ("L", "Ref"):
            a.lot(lot, 6, "FULL")
            if lot == "L":
                request(a, "Dose", "M07.02", "M07.02.extra_ms.500@1", [1, 2, 3])
                issue(a, "Dose")
            a.release(lot)
        a.finish()
        # Illustrative thresholds for exercising the charts.
        result = a.get(
            "inline",
            step="M07.09",
            metric="Lg",
            source="M07.02",
            lsl=9.5,
            usl=10.0,
            lcl=9.6,
            ucl=9.95,
        )
        for fmt in ("csv", "xlsx"):
            example_path("inline_gate." + fmt).write_bytes(inline.export(result, fmt))
        print(result["uids"], result["attempts"], result["chart"]["alerts"])
        for group in result["groups"]["source_recipe"]:
            print(group["group"], group["n"], group["mean"])
    finally:
        a.tmp.cleanup()


if __name__ == "__main__":
    example()
