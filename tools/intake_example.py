"""A FULL production stream alongside an ordinary and an experimental booking."""

import csv

from tests.scenario import Scenario
from tests.test_lot_trials import issue, request
from tools.outputs import example_path

HOUR = 3600000


def example():
    a = Scenario("Line-A")
    try:
        a.send("SET_AUTO_PM", "MET-01", {"enabled": True})
        for name in ("L", "Ref"):
            a.lot(name, 6, "FULL")
        request(a, "Dose", "M07.02", "M07.02.extra_ms.500@1", [1, 2, 3])
        plan = {
            "prefix": "AUTO",
            "plan_rev": "FULL",
            "qty": 25,
            "initial": 2,
            "batch": 2,
            "period_ms": 12 * HOUR,
            "limit": 12,
            "auto_split": True,
        }
        a.send("SET_INTAKE", args={"plan": plan, "max_wip": 3}, rev=0)
        s = a.get()
        lots = [{"id": k, "rev": lot["rev"]} for k, lot in s["lots"].items()]
        a.send("BOOK_INTAKE", args={"lots": lots}, rev=s["intake"]["rev"])
        a.send("ADVANCE", args={"until": HOUR})
        assert a.get()["intake"]["bookings"][0]["wait"] == "EPS_REQUIRED"
        issue(a, "Dose")
        a.send("ADVANCE", args={"until": 30 * 24 * HOUR})
        s = a.get()
        rows = []
        finishes = {}
        for event in s["intake"]["history"]:
            key = event["lot"]
            lot = s["lots"][key]
            end_ms = max(
                s["jobs"][s["lots"][child]["jobs"][-1]]["end_ms"]
                for child in lot.get("children", [key])
            )
            finishes[key] = end_ms
            wip = sum(t is None or t > event["ms"] for t in finishes.values())
            assert wip <= 3
            rows.append(
                {
                    **event,
                    "wafers": len(lot.get("entry_map", lot["slot_map"])),
                    "delay_h": round((event["ms"] - event["due_ms"]) / HOUR, 4),
                    "wip_after": wip,
                    "end_ms": end_ms,
                }
            )
        assert s["inventory"]["balanced"]
        print(s["inventory"]["counts"], s["intake"]["plan"], len(rows), flush=True)
        assert len(rows) == 14 and s["inventory"]["counts"] == {"CLOSED": 312}
        with example_path("intake_example.csv").open("w", encoding="utf-8", newline="") as out:
            writer = csv.DictWriter(out, fieldnames=rows[0], lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
    finally:
        a.tmp.cleanup()


if __name__ == "__main__":
    example()
