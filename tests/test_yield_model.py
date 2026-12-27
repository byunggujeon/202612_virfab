"""Versioned, process-driven M23 yield. All runs and snapshots are disposable."""

import unittest
from pathlib import Path
from unittest.mock import patch

from virfab.physics import LEGACY_MODEL, MODEL
from virfab.store import Store, restore

from .scenario import Scenario
from .test_improvement import GAS, THREE
from .test_lot_trials import issue, request


class YieldModelTests(unittest.TestCase):
    def test_full_lot_can_pass_without_bypassing_die_limits(self):
        a = Scenario(seed=101)
        self.addCleanup(a.tmp.cleanup)
        a.lot("L", 3, "FULL")
        for step, recipe in THREE.items():
            request(a, step, step, recipe, [1, 2, 3])
            issue(a, step)
        a.release("L")
        s = a.finish()
        self.assertEqual(s["lots"]["L"]["lifecycle"], "CLOSED")
        self.assertEqual(s["results"]["valid"], 3 * 621)
        self.assertEqual(s["results"]["yield_ratio"], 1)
        for uid in s["lots"]["L"]["uids"]:
            rows = a.get("observations", uid=uid, step="M23.01", limit=1000)["items"]
            self.assertEqual(len(rows), 621)
            for row in rows:
                self.assertEqual(row["bin"], "PASS")
                self.assertLessEqual(row["ss_mVdec"], 130)
                self.assertGreaterEqual(row["ion_uA"], 90)
                self.assertTrue(2.1 <= row["vth_V"] <= 2.7)
                for metric, high in (("ig_pA", 10), ("ioff_pA", 100)):
                    self.assertTrue(row[metric] == "LT_0.50" or row[metric] <= high)

    def test_process_window_across_seeds(self):
        for seed in (1, 101, 81220):
            with self.subTest(seed=seed):
                a = Scenario(seed=seed)
                self.addCleanup(a.tmp.cleanup)
                result = a.get("yield-screen", reason="SS", target=99, changes=THREE)
                self.assertEqual(result["base_model"], MODEL)
                rows = {frozenset(r["changes"]): r for r in result["rows"]}
                self.assertEqual(len(rows), 8)
                por = rows[frozenset()]
                self.assertTrue(20 <= por["yield_pct"] <= 50)
                self.assertGreater(por["failures"]["SS"], 0)
                self.assertGreater(por["failures"]["IG"], 0)
                for keys, row in rows.items():
                    self.assertEqual(row["valid"], 4 * 621)
                    self.assertEqual(row["held"], 0)
                    self.assertAlmostEqual(row["yield_pct"], row["passed"] * 100 / row["valid"])
                    self.assertEqual(row["meets"], len(keys) == 3)
                    if len(keys) == 1:
                        self.assertLess(row["yield_pct"], 90)
                    for factor in keys:
                        self.assertGreater(row["yield_pct"], rows[keys - {factor}]["yield_pct"])
                self.assertLess(rows[frozenset(GAS)]["ss_mVdec"], por["ss_mVdec"])
                if seed == 101:
                    # Check the other selectable anneal settings, including hotter/longer N2.
                    for recipe, variant in a.store.master.variants.items():
                        if variant["step"] != "M21.01" or recipe == GAS["M21.01"]:
                            continue
                        trial = a.get(
                            "yield-screen", reason="SS", target=99, changes={"M21.01": recipe}
                        )
                        changed = next(r for r in trial["rows"] if r["changes"])
                        self.assertLess(changed["yield_pct"], 90, recipe)

    def test_legacy_snapshot_fork_and_new_run_are_independent(self):
        # Emulate a saved v1 Run before starting this version of the server.
        with patch("virfab.engine.MODEL", LEGACY_MODEL):
            a = Scenario("Old")
        self.addCleanup(a.tmp.cleanup)
        a.send("CHECKPOINT", args={"checkpoint_id": "Base"}, rev=1)
        backup = Path(a.tmp.name) / "old.db"
        a.store.backup(backup)
        target = Path(a.tmp.name) / "restored.db"
        restore(backup, target)
        a.store = Store(target)
        a.send("FORK", args={"checkpoint_id": "Base", "new_id": "Branch"}, rev=a.get()["rev"])
        a.run = "New"
        a.create(101)
        for name, version in (("New", MODEL), ("Branch", LEGACY_MODEL)):
            a.run = name
            a.send(
                "APPLY_LOT",
                "Gas",
                {
                    "lot": "L",
                    "title": "Gas",
                    "objective": "Compare",
                    "slot_rev": 0,
                    "create": {"qty": 4, "carrier": "C", "plan_rev": "M20"},
                    "rows": [
                        {"step": "M21.01", "recipe": "R-M21.01@1", "target": ["L-W01", "L-W02"]},
                        {"step": "M21.01", "recipe": "M21.FGA@1", "target": ["L-W03", "L-W04"]},
                    ],
                },
            )
            issue(a, "Gas")
            a.release("L")
            s = a.finish()
            self.assertEqual(s["lots"]["L"]["snapshot"]["model_rev"], version)
            self.assertEqual({p["model"] for p in s["publications"]}, {version})
            report = a.get("yield-insights", experiment="Gas", reason="SS")
            control = report["base"]["yield_pct"]
            treated = report["comparisons"][0]["yield_pct"]
            screen = a.get("yield-screen", changes=GAS, target=95, reason="SS")
            self.assertEqual(screen["model"], version)
            if version == LEGACY_MODEL:
                self.assertEqual(report["totals"]["passed"], 1240)
                self.assertEqual(control, 0)
                self.assertGreater(treated, 99)
                self.assertEqual(screen["rows"][-1]["yield_pct"], 0)
            else:
                self.assertTrue(20 <= control <= 50)
                self.assertTrue(control < treated < 90)
                self.assertFalse(screen["rows"][0]["meets"])
        self.assertEqual(a.store.query(a.token, ["runs", "Old"], {})["model"], LEGACY_MODEL)
