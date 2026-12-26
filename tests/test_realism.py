"""Reproducible tool effects and physically gated recovery on temporary Runs."""

import unittest

from virfab.store import Store, restore

from .scenario import Scenario
from .test_lot_trials import issue, request


def configure(a, tool, **kw):
    a.send(
        "SET_TOOL_MODEL", tool, {"settings": {"enabled": True, "drift_pct": 0, "bias_pct": 0, **kw}}
    )


def advance(a, t):
    a.send("ADVANCE", args={"until": t})
    return a.get()


def overdue(a):
    a.lot("L", 2, "M20")
    request(a, "Wash", "M20.01", "M20.01.removal_pct.96@1", [1, 2])
    issue(a, "Wash")
    a.release("L")
    advance(a, 170000)
    a.send("FAIL", "CLN-01", {"scope": "TOOL", "cause": "pump", "affected": ["L/M20.01"]})
    a.send("REPAIR", "CLN-01", {"repair_record": "fixed"})
    a.send("QUALIFY", "CLN-01", {"scope": "TOOL", "test_result": "PASS"})
    advance(a, 7400000)
    a.send("RELEASE", "H1", {"hold_id": "H1", "evidence": "resume"})
    return advance(a, 8000000)["lots"]["L"]


class RealismTests(unittest.TestCase):
    def new(self):
        a = Scenario()
        self.addCleanup(a.tmp.cleanup)
        return a

    def test_fleet_and_roles(self):
        a = self.new()
        args = {"settings": {"enabled": True}, "fleet_rev": a.get()["rev"]}
        a.send(
            "SET_TOOL_MODEL",
            "IN-01",
            args,
            token=a.store.account("viewer", ["OP"]),
            expect="FORBIDDEN",
        )
        a.send("SET_TOOL_MODEL", "IN-01", args)
        assets = a.get()["equipment"]
        self.assertEqual(len(assets), 42)
        offsets = {k: v["realism"]["offset"] for k, v in assets.items()}
        self.assertNotEqual(offsets["FW-01"], offsets["FW-02"])
        self.assertNotEqual(offsets["ETEST-01"], offsets["ETEST-02"])
        a.send("SET_TOOL_MODEL", "IN-01", args, expect="STALE")
        a.send("SET_TOOL_MODEL", "FW-01", {"settings": {"enabled": True}})
        self.assertEqual(a.get()["equipment"]["FW-01"]["realism"]["offset"], offsets["FW-01"])
        for invalid in (
            {"mtbf_h": -1},
            {"bias_pct": 4},
            {"chance_pct": 101},
            {"event": "unknown"},
            {"mttr_min": False},
            {"event": "TEMPERATURE", "magnitude": 11},
        ):
            a.send("SET_TOOL_MODEL", "IN-01", {"settings": invalid}, expect="FIELD")

    def test_bias_drift_pm(self):
        a = self.new()
        configure(a, "MON-01", bias_pct=0.25, drift_pct=2)
        a.lot("One", 2, "M20")
        a.release("One")
        s = advance(a, 30000000)
        first = s["jobs"]["One/M21.02"]
        self.assertAlmostEqual(first["wafer_offsets"]["One-W01"], 0.25)
        self.assertGreater(first["wafer_offsets"]["One-W02"], 0.25)
        a.send("SET_PM", "MON-01", {"scope": "TOOL", "start_ms": 30000001, "end_ms": 30100000})
        advance(a, 30100000)
        a.lot("Two", 1, "M20")
        a.release("Two")
        s = a.finish()
        self.assertEqual(s["jobs"]["Two/M21.02"]["wafer_offsets"]["Two-W01"], 0.25)
        self.assertEqual(s["equipment"]["MON-01"]["age"], 1)
        self.assertEqual(s["jobs"]["One/M21.02"], first)
        rows = a.get("inline", step="M21.02", metric="sspost")["rows"]
        self.assertEqual(rows[0]["offset_pct"], 0.25)
        self.assertEqual(rows[-1]["pm"], 1)

    def test_same_seed_real_readings(self):
        def measure(bias, **kw):
            a = self.new()
            configure(a, "FGA-01", bias_pct=bias, **kw)
            a.lot("L", 1, "M20")
            a.release("L")
            a.finish()
            return a.get("yield-insights")

        por = measure(0)
        hotter = measure(1)
        self.assertLess(hotter["totals"]["ss_mVdec"], por["totals"]["ss_mVdec"])
        event = measure(0, event="TEMPERATURE", chance_pct=100, magnitude=4)
        self.assertEqual(event["totals"], hotter["totals"])
        self.assertEqual(
            measure(0, event="TEMPERATURE", chance_pct=0, magnitude=4)["totals"], por["totals"]
        )
        dirty = measure(0, event="PARTICLE", chance_pct=100, magnitude=100)
        self.assertEqual(dirty["wafers"][0]["reasons"]["IOFF"], 621)

    def test_random_failure_restart_and_qa(self):
        a = self.new()
        configure(a, "IN-01", mtbf_h=0.00001, mttr_min=0.02)
        a.lot("L", 2, "FULL")
        a.release("L")
        a.send("STEP")
        a.send("STEP")
        s = a.get()
        self.assertEqual(s["equipment"]["IN-01"]["status"], "DOWN")
        self.assertEqual(s["lots"]["L"]["state"], "INTERRUPTED")
        path = a.store.path.with_name("backup.db")
        a.store.backup(path)
        target = path.with_name("restored.db")
        restore(path, target)
        due = s["equipment"]["IN-01"]["auto_repair"]["due_ms"]
        before = advance(a, due)
        a.store = Store(target)
        a.store.restart()
        after = advance(a, due)
        self.assertEqual(after["equipment"], before["equipment"])
        asset = after["equipment"]["IN-01"]
        self.assertEqual(asset["status"], "REVIEW")
        self.assertEqual([e["op"] for e in asset["service"]], ["FAIL", "REPAIR", "QUALIFY"])
        a.send("RELEASE", "H1", {"hold_id": "H1", "evidence": "remaining work confirmed"})
        done = a.finish()
        self.assertEqual(len(done["jobs"]["L/M01.01"]["completed"]), 2)
        self.assertEqual(done["lots"]["L"]["state"], "DONE")

    def test_inline_retry_and_coverage(self):
        a = self.new()
        configure(a, "MON-01", event="MEASUREMENT", chance_pct=100)
        a.lot("L", 2, "M20")
        request(a, "Gas", "M21.01", "M21.FGA@1", [1, 2])
        issue(a, "Gas")
        a.release("L")
        s = advance(a, 25000000)
        l = s["lots"]["L"]
        self.assertEqual(l["location"], "MON-01")
        a.send("ACCEPT_INLINE", "L", {"evidence": "no"}, expect="REMEASURE_REQUIRED")
        a.send("RELEASE", "H1", {"hold_id": "H1", "evidence": "no"}, expect="DISPOSITION_REQUIRED")
        self.assertEqual(a.get("coverage", experiment="Gas", step="M21.02")["totals"]["retry"], 30)
        q = {"uids": l["uids"], "evidence": "recheck"}
        a.send("RETRY_INLINE", "L", q)
        s = advance(a, 26000000)
        self.assertEqual(len(s["lots"]["L"]["inline_retries"]), 2)
        a.send("RETRY_INLINE", "L", q, expect="INVALID_TARGET")
        before = a.get("inline", step="M21.02", metric="sspost", as_of="25000000")
        self.assertEqual(before["summary"]["n"], 0)
        now = a.get("inline", step="M21.02", metric="sspost")
        self.assertEqual((now["summary"]["n"], now["attempts"]), (2, 20))
        totals = a.get("coverage", experiment="Gas", step="M21.02")["totals"]
        self.assertEqual((totals["valid"], totals["attempts"], totals["retry"]), (30, 60, 0))
        a.send("ACCEPT_INLINE", "L", {"evidence": "ok"})
        self.assertEqual(a.finish()["lots"]["L"]["state"], "DONE")
        wafers = a.get("yield-insights")["wafers"]
        self.assertTrue(all(len(w["sources"]["M21.02"]["samples"]) == 2 for w in wafers))

    def test_all_inline_steps_including_m18(self):
        from virfab.data import MEASURE

        a = self.new()
        a.send(
            "SET_TOOL_MODEL",
            "IN-01",
            {
                "settings": {"enabled": True, "event": "MEASUREMENT", "chance_pct": 100},
                "fleet_rev": a.get()["rev"],
            },
        )
        a.lot("L", 1, "FULL")
        a.release("L")
        for i, step in enumerate(MEASURE, 1):
            now = i * 100000000
            lot = advance(a, now)["lots"]["L"]
            self.assertEqual(lot["inline_review"]["job"], "L/" + step)
            a.send("RETRY_INLINE", "L", {"uids": lot["uids"], "evidence": "recheck"})
            advance(a, now + 1000000)
            a.send("ACCEPT_INLINE", "L", {"evidence": "ok"})
        lot = advance(a, now + 100000000)["lots"]["L"]
        self.assertEqual(lot["state"], "DONE")
        self.assertEqual(len(lot["inline_history"]), len(MEASURE))

    def test_manual_repair_invalidates_timer(self):
        a = self.new()
        configure(a, "IN-01", mtbf_h=0.00001, mttr_min=5)
        a.lot("L", 1, "FULL")
        a.release("L")
        a.send("STEP")
        a.send("STEP")
        due = a.get()["equipment"]["IN-01"]["auto_repair"]["due_ms"]
        a.send("REPAIR", "IN-01", {"repair_record": "technician"})
        asset = advance(a, due)["equipment"]["IN-01"]
        self.assertEqual(asset["status"], "QUALIFY")
        self.assertNotIn("auto_repair", asset)
        self.assertEqual(len(asset["service"]), 2)

    def test_optional_review(self):
        a = self.new()
        configure(a, "MON-01", review=True)
        a.lot("L", 2, "M20")
        a.release("L")
        advance(a, 25000000)
        a.send("RETRY_INLINE", "L", {"uids": ["L-W02"], "evidence": "repeat"})
        advance(a, 26000000)
        a.send("ACCEPT_INLINE", "L", {"evidence": "done"})
        self.assertEqual(a.finish()["lots"]["L"]["state"], "DONE")
        self.assertEqual(a.get("inline", step="M21.02", metric="sspost")["attempts"], 15)

    def test_approved_rewash(self):
        a = self.new()
        l = overdue(a)
        old = l["dry"]
        approval = {"evidence": "verified"}

        def review(uid, lower):
            a.send(
                "REVIEW_REWASH",
                "L",
                {"uid": uid, "lower_nm": lower, "loss_nm": 0.9, "evidence": "metrology"},
            )

        review("L-W01", 938.5)
        review("L-W02", 938.9)
        a.send("APPROVE_REWASH", "L", approval, expect="THICKNESS_REQUIRED")
        self.assertEqual(a.get()["lots"]["L"]["dry"], old)
        review("L-W01", 940)
        a.send("APPROVE_REWASH", "L", approval)
        approved = a.get()["lots"]["L"]
        self.assertFalse(approved["dry"])
        self.assertEqual(approved["rewashes"][0]["dry"], old)
        s = a.finish()
        self.assertEqual(s["lots"]["L"]["state"], "DONE")
        self.assertEqual(s["jobs"]["L/M20.01~wash"]["recipe"], "M20.01.removal_pct.96@1")
        self.assertEqual(len(s["jobs"]["L/M20.01"]["completed"]), 2)
        self.assertTrue(all(0 <= v <= 7200000 for v in s["jobs"]["L/M21.01"]["q_ms"].values()))
        self.assertTrue(all(s["lots"]["L"]["dry"][u] > t for u, t in old.items()))
