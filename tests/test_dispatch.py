"""Lot dispatch ordering, deadlines and observed Q-Time margins."""

import unittest

from virfab.scheduling import Q_LIMIT, Q_WARN, priority
from virfab.store import Store

from .scenario import Scenario


class DispatchTests(unittest.TestCase):
    def setUp(self):
        self.a = Scenario()
        self.addCleanup(self.a.tmp.cleanup)

    def create(self, policy, expect="OK"):
        a = self.a
        a.run = policy
        a.send(
            "CREATE_RUN",
            args={
                "master_rev": a.store.master.version,
                "mode": "DYNAMIC",
                "seed": 101,
                "policy": policy,
            },
            rev=0,
            expect=expect,
        )

    def test_dispatch_order_and_first_actual_job(self):
        a = self.a
        for policy, order in (
            ("CONSTRAINT", "BCAD"),
            ("FIFO", "ABCD"),
            ("EDD", "CABD"),
            ("SPT", "DCBA"),
        ):
            with self.subTest(policy=policy):
                self.create(policy)
                for i, k in enumerate("ABCDE"):
                    a.lot(k, 5 - i, "FULL")
                    a.release(k)
                a.send("PRIORITY", "B", {"priority": "HOT"})
                a.send("PRIORITY", "C", {"priority": "NORMAL", "due_ms": 3000000})
                a.send("HOLD", "E", {"scope": "LOT", "reason_code": "QA"})
                report = a.get()["dispatch"]
                self.assertEqual(report["order"], list(order))
                if policy == "SPT":
                    self.assertLess(report["estimates_ms"]["D"], report["estimates_ms"]["A"])
                a.send("STEP")
                state = a.get()
                self.assertEqual(
                    [k for k, l in state["lots"].items() if l["state"] == "RUNNING"], [order[0]]
                )
                self.assertNotIn(order[0], state["dispatch"]["order"])
                self.assertNotIn("E", state["dispatch"]["order"])

    def test_default_and_validation(self):
        a = self.a
        self.assertEqual(a.get()["dispatch"]["policy"], "CONSTRAINT")
        self.create("unknown", "INVALID_POLICY")
        self.create("SPT")
        a.lot("Later")
        a.send("RELEASE_LOT", "Later", {"plan_rev": "M23", "ready_ms": 500000})
        self.assertNotIn("Later", a.get()["dispatch"]["order"])
        a.store = Store(a.store.path)
        self.assertEqual(a.get()["dispatch"]["policy"], "SPT")

    def test_deadline_omit_clear_and_audit(self):
        a = self.a
        a.lot("L")
        a.release("L")
        op = a.store.account("line", ["OP"])
        for args in (
            {"priority": "HOT", "due_ms": 0},
            {"priority": "NORMAL"},
            {"priority": "NORMAL", "due_ms": None},
        ):
            a.send("PRIORITY", "L", args, token=op)
        lot = a.get()["lots"]["L"]
        self.assertNotIn("due_ms", lot)
        history = lot["priority_history"]
        self.assertEqual([h["after"]["due_ms"] for h in history], [0, 0, None])
        self.assertEqual(history[2]["actor"], "line")
        self.assertEqual(history[2]["reason"], "integration")
        self.assertEqual(history[0]["after"], history[1]["before"])

    def test_permissions_and_stale(self):
        a = self.a
        args = {"priority": "HOT", "due_ms": 10}
        a.lot("L")
        a.send("PRIORITY", "L", args, expect="FIELD")
        a.release("L")
        rev = a.get()["lots"]["L"]["rev"]
        for invalid in (-1, 1.5, True, ""):
            a.send("PRIORITY", "L", dict(args, due_ms=invalid), expect="FIELD")
        a.send(
            "PRIORITY", "L", args, token=a.store.account("designer", ["ENGR"]), expect="FORBIDDEN"
        )
        a.send("PRIORITY", "L", args)
        a.send("PRIORITY", "L", {"priority": "NORMAL"}, rev=rev, expect="STALE")
        self.assertEqual(a.get()["lots"]["L"]["priority"], "HOT")

    def test_q_warning_and_inclusive_limit(self):
        a = self.a
        a.lot("Q", 2, "M20")
        a.release("Q")
        a.send("ADVANCE", args={"until": 170000})
        a.send("HOLD", "Q", {"scope": "LOT", "reason_code": "DELAY"})
        dry = a.get()["lots"]["Q"]["dry"]["Q-W01"]
        for left, expected in (
            (Q_WARN + 1, "OPEN"),
            (Q_WARN, "URGENT"),
            (0, "URGENT"),
            (-1, "EXPIRED"),
        ):
            a.send("ADVANCE", args={"until": dry + Q_LIMIT - left})
            s = a.get()
            q = s["dispatch"]["windows"]["Q"]
            self.assertEqual((q["uid"], q["remaining_ms"], q["status"]), ("Q-W01", left, expected))
            self.assertNotIn("Q", s["dispatch"]["order"])
            self.assertEqual(priority(s["lots"]["Q"], s["ms"])[0], 2 if left > Q_WARN else 0)
            self.assertEqual(bool(s["lots"]["Q"].get("overdue")), left < 0)

    def test_loaded_q_does_not_trigger_stale_alarm(self):
        a = self.a
        a.lot("Q", 2, "M20")
        a.release("Q")
        a.send("ADVANCE", args={"until": 12000000})
        s = a.get()
        self.assertIn("loaded_ms", s["lots"]["Q"])
        self.assertNotIn("Q", s["dispatch"]["windows"])

    def test_priority_does_not_interrupt_work_or_erase_holds(self):
        a = self.a
        for k in ("First", "Second"):
            a.lot(k, 3, "FULL")
            a.release(k)
        a.send("STEP")
        a.send("HOLD", "Second", {"scope": "LOT", "reason_code": "QUALITY"})
        a.send("PRIORITY", "Second", {"priority": "HOT", "due_ms": 0})
        a.send("STEP")
        s = a.get()
        self.assertEqual(s["lots"]["First"]["state"], "RUNNING")
        self.assertNotIn("Second", s["dispatch"]["order"])
        self.assertTrue(s["lots"]["Second"]["holds"])
