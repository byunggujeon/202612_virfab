"""Opt-in manufacturing scenario. Baseline AT-080 stays separate."""

import csv
from pathlib import Path

from tools.outputs import report_path
from virfab.store import Store, restore

from .endurance import Scenario, fingerprint, segment, verify_routes


def production(report):
    a = Scenario()
    try:
        rows = segment(a.store, 1, 15, production=True)
        backup = Path(a.tmp.name) / "mid.db"
        a.store.backup(backup)
        target = backup.with_name("resumed.db")
        restore(backup, target)
        resumed = Store(target)
        resumed.restart()
        assert fingerprint(a.store) == fingerprint(resumed)
        rows += segment(resumed, 16, 30, production=True)
        digest = fingerprint(resumed)
        with resumed.connect() as db:
            s = resumed.load(db, "FAB")
            verify_routes(s)
            assert rows[-1]["all_auto_pm"] > rows[-1]["auto_pm"]
            assert all(
                j["age"] + len(j["slot_map"])
                <= s["equipment"][j["tool"]]["auto_pm"]["limit_wafers"]
                for j in s["jobs"].values()
                if j["start_ms"] is not None
            )
            orders = list(s.get("sorts", {}).values())
            assert len(orders) == rows[-1]["split"] > 0
            assert all(
                o["automatic"]
                and o["status"] == "DONE"
                and len(o["moved"]) == 25
                and len(o["scans"]) == 2
                and not any(scan["diff"] for scan in o["scans"])
                for o in orders
            )
            assert all(
                0 <= ms <= 7200000 for j in s["jobs"].values() for ms in j.get("q_ms", {}).values()
            )
            assert all(
                j["age"] + len(j["slot_map"]) <= 127
                for j in s["jobs"].values()
                if j["step"] == "M15.05" and j["start_ms"] is not None
            )
            assert s["equipment"]["IN-01"]["service"][-1]["op"] == "QUALIFY"
            assert any(
                j.get("interruptions") and len(j["completed"]) == 25 for j in s["jobs"].values()
            )
            assert any(
                h["code"] == "CHECK" and h["released_ms"] - h["placed_ms"] == 7200000
                for h in s["holds"].values()
            )
        for r in rows:
            # A single two-way split replaces one physical lot with two.
            assert r["opening"] + r["added"] + r["split"] == r["ingress"] + r["wip"] + r["closed"]
            assert r["wafers"] == 25 * (20 + r["day"])
            assert r["overdue"] == 0
        assert rows[-1]["closed_roots"] > 0 and rows[-1]["auto_pm"] > 0
        with Path(report).open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0]) + ["final_sha256"])
            writer.writeheader()
            writer.writerows(dict(r, final_sha256=digest if r["day"] == 30 else "") for r in rows)
        print(rows[-1], digest)
    finally:
        a.tmp.cleanup()


if __name__ == "__main__":
    production(report_path("production.csv"))
