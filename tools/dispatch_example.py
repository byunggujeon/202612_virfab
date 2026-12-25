"""Compare four dispatch policies with the same Lot inputs in temporary Runs."""

import csv

from tests.scenario import Scenario
from tools.outputs import example_path
from virfab.scheduling import POLICIES


def compare():
    a = Scenario()
    rows = []
    try:
        for policy in POLICIES:
            a.run = policy
            a.send(
                "CREATE_RUN",
                rev=0,
                args={
                    "master_rev": a.store.master.version,
                    "mode": "DYNAMIC",
                    "seed": 101,
                    "policy": policy,
                },
            )
            for name, qty, hours in (("A", 5, 36), ("B", 4, 30), ("C", 3, 6), ("D", 2, 42)):
                a.lot(name, qty, "M20")
                a.release(name)
                a.send(
                    "PRIORITY",
                    name,
                    {"priority": "HOT" if name == "B" else "NORMAL", "due_ms": hours * 3600000},
                )
            order = a.get()["dispatch"]["order"]
            state = a.finish()
            assert state["inventory"]["balanced"] and state["inventory"]["total"] == 14
            lots = sorted(
                state["lots"].values(), key=lambda lot: state["jobs"][lot["jobs"][0]]["start_ms"]
            )
            assert order[0] == lots[0]["id"]
            print(policy, "후보", "".join(order), "착수", "".join(l["id"] for l in lots))
            for i, lot in enumerate(lots, 1):
                assert lot["lifecycle"] == "CLOSED" and not lot.get("overdue")
                jobs = [state["jobs"][k] for k in lot["jobs"]]
                end = jobs[-1]["end_ms"]
                rows.append(
                    {
                        "policy": policy,
                        "lot": lot["id"],
                        "wafers": lot["qty"],
                        "priority": lot["priority"],
                        "candidate_rank": order.index(lot["id"]) + 1,
                        "start_rank": i,
                        "start_ms": jobs[0]["start_ms"],
                        "end_ms": end,
                        "due_ms": lot["due_ms"],
                        "late_ms": max(0, end - lot["due_ms"]),
                        "max_q_ms": max(q for j in jobs for q in j.get("q_ms", {}).values()),
                    }
                )
        return rows
    finally:
        a.tmp.cleanup()


if __name__ == "__main__":
    results = compare()
    with example_path("dispatch_example.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=results[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(results)
