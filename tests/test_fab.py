"""Preventive maintenance, bottleneck, stocker and output regression checks."""

import unittest

from virfab import fab, maintenance, transport
from virfab.commands import Error

from .scenario import Scenario
from .test_transport import released


class FabTests(unittest.TestCase):
    def setUp(self):
        self.a = Scenario()
        self.addCleanup(self.a.tmp.cleanup)

    def test_profiles_limits_and_reset(self):
        a = self.a
        for tool in a.store.master.tools.values():
            self.assertIn(tool["group"], maintenance.DEFAULTS)
        for target, field, value, error in (
            ("MET-01", "limit_wafers", 128, "PM_LIMIT"),
            ("OUT-01", "limit_wafers", 24, "PM_LIMIT"),
            ("OUT-01", "duration_min", True, "PM_DURATION"),
            ("OUT-01", "duration_min", 1441, "PM_DURATION"),
        ):
            a.send("SET_AUTO_PM", target, {"enabled": True, field: value}, expect=error)
        args = {"enabled": True, "duration_min": 9, "limit_wafers": 75}
        a.send("SET_AUTO_PM", "FW-01", args)
        a.send("SET_AUTO_PM", "FW-01", {"enabled": False})
        a.store.restart()
        state = a.get()["equipment"]
        self.assertEqual(state["FW-01"]["auto_pm"]["duration_min"], 9)
        self.assertEqual(state["FW-02"]["auto_pm"]["limit_wafers"], 400)
        a.send("SET_AUTO_PM", "FW-01", {"enabled": True, "reset": True})
        self.assertEqual(a.get()["equipment"]["FW-01"]["auto_pm"]["limit_wafers"], 400)

    def test_legacy_migration_does_not_cancel_service_or_clear_override(self):
        a = self.a
        with a.store.connect(True) as db:
            s = a.store.load(db, a.run)
            for asset in s["equipment"].values():
                asset["auto_pm"] = {"enabled": False, "actor": "tech", "ms": 0}
            s["equipment"]["CMP-01"]["age"] = 151
            a.store.save(db, s)
        rule = a.get()["equipment"]["CMP-01"]["auto_pm"]
        self.assertFalse(rule["enabled"])
        self.assertEqual(rule["limit_wafers"], 150)
        self.assertEqual(rule["actor"], "tech")
        a.send("SET_AUTO_PM", "CMP-01", {"enabled": True, "duration_min": 5})
        a.send("STEP")
        a.send("SET_AUTO_PM", "CMP-01", {"enabled": True, "duration_min": 60})
        a.send("ADVANCE", args={"until": 300001})
        asset = a.get()["equipment"]["CMP-01"]
        self.assertEqual((asset["age"], asset["status"]), (0, "IDLE"))
        [record] = asset["automatic_services"]
        self.assertEqual(record["end_ms"] - record["start_ms"], 300000)
        row = next(t for t in a.get("fab")["tools"] if t["tool"] == "CMP-01")
        self.assertEqual((row["services"], row["service_ms"]), (1, 300000))

    def test_boundary_and_future_release(self):
        a = self.a
        self.assertIsNone(a.get("fab")["wph"])
        for query in [{"days": 0}, {"days": 31}, {"from_ms": 1}]:
            with self.assertRaises(Error):
                a.get("fab", **query)
        a.lot("A", 3)
        a.send("RELEASE_LOT", "A", {"plan_rev": "M23", "ready_ms": fab.DAY})
        self.assertEqual(a.get("fab")["input_wafers"], 0)
        a.send("ADVANCE", args={"until": fab.DAY})
        row = a.get("fab", days=1)
        self.assertEqual((row["opening"], row["wip"], row["input_wafers"]), (0, 3, 3))
        self.assertIsNone(row["wph"])
        a.send("ADVANCE", args={"until": fab.DAY + 400000})
        row = a.get("fab", days="1")
        self.assertEqual((row["fab_out"], row["tested"], row["wip"]), (3, 0, 0))
        self.assertEqual(row["cycle_ms"], 300000)
        self.assertEqual(row["wph"], 27)
        a.send("ADVANCE", args={"until": 2 * fab.DAY})
        row = a.get("fab", days="7")
        self.assertEqual(row["tested"], 3)
        self.assertEqual([d["fab_out"] for d in row["days"]], [0, 3, 0])

    def test_wip_carry_and_legacy_time(self):
        a = self.a
        a.lot("A", 2)
        a.send("RELEASE_LOT", "A", {"plan_rev": "M23", "ready_ms": fab.DAY - 1000})
        a.send("ADVANCE", args={"until": fab.DAY + 1})
        row = a.get("fab", days=1)
        self.assertEqual((row["opening"], row["wip"], row["input_wafers"]), (2, 2, 0))
        with a.store.connect(True) as db:
            s = a.store.load(db, a.run)
            del s["lots"]["A"]["release_ms"]
            del s["jobs"]["A/M22.01"]["ready_ms"]
            a.store.save(db, s)
        self.assertEqual(a.get("fab")["estimated_lots"], ["A"])

    def test_wait_and_utilization(self):
        a = self.a
        for name in ("A", "B"):
            a.lot(name, 1)
            a.release(name)
        a.send("ADVANCE", args={"until": 100001})
        report = a.get("fab")
        row = report["tools"][0]
        self.assertEqual(row["tool"], "OUT-01")
        self.assertEqual(row["current_wait_ms"], 100001)
        self.assertEqual(row["queue"][0]["lot"], "B")
        self.assertEqual(row["starts"], 1)
        self.assertGreater(row["occupancy"], 0.99)
        a.send("ADVANCE", args={"until": 400001})
        row = next(t for t in a.get("fab")["tools"] if t["tool"] == "OUT-01")
        self.assertEqual(row["starts"], 2)
        self.assertEqual(row["mean_wait_ms"], 150001)

    def test_shared_wait_is_not_doubled_and_excludes_transit_and_holds(self):
        a = self.a
        a.lot("A", 1)
        a.release("A")
        with a.store.connect() as db:
            s = a.store.load(db, a.run)
        s["ms"] = 1000
        l = s["lots"]["A"]
        l.update(wait="PORT_FULL", cursor=2)
        _, queues = fab.waiting(s, 0, {"A": 0})
        self.assertEqual(sum(r["wait_ms"] / r["choices"] for q in queues.values() for r in q), 1000)
        key = l["jobs"][2]
        s["jobs"][key].update(start_ms=1000, tool="ETEST-01", ready_ms=0)
        s["holds"]["H1"] = {"placed_ms": 100, "released_ms": 450, "target": "A"}
        s["moves"]["T1"] = {"picked_ms": 400, "delivered_ms": 600, "job": key}
        self.assertEqual(fab.waiting(s, 0, {"A": 0})[0]["ETEST-01"], [500])

    def test_booking_cost_preserves_calendar_and_prefers_clear_queue(self):
        a = self.a
        for k in ["A", "B"]:
            released(a, k)
        with a.store.connect() as db:
            s = a.store.load(db, a.run)
        s["lots"]["B"].update(location="FW-01", port=1)

        def cost(tool):
            return transport.dispatch_cost(
                a.store.master, s, s["lots"]["A"], (False, 100, tool, [], 0)
            )

        self.assertLess(cost("FW-02"), cost("FW-01"))
        self.assertEqual(s["free"], {})
        self.assertFalse(s["moves"])

    def test_proactive_buffer_requires_real_pressure_and_respects_holds(self):
        a = self.a
        for k in ["A", "B"]:
            released(a, k)
        with a.store.connect() as db:
            s = a.store.load(db, a.run)
        l = s["lots"]["A"]
        l.update(location="SRT-01", port=1, wait="PM")
        s["stations"]["SRT-01"]["capacity"] = 1

        def attempt():
            return transport.relieve_blocked(a.store.master, s, l, {})

        self.assertFalse(attempt())
        s["lots"]["B"].update(cursor=1, wait="PORT_FULL")
        l["holds"] = ["H1"]
        self.assertFalse(attempt())
        l["holds"] = []
        self.assertTrue(attempt())
        move = s["moves"][l["move"]]
        self.assertEqual(move["reason"], "PORT_RELIEF")
        self.assertEqual(s["stations"][move["dest"]]["zone"], "FE")
        self.assertEqual(l["port"], 1)
