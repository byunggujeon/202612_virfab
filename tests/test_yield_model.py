"""Versioned, process-driven M23 yield. All runs and snapshots are disposable."""

import unittest
from pathlib import Path
from unittest.mock import patch

from virfab.improvement import diagnosis
from virfab.physics import LEGACY_MODEL, MODEL, bin_device
from virfab.store import Store, restore

from .scenario import Scenario
from .test_improvement import GAS, THREE
from .test_lot_trials import issue, request


class YieldModelTests(unittest.TestCase):
    def test_m23_inclusive_limits_and_failure_reasons(self):
        for vt in (2.25, 2.45):
            for ig in (-10, 10):
                self.assertEqual(bin_device(vt, 130, 110, 20, ig), ("PASS", []))
        self.assertEqual(bin_device(2.2499999, 130, 110, 20, 10), ("FAIL", ["VTH"]))
        self.assertEqual(bin_device(2.4500001, 130, 110, 20, 10), ("FAIL", ["VTH"]))
        self.assertEqual(bin_device(2.35, 130, 109.999999, 20, 10), ("FAIL", ["ION"]))
        self.assertEqual(bin_device(2.35, 130, 110, 20.000001, 10), ("FAIL", ["IOFF"]))
        self.assertEqual(bin_device(2.35, 130, 110, 20, -10.000001), ("FAIL", ["IG"]))
        self.assertEqual(bin_device(2.1, 131, 90, 100, 11), ("FAIL", ["IG", "IOFF", "VTH", "SS", "ION"]))
        self.assertEqual(bin_device(2.1, 130, 90, 100, -10, die_spec=1), ("PASS", []))
        self.assertEqual(bin_device(None, 130, 110, 20, 10), ("HOLD", ["EXTRACTION"]))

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
        self.assertEqual(s["results"]["bins"]["PASS"], 1605)
        self.assertEqual(s["results"]["yield_ratio"], 1605 / 1863)
        for uid in s["lots"]["L"]["uids"]:
            rows = a.get("observations", uid=uid, step="M23.01", limit=1000)["items"]
            self.assertEqual(len(rows), 621)
            for row in rows:
                if row["bin"] == "FAIL":
                    self.assertTrue(row["reasons"])
                    continue
                self.assertEqual(row["bin"], "PASS")
                self.assertLessEqual(row["ss_mVdec"], 130)
                self.assertGreaterEqual(row["ion_uA"], 110)
                self.assertTrue(2.25 <= row["vth_V"] <= 2.45)
                for metric, high in (("ig_pA", 10), ("ioff_pA", 20)):
                    self.assertTrue(row[metric] == "LT_0.50" or abs(row[metric]) <= high)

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
                    self.assertEqual(row["meets"], row["yield_pct"] >= 99)
                    if len(keys) == 3:
                        self.assertLess(row["yield_pct"], 99)
                        self.assertGreater(row["failures"]["ION"], 0)
                        self.assertGreater(row["failures"]["IOFF"], 0)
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

    def test_same_model_different_die_specs(self):
        a = Scenario("Old")
        self.addCleanup(a.tmp.cleanup)
        with a.store.connect(True) as db:
            db.execute("UPDATE runs SET state=json_remove(state,'$.die_spec')")
        for run, spec, low in (("Old", 1, 90), ("New", 2, 110)):
            a.run = run
            if run == "New":
                a.create(101)
            a.lot("L", 1, "M20")
            a.release("L")
            a.finish()
            master = a.get("masters")
            self.assertEqual(master["die_spec"], spec)
            self.assertEqual(master["spec"]["ion_uA"][0], low)
            self.assertEqual(a.get("m23-summary")["metrics"][1]["spec"], f"≥ {low}")
            report = a.get("yield-insights", reason="VTH")
            self.assertEqual(report["die_spec"], spec)
            report["totals"]["vth_V"] = 2.37
            report["reasons"] = [{"reason": "VTH", "count": 1}]
            recipe = diagnosis(a.store.master, report)["suggestions"][0]["recipe"]
            override = a.store.master.variants[recipe]["override"]
            self.assertEqual(override, "dose_pct=102" if spec == 1 else "dose_pct=98")
        report = a.store.query(
            a.token,
            ["compare"],
            {
                "sources": [{"run": run, "lot": "L"} for run in ("Old", "New")],
                "step": "M21.01",
                "metric": "ion_uA",
                "minimum": 1,
            },
        )
        old, new = report["sources"]
        self.assertGreater(old["yield_pct"], new["yield_pct"])
        self.assertIsNone(new["delta_pp"])
        self.assertEqual(report["pairs"], [])
        self.assertIn("die_spec", report["warnings"][0])

    def test_legacy_snapshot_fork_and_new_run_are_independent(self):
        # Emulate a saved v1 Run before starting this version of the server.
        with patch("virfab.engine.MODEL", LEGACY_MODEL):
            a = Scenario("Old")
        self.addCleanup(a.tmp.cleanup)
        with a.store.connect(True) as db:
            db.execute("UPDATE runs SET state=json_remove(state,'$.die_spec')")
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
                self.assertEqual(s["die_spec"], 1)
                self.assertEqual(report["spec"]["vth_V"], "2.1 ~ 2.7")
                self.assertEqual(report["totals"]["passed"], 1240)
                self.assertEqual(control, 0)
                self.assertGreater(treated, 99)
                self.assertEqual(screen["rows"][-1]["yield_pct"], 0)
            else:
                self.assertEqual(s["die_spec"], 2)
                self.assertEqual(report["spec"]["vth_V"], "2.25 ~ 2.45")
                self.assertTrue(20 <= control <= 50)
                self.assertTrue(control < treated < 90)
                self.assertFalse(screen["rows"][0]["meets"])
        self.assertEqual(a.store.query(a.token, ["runs", "Old"], {})["model"], LEGACY_MODEL)
