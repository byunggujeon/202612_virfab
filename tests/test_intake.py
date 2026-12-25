"""Run-scoped virtual release schedules and approval gates."""

import unittest

from virfab import intake
from virfab.store import Store, restore

from .scenario import Scenario
from .test_lot_trials import issue, request


class IntakeTests(unittest.TestCase):
    def setUp(self):
        self.a = a = Scenario()
        self.addCleanup(a.tmp.cleanup)

    def command(self, op, args, **kw):
        kw.setdefault("rev", self.a.get()["intake"]["rev"])
        return self.a.send(op, args=args, **kw)

    def plan(self, cap=3, at=100, **fields):
        p = {
            "prefix": "AUTO",
            "plan_rev": "FULL",
            "qty": 1,
            "initial": 1,
            "batch": 1,
            "period_ms": 1000,
            "limit": 4,
            "auto_split": False,
        }
        return self.command("SET_INTAKE", {"max_wip": cap, "at_ms": at, "plan": p | fields})

    def book(self, *names, at=0, **kw):
        s = self.a.get()
        rows = [{"id": name, "rev": s["lots"][name]["rev"]} for name in names]
        self.command("BOOK_INTAKE", {"lots": rows, "at_ms": at}, **kw)

    def control(self, action, **extra):
        self.command("CONTROL_INTAKE", {"action": action, **extra})

    def until(self, until):
        self.a.send("ADVANCE", args={"until": until})
        return self.a.get()

    def test_finite_cadence_and_collisions(self):
        a = self.a
        a.lot("AUTO-0001", 1, "FULL")
        a.send(
            "CREATE_LOT",
            "Other",
            {
                "carrier": "F-AUTO-0002",
                "product": "NMOS_01",
                "plan_rev": "FULL",
                "qty": 1,
                "slot_map": {"AUTO-0003-W01": 1},
            },
        )
        self.plan(6, initial=2, batch=2, limit=5)
        self.assertEqual(len(self.until(99)["lots"]), 2)
        self.assertEqual(self.until(100)["intake"]["wip"], 2)
        s = self.until(10000)
        cfg = s["intake"]
        self.assertEqual(cfg["plan"]["status"], "DONE")
        self.assertEqual([r["ms"] for r in cfg["history"]], [100, 100, 1100, 1100, 2100])
        self.assertEqual([r["lot"] for r in cfg["history"]], [f"AUTO-{n:04}" for n in range(4, 9)])
        self.assertTrue(s["inventory"]["balanced"])
        self.assertEqual(len([e for e in a.get("events")["items"] if e["op"] == "AUTO_RELEASE"]), 5)

    def test_existing_first_wip_and_partial_batch(self):
        a = self.a
        a.lot("Manual")
        a.lot("Prior")
        a.release("Manual")
        self.plan(2, plan_rev="M23", initial=2, limit=3)
        self.book("Prior", at=100)
        s = self.until(100)
        self.assertEqual(s["intake"]["plan"]["wait"], "WIP")
        self.assertEqual(s["intake"]["history"][0]["lot"], "Prior")
        self.assertEqual(len(s["lots"]), 2)
        self.command("SET_INTAKE", {"max_wip": 3})
        cfg = self.until(101)["intake"]
        self.assertEqual(cfg["plan"]["remaining"], 1)
        self.assertEqual(cfg["wip"], 3)
        s = a.finish()
        times = [r["ms"] for r in s["intake"]["history"]]
        self.assertGreaterEqual(times[-1] - times[-2], 1000)
        self.assertEqual(s["intake"]["wip"], 0)
        self.assertEqual(s["results"]["valid"], 621 * 5)

    def test_paused_and_stopped_timer(self):
        self.plan(initial=0, limit=None)
        self.assertEqual(self.a.get()["next_ms"], 1100)
        self.control("PAUSE")
        self.assertIsNone(self.a.get()["next_ms"])
        self.assertFalse(self.until(4000)["lots"])
        self.a.send("CLOSE", expect="OPEN_WORK")
        self.control("RESUME")
        s = self.until(4001)
        self.assertEqual(s["intake"]["plan"]["due_ms"], 5001)
        self.control("STOP")
        s = self.until(9999)
        self.assertEqual(len(s["lots"]), 1)
        self.assertEqual(s["intake"]["plan"]["status"], "STOPPED")
        self.plan(at=10000, limit=1)
        self.assertIn("AUTO-0002", self.until(10000)["lots"])

    def test_all_trials_must_issue(self):
        a = self.a
        request(a, "Gas", "M21.01", "M21.FGA@1", [2, 4], "M20")
        rev = a.get()["lots"]["L"]["rev"]
        self.book("L")
        self.assertEqual(a.get()["lots"]["L"]["rev"], rev)
        request(a, "Base", "M21.01", "R-M21.01@1", [1, 3])
        issue(a, "Gas")
        self.assertEqual(self.until(100)["intake"]["bookings"][0]["wait"], "EPS_REQUIRED")
        e = a.get()["experiments"]["Base"]
        a.send("APPROVE", "Base", {"decision": "APPROVE", "content_hash": e["hash"]})
        self.assertEqual(self.until(200)["lots"]["L"]["state"], "CREATED")
        a.send("ISSUE", "Base", {"approval_ids": [e["hash"]], "expected_revs": e["lot_revs"]})
        s = self.until(201)
        self.assertEqual(s["intake"]["history"][0]["ms"], 201)
        self.assertFalse(s["intake"]["bookings"])
        self.assertEqual(a.finish()["results"]["valid"], 4 * 621)
        self.assertEqual(a.get("coverage", experiment="Gas")["totals"]["valid"], 1272)

    def test_cancelled_experiment_never_releases_silently(self):
        a = self.a
        request(a, "Gas", "M21.01", "M21.FGA@1", [2], "M20")
        self.book("L")
        a.send("CANCEL", "Gas", {"scope": "ALL"})
        s = self.until(1000)
        self.assertEqual(s["lots"]["L"]["state"], "CREATED")
        self.assertEqual(s["intake"]["bookings"][0]["wait"], "SCOPE_CHANGED")
        self.control("CANCEL", lot="L")
        self.assertFalse(a.get()["intake"]["active"])

    def test_common_plan_and_manual_override(self):
        a = self.a
        a.lot("X")
        a.lot("Y")
        self.book("X", "Y", at=1000)
        a.experiment("Pair", ["X", "Y"])
        a.release("Y")
        s = self.until(1000)
        self.assertEqual(
            [(r["kind"], r["lot"]) for r in s["intake"]["history"]],
            [("REMOVED", "Y"), ("BOOKED", "X")],
        )
        self.assertEqual(a.finish()["results"]["valid"], 1242)

    def test_blocked_lot_does_not_stall_others(self):
        a = self.a
        a.lot("NoInput", snapshot=False)
        a.lot("Held", 1, "FULL")
        a.lot("Next", 1, "FULL")
        self.book("NoInput", "Held", "Next", at=1000)
        a.send("HOLD", "Held", {"scope": "LOT", "reason_code": "QA"})
        s = self.until(1000)
        self.assertEqual([b["wait"] for b in s["intake"]["bookings"]], ["PREREQUISITE", "HOLD"])
        self.assertEqual(s["intake"]["history"][0]["lot"], "Next")
        a.send("RELEASE", "H1", {"hold_id": "H1", "evidence": "ok"})
        self.assertEqual(self.until(1001)["intake"]["history"][-1]["lot"], "Held")

    def test_backup_and_branch(self):
        a = self.a
        self.plan(5, limit=3)
        self.until(300)
        a.send("CHECKPOINT", args={"checkpoint_id": "Scheduled"}, rev=a.get()["rev"])
        a.send("FORK", args={"checkpoint_id": "Scheduled", "new_id": "Copy"}, rev=a.get()["rev"])
        path = a.store.path.with_name("backup.db")
        a.store.backup(path)
        baseline = self.until(5000)["intake"]
        a.run = "Copy"
        self.assertEqual(self.until(5000)["intake"], baseline)
        a.run = "FAB"
        target = path.with_name("restored.db")
        restore(path, target)
        a.store = Store(target)
        a.store.restart()
        self.assertEqual(self.until(5000)["intake"], baseline)

    def test_limits_roles_and_atomicity(self):
        a = self.a
        op = a.store.account("user", ["OP"])
        viewer = a.store.account("reader", ["VIEW"])
        self.command("SET_INTAKE", {"max_wip": 0}, expect="INVALID_PLAN")
        self.command("SET_INTAKE", {"max_wip": 1}, token=viewer, expect="FORBIDDEN")
        self.command(
            "SET_INTAKE", {"max_wip": 2, "plan": {"plan_rev": "M15"}}, token=op, expect="FORBIDDEN"
        )
        self.command("SET_INTAKE", {"max_wip": 2}, token=op)
        a.lot("A", 1, "FULL")
        self.book("A", "A", expect="ALREADY_BOOKED")
        self.book("A", rev=0, expect="STALE")
        self.assertFalse(a.get()["intake"]["bookings"])
        self.book("A", token=op)
        self.book("A", expect="ALREADY_BOOKED")
        self.assertEqual(self.until(1)["intake"]["history"][0]["actor"], "user")

    def test_delete_pending_and_history(self):
        a = self.a
        a.lot("X")
        a.lot("Y")
        self.book("X", at=100)
        self.book("Y", at=200)

        def remove(name):
            version = a.store.query(a.token, ["history"], {})["items"][0]["version"]
            a.store.delete_history(
                a.token,
                {"runs": {a.run: version}, "confirm": "DELETE", "scope": "lots", "lots": [name]},
            )

        remove("X")
        self.assertEqual(a.get()["next_ms"], 200)
        a.finish()
        remove("Y")
        self.assertFalse(a.get()["intake"]["history"])
        self.assertFalse(any(e["op"] == "AUTO_RELEASE" for e in a.get("events")["items"]))

    def test_automatic_split_counts_roots(self):
        self.plan(1, qty=25, auto_split=True, limit=1)
        s = self.until(8 * 86400000)
        self.assertEqual(s["inventory"]["counts"], {"CLOSED": 25})
        self.assertEqual(s["intake"]["wip"], 0)
        children = s["lots"]["AUTO-0001"]["children"]
        for name in children:
            s["lots"][name]["state"] = "READY"
        self.assertEqual(len(intake.active_roots(s)), 1)

    def test_max_clock_idle_and_rearm(self):
        a = self.a
        request(a, "Gas", "M21.01", "M21.FGA@1", [1], "M20")
        self.book("L")
        a.send("PLAY", args={"rate": 0})
        for _ in range(5):
            a.store.tick()
            if a.get()["status"] == "PAUSED":
                break
        s = a.get()
        self.assertIsNone(s["next_ms"])
        self.assertEqual(s["status"], "PAUSED")
        self.assertFalse(s["intake"]["history"])
        issue(a, "Gas")
        self.assertEqual(a.get()["next_ms"], s["ms"] + 1)
        a.send("PLAY", args={"rate": 0})
        a.store.tick()
        self.assertEqual(len(a.get()["intake"]["history"]), 1)
        a.store.restart()
        self.assertEqual(a.get()["status"], "PAUSED")
        self.assertEqual(len(a.finish()["intake"]["history"]), 1)

    def test_zero_initial_and_timing_validation(self):
        a = self.a
        self.plan(at=0, initial=0, limit=1)
        self.assertEqual(a.get()["next_ms"], 1000)
        self.assertFalse(self.until(999)["lots"])
        s = self.until(1000)
        self.assertEqual(s["intake"]["history"][0]["ms"], 1000)
        a.lot("F", 1, "FULL")
        self.book("F", at=999, expect="INVALID_WINDOW")
        self.command("BOOK_INTAKE", {"lots": [{"id": "F", "rev": 1}], "delay_ms": 5})
        self.assertEqual(self.until(1005)["intake"]["history"][-1]["lot"], "F")
