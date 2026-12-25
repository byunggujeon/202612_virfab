"""Reproduce the 25-wafer Lot example in isolated temporary databases."""

import csv

from tests.scenario import Scenario
from tests.test_lot_trials import issue, request
from tools.outputs import example_path


def simulate(treatment):
    a = Scenario(seed=101)
    try:
        a.lot("L", 25, "FULL")
        if treatment:
            request(a, "Oxide", "M05.02", "GOX84@1", range(1, 11))
            issue(a, "Oxide")
            request(a, "RTA", "M10.01", "RTA45@1", range(6, 16))
            issue(a, "RTA")
        else:
            request(a, "POR", "M05.02", "R-M05.02@1", range(1, 26))
            issue(a, "POR")
        a.release("L")
        a.send("STEP")
        if treatment:
            request(a, "Metal", "M15.05", "M15.SELECT@1", range(11, 21))
            issue(a, "Metal")
        state = a.finish()
        assert len(state["lots"]) == 1 and state["lots"]["L"]["lifecycle"] == "CLOSED"
        assert state["inventory"]["balanced"] and state["inventory"]["total"] == 25
        pubs = {p["uid"]: p for p in state["publications"] if p["step"] == "M23.01"}
        assert len(pubs) == 25 and state["results"]["valid"] == 15525
        rows = {}
        for metric in ("ss_mVdec", "vth_V", "ion_uA"):
            for r in a.get("yield", group_by="uid", metric=metric)["items"]:
                uid = r["group"]
                trial = pubs[uid]["experiments"]
                row = rows.setdefault(
                    uid,
                    {
                        "slot": state["lots"]["L"]["slot_map"][uid],
                        "uid": uid,
                        "experiments": " | ".join(trial),
                        "pass": r["bins"].get("PASS", 0),
                        "fail": r["bins"].get("FAIL", 0),
                        "ss_fail": r["reasons"].get("SS", 0),
                    },
                )
                row[metric] = round(r["mean"], 6)
        for uid, row in rows.items():
            for job in state["jobs"].values():
                if (
                    job["step"] in ("M05.02", "M10.01", "M15.05", "M21.01")
                    and uid in job["completed"]
                ):
                    row[job["step"]] = job["recipe"]
                    if job["step"] == "M21.01":
                        row["q_ms"] = job["q_ms"][uid]
            if treatment:
                i = row["slot"]
                names = [
                    key
                    for key, selected in (
                        ("Oxide", i <= 10),
                        ("RTA", 6 <= i <= 15),
                        ("Metal", 11 <= i <= 20),
                    )
                    if selected
                ]
                assert pubs[uid]["experiments"] == names
            assert 0 <= row["q_ms"] <= 7200000
        return rows
    finally:
        a.tmp.cleanup()


def main():
    base = simulate(False)
    trial = simulate(True)
    rows = [
        {
            **trial[u],
            **{
                "POR_" + k: base[u][k]
                for k in ("ss_mVdec", "vth_V", "ion_uA", "pass", "fail", "ss_fail")
            },
        }
        for u in sorted(trial)
    ]
    with example_path("lot_example.csv").open("w", encoding="utf-8-sig", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print("Verified two independent runs, 25 wafers each. W06:", rows[5])


if __name__ == "__main__":
    main()
