"""From diagnosis to a verified, explicitly controlled same-Lot trial."""

import io
import unittest
from copy import deepcopy
from zipfile import ZipFile

from virfab import improvement
from virfab.commands import Error

from .scenario import Scenario
from .test_lot_trials import issue
from .test_research import linked

GAS = {"M21.01": "M21.FGA@1"}
THREE = {**GAS, "M16.01": "M16.LOW@1", "M17.05": "M17.LOW@1"}


def design(a, changes=GAS, repeats=3):
    return {
        "lot": {"id": "Trial", "slot_rev": 1},
        "changes": changes,
        "seed": 101,
        "repeats": repeats,
        "start": 1,
    }


def submit(a, q):
    plan = a.get("yield-plan", **q)
    a.send(
        "APPLY_LOT",
        "Screen",
        {
            "lot": "Trial",
            "slot_rev": 1,
            "title": "Screen",
            "objective": "POR",
            "rows": plan["rows"],
        },
    )
    issue(a, "Screen")
    a.release("Trial")
    return plan


class Improvement(unittest.TestCase):
    def setUp(self):
        self.a = Scenario("Improve")
        self.addCleanup(self.a.tmp.cleanup)

    def test_read_only_cohort(self):
        a = self.a
        before = a.get()
        q = {"changes": GAS, "reason": "SS", "target": 95}
        result = a.get("yield-screen", **q)
        self.assertEqual(result, a.get("yield-screen", **q))
        self.assertEqual(before, a.get())
        best, por = result["rows"]
        self.assertEqual(best["changes"], GAS)
        self.assertFalse(best["meets"])
        self.assertTrue(20 <= por["yield_pct"] <= 50)
        self.assertLess(por["yield_pct"], best["yield_pct"])
        self.assertEqual(best["improved"], 4)
        self.assertEqual(por["delta_pp"], 0)
        self.assertLess(best["ss_mVdec"], por["ss_mVdec"])
        self.assertEqual(best["valid"], 621 * 4)
        self.assertEqual(len(best["yields"]), 4)
        linked(a, {"energy_pct": 102})
        study = a.get("yield-screen", **q)
        self.assertEqual(study["settings"]["energy_pct"], 102)
        self.assertEqual(study["model"], "LINKED@1")

    def test_guardrails(self):
        a = self.a
        for changes in [
            {},
            {**THREE, "M05.02": "GOX84@1"},
            {"M16.01": "M21.FGA@1"},
            {"M05.02": "GOX80@1"},
            {"M21.02": "M21.02.sites.9@1"},
            {"M23.01": "M23.01.settle_ms.10@1"},
        ]:
            with self.assertRaises(Error):
                a.get("yield-screen", changes=changes, reason="SS", target=90)
        for target in (True, 101, -1, "95", float("nan")):
            with self.assertRaises(Error):
                a.get("yield-screen", changes=GAS, reason="SS", target=target)
        self.assertFalse(a.get("yield-insights")["diagnosis"]["suggestions"])

    def test_balanced_and_capacity(self):
        a = self.a
        q = design(a, THREE)
        q["lot"] = {"qty": 24, "profile": "FULL", "prior": False}
        plan = a.get("yield-plan", **q)
        self.assertEqual(plan, a.get("yield-plan", **q))
        self.assertEqual(plan["combinations"], 8)
        self.assertEqual(len(plan["rows"]), 6)
        for i in range(1, 4):
            self.assertEqual(
                {w["combination"] for w in plan["assignments"] if w["block"] == i}, set(range(1, 9))
            )
        self.assertFalse(a.get()["lots"])
        q["repeats"] = 4
        with self.assertRaises(Error):
            a.get("yield-plan", **q)

    def test_execution_verification(self):
        a = self.a
        a.lot("Trial", 8, "M20")
        q = design(a, repeats=4)
        plan = submit(a, q)
        s = a.finish()
        result = a.get("yield-insights", experiment="Screen")
        check = result["verification"]
        self.assertEqual((check["planned"], check["matched"], check["baseline"]), (8, 8, 4))
        baseline, gas = check["rows"]
        self.assertTrue(baseline["por"])
        self.assertTrue(15 < gas["delta_pp"] < 60)
        self.assertLess(gas["yield_pct"], 90)
        self.assertAlmostEqual(gas["p"], 2 / 70)
        self.assertEqual(
            {h["recipe"] for h in result["diagnosis"]["suggestions"]}, set(THREE.values())
        )
        self.assertTrue(all(r["actual"] == r["expected"] for r in check["audit"]))
        t = min(w["published_ms"] for w in result["wafers"])
        partial = a.get("yield-insights", experiment="Screen", as_of=str(t - 1))["verification"]
        self.assertEqual((partial["matched"], partial["planned"]), (0, 8))
        self.assertTrue(all(r["p"] is None for r in partial["rows"]))
        with self.assertRaises(Error):
            a.get("yield-plan", **q)
        with ZipFile(
            io.BytesIO(improvement.workbook(result, None, plan, {"target": 99, "plan": q}))
        ) as z:
            self.assertIn("UID 대조", z.read("xl/workbook.xml").decode())
        # A mismatched execution is excluded without changing the stored plan.
        wrong = deepcopy(s)
        job = result["wafers"][0]["job"]
        wrong["jobs"][job]["recipe"] = "bad"
        review = improvement.verification(wrong, a.store.master, result)
        affected = {w["uid"] for w in result["wafers"] if w["job"] == job}
        self.assertEqual(len(affected), 4)
        self.assertEqual(review["matched"], 8 - len(affected))
        self.assertEqual(
            affected, {r["uid"] for r in review["audit"] if r["status"] == "실행 조건 불일치"}
        )
        self.assertEqual(a.get("yield-insights", experiment="Screen")["verification"], check)

    def test_screen_export_constraints(self):
        a = self.a
        q = {"filters": {"as_of": 0}, "target": 95, "screen": None, "plan": None}
        with ZipFile(io.BytesIO(a.get("yield-experiment.xlsx", **q))) as z:
            self.assertIn("실측 요약", z.read("xl/workbook.xml").decode())
        for update in (
            {"filters": {"as_of": 1}},
            {"plan": design(a)},
            {"target": False},
            {"screen": {"changes": GAS, "reason": "SS", "target": 88}},
        ):
            with self.assertRaises(Error):
                a.get("yield-experiment.xlsx", **(q | update))

    def test_compare_real_tool_history_with_neutral_screen(self):
        a = self.a
        q = {"changes": GAS, "reason": "SS", "target": 95}
        ideal = a.get("yield-screen", **q)
        a.send(
            "SET_TOOL_MODEL",
            "FGA-01",
            {
                "settings": {
                    "enabled": True,
                    "bias_pct": 0.25,
                    "drift_pct": 1,
                    "event": "TEMPERATURE",
                    "magnitude": 4,
                    "chance_pct": 100,
                }
            },
        )
        a.lot("Trial", 6, "M20")
        submit(a, design(a))
        a.finish()
        a.send("SET_TOOL_MODEL", "FGA-01", {"settings": {"enabled": False}})
        result = a.get("yield-insights", experiment="Screen")
        v = result["verification"]
        self.assertEqual((v["incident_wafers"], v["matched"]), (6, 6))
        for row in v["audit"]:
            tool, tester = row["equipment"]
            self.assertTrue(tester["tool"].startswith("ETEST-"))
            self.assertEqual(
                (tool["tool"], tool["event"], tool["magnitude"]), ("FGA-01", "TEMPERATURE", 4)
            )
            self.assertGreaterEqual(tool["offset_pct"], 0.25)
        early = a.get("yield-insights", experiment="Screen", as_of="1")["verification"]
        self.assertTrue(early is None or not any(r["equipment"] for r in early["audit"]))
        self.assertEqual(ideal, a.get("yield-screen", **q))
        with ZipFile(io.BytesIO(improvement.workbook(result, None, None, {"target": 95}))) as z:
            self.assertIn("장비 이력", z.read("xl/workbook.xml").decode())
            self.assertIn("TEMPERATURE", z.read("xl/sharedStrings.xml").decode())

    def test_full_route(self):
        a = self.a
        a.lot("Trial", 8, "FULL")
        q = design(a, THREE, 1)
        submit(a, q)
        a.finish()
        report = a.get("yield-insights", experiment="Screen")
        audit = report["verification"]
        self.assertEqual((audit["matched"], len(audit["rows"]), audit["baseline"]), (8, 8, 1))
        self.assertTrue(all(r["p"] is None for r in audit["rows"]))
