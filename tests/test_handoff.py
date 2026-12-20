"""Regression coverage for held loads, independent scans and old Run snapshots."""

import json
import unittest

from .scenario import Scenario


class HandoffTests(unittest.TestCase):
    def setUp(self):
        self.a = Scenario()
        self.addCleanup(self.a.tmp.cleanup)

    def test_scope_and_hold_during_exit(self):
        a = self.a
        a.lot("X")
        a.send("RELEASE_LOT", "X", {"plan_rev": "M23", "ready_ms": 0, "handoff": "MANUAL"})
        a.send("STEP")
        manifest = {"carrier": "F-X", "slot_map": {"X-W01": 1}}
        args = {"manifest": manifest, "slot_rev": 1, "approval": "checked"}
        viewer = a.store.account("viewer", ["VIEW"])
        a.send("FAB_OUT", "X", args, token=viewer, expect="FORBIDDEN")
        a.send(
            "FAB_OUT",
            "X",
            dict(args, manifest=dict(manifest, slot_map={"X-W01": True})),
            expect="EXIT_BLOCK",
        )
        a.send("FAB_OUT", "X", args)
        a.send("STEP")
        a.send("HOLD", "X", {"scope": "LOT", "reason_code": "STOP"})
        a.send("ADVANCE", args={"until": 500000})
        self.assertEqual(a.get()["lots"]["X"]["lifecycle"], "ACTIVE")
        self.assertFalse(a.get()["moves"])
        a.send("RELEASE", "H1", {"hold_id": "H1", "evidence": "reviewed"})
        a.send("ADVANCE", args={"until": 1000000})
        t = a.get()["lots"]["X"]["transfer"]
        scan = {"manifest_rev": 1, "scan": manifest}
        a.send("RECEIVE", "X", dict(scan, manifest_rev=2), rev=t["rev"], expect="STALE")
        a.send(
            "RECEIVE",
            "X",
            dict(scan, scan={"carrier": "unknown", "slot_map": {}}),
            rev=t["rev"],
            expect="SCAN_MISMATCH",
        )
        self.assertEqual(a.get()["lots"]["X"]["wait"], "SCAN_MISMATCH")
        a.send("RECEIVE", "X", scan, rev=t["rev"], expect="STALE")
        self.assertIsNone(a.get()["next_ms"])
        version = a.store.query(a.token, ["history"], {})["items"][0]["version"]
        a.store.delete_history(
            a.token, {"runs": {a.run: version}, "confirm": "DELETE", "scope": "lots", "lots": ["X"]}
        )
        self.assertFalse(a.get()["holds"])
        self.assertFalse(a.get()["lots"])
        self.assertFalse(any(r["op"] in ("RECEIVE", "FAB_OUT") for r in a.get("audit")["items"]))

    def test_legacy_auto_shipment(self):
        a = self.a
        a.lot("L")
        a.release("L")
        a.send("STEP")
        with a.store.connect(True) as db:
            s = a.store.load(db, a.run)
            lot = s["lots"]["L"]
            del lot["handoff"], lot["transfer"]
            a.store.save(db, s)
        self.assertEqual(a.finish()["results"]["valid"], 621)
        self.assertEqual(a.get()["lots"]["L"]["transfer"]["approval"]["evidence"], "LEGACY")

    def test_legacy_dry_times(self):
        a = self.a
        a.lot("L", 1, "M20")
        a.release("L")
        a.send("ADVANCE", args={"until": 170000})
        a.send("HOLD", "L", {"scope": "LOT", "reason_code": "DELAY"})
        with a.store.connect(True) as db:
            s = json.loads(db.execute("SELECT state FROM runs").fetchone()[0])
            del s["lots"]["L"]["handoff"]
            s["queue"] = [e for e in s["queue"] if e[3] != "Q_EXPIRE"]
            a.store.save(db, s)
        a.send("ADVANCE", args={"until": 7500000})
        self.assertEqual(a.get()["lots"]["L"]["overdue"]["L-W01"]["expired_ms"], 7365002)

    def test_dummy_limit_and_replacement(self):
        a = self.a
        a.lot("A", 1, "M20")
        a.lot("B", 1, "M20")
        conf = {"slot": 1, "status": "APPROVED", "limit": 1}
        a.send("SET_DUMMY", "FGA-01", conf)
        for k in ("A", "B"):
            a.release(k)
        a.send("ADVANCE", args={"until": 12000000})
        self.assertEqual(a.get()["lots"]["B"]["wait"], "DUMMY_REQUIRED")
        a.send("SET_DUMMY", "FGA-01", dict(conf, status="REPLACE"))
        a.send("STEP")
        self.assertEqual(a.get()["lots"]["B"]["wait"], "DUMMY_REQUIRED")
        a.send("SET_DUMMY", "FGA-01", conf)
        a.send("ADVANCE", args={"until": 14000000})
        s = a.get()
        old = s["jobs"]["A/M21.01"]["boat"][0]
        new = s["jobs"]["B/M21.01"]["boat"][0]
        self.assertNotEqual(old["dummy"], new["dummy"])
        self.assertEqual(old["use"], new["use"])
        self.assertEqual(s["equipment"]["FGA-01"]["retired"][0]["id"], old["dummy"])
