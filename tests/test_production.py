"""Regression checks for maintenance, production controls and capacity recovery."""

import unittest

from virfab import transport
from virfab.store import Store, restore

from .scenario import Scenario
from .test_transport import park, released


class ProductionTests(unittest.TestCase):
    def setUp(self):
        self.a = Scenario()
        self.addCleanup(self.a.tmp.cleanup)

    def test_default_pm_all_tools_and_legacy_stalled_run(self):
        a = self.a
        with a.store.connect(True) as db:
            s = a.store.load(db, a.run)
            self.assertEqual(len(s["equipment"]), 42)
            for asset in s["equipment"].values():
                asset["age"] = asset["auto_pm"]["limit_wafers"]
                self.assertTrue(asset.pop("auto_pm")["enabled"])
            self.assertEqual(s["queue"], [])
            a.store.save(db, s)
        # Upgrading a stalled run wakes dispatch even without new arrivals.
        a.send("STEP")
        for asset in a.get()["equipment"].values():
            self.assertEqual(asset["status"], "PM")
            self.assertEqual(len(asset["automatic_services"]), 1)
        a.store.restart()
        a.send("ADVANCE", args={"until": 3600001})
        for asset in a.get()["equipment"].values():
            self.assertEqual((asset["status"], asset["age"]), ("IDLE", 0))
            self.assertEqual(len(asset["automatic_services"]), 1)

    def test_legacy_pm_required_without_a_clock_event(self):
        a = self.a
        a.lot("L", 3, "M15")
        a.release("L")
        a.send("SET_AUTO_PM", "MET-01", {"enabled": False})
        with a.store.connect(True) as db:
            s = a.store.load(db, a.run)
            s["equipment"]["MET-01"]["age"] = 125
            a.store.save(db, s)
        a.send("ADVANCE", args={"until": 10000000})
        with a.store.connect(True) as db:
            s = a.store.load(db, a.run)
            self.assertEqual(s["lots"]["L"]["wait"], "PM_REQUIRED")
            self.assertFalse(s["queue"])
            del s["equipment"]["MET-01"]["auto_pm"]
            a.store.save(db, s)
        s = a.finish()
        self.assertEqual(s["jobs"]["L/M15.05"]["age"], 0)
        self.assertEqual(s["lots"]["L"]["lifecycle"], "MODULE_DONE")

    def test_non_metal_pm_at_limit_and_before_next_batch(self):
        a = self.a
        a.lot("L", 2)
        a.release("L")
        with a.store.connect(True) as db:
            s = a.store.load(db, a.run)
            s["equipment"]["OUT-01"]["age"] = 998
            s["equipment"]["RCV-01"]["age"] = 999
            a.store.save(db, s)
        s = a.finish()
        [out] = s["equipment"]["OUT-01"]["automatic_services"]
        [receive] = s["equipment"]["RCV-01"]["automatic_services"]
        self.assertEqual(out["start_ms"], s["jobs"]["L/M22.01"]["end_ms"])
        self.assertEqual(out["age"], 1000)
        self.assertEqual(receive["age"], 999)
        self.assertGreaterEqual(s["jobs"]["L/M22.02"]["start_ms"], receive["end_ms"])
        self.assertEqual(s["lots"]["L"]["lifecycle"], "CLOSED")

    def test_service_inspection_and_furnace_before_clean(self):
        a = self.a
        a.lot("L", 4, "M20")
        a.release("L")
        with a.store.connect(True) as db:
            s = a.store.load(db, a.run)
            for tool in ["BIM-01", "FGA-01"]:
                s["equipment"][tool]["age"] = s["equipment"][tool]["auto_pm"]["limit_wafers"] - 2
            a.store.save(db, s)
        s = a.finish()
        for tool in ["BIM-01", "FGA-01"]:
            [record] = s["equipment"][tool]["automatic_services"]
            self.assertLessEqual(record["end_ms"], s["jobs"]["L/M20.01"]["start_ms"])
        self.assertLessEqual(max(s["jobs"]["L/M21.01"]["q_ms"].values()), 7200000)
        self.assertEqual(s["lots"]["L"]["lifecycle"], "CLOSED")

    def test_scanned_split_and_resume(self):
        a = self.a
        a.lot("Batch", 25, "FULL")
        args = {"plan_rev": "FULL", "ready_ms": 0, "auto_split": True}
        a.send("RELEASE_LOT", "Batch", dict(args, sort_stops=["M19.02"]), expect="INVALID_PLAN")
        self.assertFalse(a.get()["jobs"])
        a.send("RELEASE_LOT", "Batch", args)
        a.send("ADVANCE", args={"until": 86400000})
        path = a.store.path.with_name("day.db")
        a.store.backup(path)
        target = path.with_name("copy.db")
        restore(path, target)
        a.store = Store(target)
        a.send("ADVANCE", args={"until": 8 * 86400000})
        s = a.get()
        report = a.get("fab", days="14")
        linked = a.get("yield-insights", step="M07.06")
        self.assertEqual(linked["matched"], 25)
        self.assertEqual(len({w["uid"] for w in linked["wafers"]}), 25)
        for w in linked["wafers"]:
            self.assertIsNotNone(w["inline"]["Lg"])
            self.assertTrue(w["sources"]["M07.09"]["job"].startswith("Batch/"))
        self.assertEqual(
            (report["input_wafers"], report["fab_out"], report["tested"]), (25, 25, 25)
        )
        self.assertEqual(report["wip"], 0)
        self.assertEqual(sum(d["out_lots"] for d in report["days"]), 2)
        self.assertEqual(sum(d["input_lots"] for d in report["days"]), 1)
        parent = s["lots"]["Batch"]
        self.assertEqual(
            (parent["lifecycle"], parent["qty"], parent["port"]), ("TRANSFERRED", 0, None)
        )
        c1, c2 = [s["lots"][k] for k in parent["children"]]
        self.assertEqual([c1["qty"], c2["qty"]], [13, 12])
        self.assertEqual(len({l["carrier"] for l in (parent, c1, c2)}), 3)
        self.assertEqual(s["inventory"]["counts"], {"CLOSED": 25})
        self.assertTrue(s["inventory"]["balanced"])
        self.assertEqual(s["results"]["valid"], 25 * 621)
        [order] = s["sorts"].values()
        self.assertTrue(order["automatic"])
        self.assertEqual(order["actor"], "engineer")
        self.assertEqual([len(row["moved"]) for row in order["scans"]], [0, 25])
        self.assertEqual(len({m["transfer_id"] for m in order["moved"].values()}), 25)
        for child in (c1, c2):
            self.assertEqual(child["steps"][0], "M20.01")
            self.assertLessEqual(max(s["jobs"][child["id"] + "/M21.01"]["q_ms"].values()), 7200000)
            for key in child["uids"]:
                self.assertEqual(s["inventory"]["wafers"][key]["path"], ["Batch", child["id"]])
        with a.store.connect() as db:
            self.assertEqual(
                db.execute("SELECT count(*) FROM events WHERE op='AUTO_SPLIT'").fetchone()[0], 1
            )

    def test_approval_scope(self):
        a = self.a
        a.lot("Small", 1, "FULL")
        args = {"plan_rev": "FULL", "ready_ms": 0, "auto_split": True}
        a.send("RELEASE_LOT", "Small", args, expect="INVALID_PLAN")
        a.lot("Exp", 22, "FULL")
        a.experiment("E", ["Exp"])
        a.send("RELEASE_LOT", "Exp", args, expect="INVALID_PLAN")
        a.send("RELEASE_LOT", "Small", dict(args, auto_split="yes"), expect="FIELD")

    def test_pm_needs_eq_and_respects_bookings(self):
        a = self.a
        enabled = {"enabled": True}
        op = a.store.account("operator", ["OP"])
        a.send("SET_AUTO_PM", "MET-01", enabled, token=op, expect="FORBIDDEN")
        a.send("SET_AUTO_PM", "IN-01", enabled, token=op, expect="FORBIDDEN")
        a.send("SET_AUTO_PM", "IN-01", {"enabled": False})
        self.assertFalse(a.get()["equipment"]["IN-01"]["auto_pm"]["enabled"])
        a.send("SET_AUTO_PM", "MET-01", {"enabled": 1}, expect="FIELD")
        a.send("SET_AUTO_PM", "MET-01", enabled)
        a.send("SET_AUTO_PM", "MET-01", enabled, rev=1, expect="STALE")
        a.send("SET_PM", "MET-01", {"scope": "TOOL", "start_ms": 2000000, "end_ms": 4700000})
        with a.store.connect(True) as db:
            s = a.store.load(db, a.run)
            s["equipment"]["MET-01"]["age"] = 127
            a.store.save(db, s)
        a.lot("Single", 1, "M15")
        a.release("Single")
        a.send("ADVANCE", args={"until": 7000000})
        asset = a.get()["equipment"]["MET-01"]
        self.assertNotIn("automatic_services", asset)
        self.assertLess(asset["age"], 127)

    def test_automatic_pm_once(self):
        a = self.a
        a.send("SET_AUTO_PM", "MET-01", {"enabled": False})
        a.lot("M", 1, "M15")
        a.release("M")
        with a.store.connect(True) as db:
            s = a.store.load(db, a.run)
            s["equipment"]["MET-01"]["age"] = 127
            a.store.save(db, s)
        a.send("ADVANCE", args={"until": 10000000})
        self.assertEqual(a.get()["lots"]["M"]["wait"], "PM_REQUIRED")
        a.send("SET_AUTO_PM", "MET-01", {"enabled": True})
        a.send("STEP")
        s = a.get()
        self.assertEqual(s["equipment"]["MET-01"]["status"], "PM")
        [record] = s["equipment"]["MET-01"]["automatic_services"]
        self.assertEqual(record["end_ms"] - record["start_ms"], 2700000)
        a.send("SET_AUTO_PM", "MET-01", {"enabled": False})
        s = a.finish()
        self.assertEqual(s["jobs"]["M/M15.05"]["age"], 0)
        self.assertGreaterEqual(s["jobs"]["M/M15.05"]["start_ms"], record["end_ms"])
        self.assertEqual(len(s["equipment"]["MET-01"]["automatic_services"]), 1)

    def test_full_manual_stocker_alert_and_clear(self):
        a = self.a
        for i in range(9):
            released(a, f"L{i}")
            park(a, f"L{i}")
        a.send("ADVANCE", args={"until": 3000000})
        flow = a.get()["flow"]
        self.assertEqual(flow["status"], "DEADLOCK")
        [row] = flow["waits"]
        self.assertEqual(row["owners"], [f"L{i}" for i in range(8)])
        self.assertEqual(row["resources"], ["STK-02"])
        self.assertEqual(a.send("STEP", expect="NO_NEXT")["flow"], flow)
        self.assertTrue(any(e["op"] == "DEADLOCK" for e in a.get("events")["items"]))
        park(a, "L0", "STK-01")
        a.send("ADVANCE", args={"until": 5000000})
        self.assertEqual(a.get()["flow"]["status"], "CLEAR")

    def test_protected_bookings(self):
        a = self.a
        for name in ("First", "Urgent"):
            released(a, name)
        with a.store.connect() as db:
            s = a.store.load(db, a.run)
        lot = s["lots"]["Urgent"]
        lot["dry"] = {"Urgent-W01": 0}
        s["ms"] = 6800000
        s["free"] = {"FE1": 6900000}
        self.assertTrue(transport.book(a.store.master, s, s["lots"]["First"], "SRT-01"))
        m = s["moves"]["T1"]
        for field, value in (("manual", True), ("start_ms", s["ms"]), ("state", "MOVING")):
            prior = m[field]
            m[field] = value
            self.assertIsNone(transport.yield_port(s, lot, "SRT-01"))
            m[field] = prior
        self.assertEqual(transport.yield_port(s, lot, "SRT-01"), "T1")
        self.assertEqual(m["state"], "CANCELLED")
        self.assertEqual(s["lots"]["First"]["location"], "IN-01")
        self.assertEqual(s["lots"]["First"]["state"], "READY")

    def test_detour_respects_hold_and_priority(self):
        a = self.a
        for key in ("Hot", "Normal", "Held"):
            released(a, key)
        with a.store.connect() as db:
            s = a.store.load(db, a.run)
        lots = s["lots"]
        lots["Hot"]["priority"] = "HOT"
        lots["Held"]["holds"] = ["H1"]
        for i, l in enumerate(lots.values()):
            l.update(wait="UNIT_BUSY", location="SRT-01", port=i + 1)
        move = transport.relieve(a.store.master, s, [{"owners": list(lots)}])
        self.assertEqual(s["moves"][move]["lot"], "Normal")
        self.assertEqual(lots["Normal"]["location"], "SRT-01")
        self.assertEqual(lots["Held"]["holds"], ["H1"])
        self.assertEqual(lots["Hot"]["state"], "READY")
