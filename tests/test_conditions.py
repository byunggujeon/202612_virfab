"""Exercise the condition catalog through both model bindings and complete Lot execution."""

import unittest
from collections import Counter

import numpy as np

from virfab import catalog, data, utilization
from virfab.commands import Error
from virfab.conditions import BOTH, MAP, PHYSICS, TIME
from virfab.master import Master
from virfab.physics import Model
from virfab.scheduling import duration

from .scenario import Scenario
from .test_lot_trials import issue, request


class ConditionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.master = Master()

    def test_catalog_is_bounded_and_single_factor(self):
        m = self.master
        counts = Counter(x["step"] for x in m.variants.values())
        self.assertEqual(len(counts), 101)
        self.assertEqual(len(m.tables["variants"]), 7)
        self.assertEqual(set(counts), {k for k, v in m.steps.items() if v["mode"] != "H"})
        self.assertEqual(set(counts.values()), {5})
        for v in m.variants.values():
            key = v["step"]
            with self.subTest(key=v["id"]):
                self.assertTrue(v["label"] and v["unit"])
                baseline = m.recipe(key, {})[1]
                name, value = v["override"].split("=")
                recipe, params = m.recipe(key, {key: v["id"]})
                self.assertEqual(recipe, v["id"])
                self.assertEqual(params, {**baseline, name: value})
                self.assertEqual(params == baseline, v["id"] == "GOX80@1")
                tool = m.steps[key]["choices"].split("|")[0]
                old = duration(m, key, baseline, tool, {}, 2)[0]
                new = duration(m, key, params, tool, {}, 2)[0]
                self.assertGreater(new, 0)
                self.assertEqual(new != old, v["effect"] in (TIME, BOTH))
                if v["effect"] == MAP:
                    sites = data.sites(params)
                    self.assertEqual(len(set(sites)), int(value))
                    self.assertTrue(set(data.SITES) <= set(sites) <= set(m.grid))

    def test_revisions_preserve_limits_and_reject_unknown_settings(self):
        m = self.master
        template = {"kind": "RECIPE", "id": "Thin@1", "template": "M14.01.Ti_nm.23@1", "unit": "nm"}
        for value in ("24", "0", "-1", "NaN", "50000"):
            with self.assertRaisesRegex(Error, "BAD_VALUE"):
                catalog.extend(m, [dict(template, value=value)])
        with self.assertRaisesRegex(Error, "BAD_UNIT"):
            catalog.extend(m, [dict(template, unit="s")])
        edit = {"kind": "RECIPE", "template": "GOX84@1", "unit": "nm"}
        changes = [dict(edit, id=f"Ox{i}@1", value=str(i)) for i in (81, 82, 83)]
        rev = catalog.extend(m, changes)
        self.assertEqual(sum(v["step"] == "M05.02" for v in rev.variants.values()), 5)
        self.assertEqual(rev.recipe("M05.02", {"M05.02": "Ox82@1"})[1], {"tox_nm": "82"})
        self.assertIn("M05.02.tox_nm.82@1", m.variants)
        self.assertNotIn("M05.02.tox_nm.82@1", rev.variants)
        with self.assertRaisesRegex(Error, "CONDITION_LIMIT"):
            catalog.extend(m, [*changes, dict(edit, id="Ox2@1", value="82.5")])

    def test_physical_conditions_reach_the_response_model(self):
        m = self.master
        model = Model(m.grid)
        base = {}
        for step, module in data.EFFECT.items():
            before = base.copy()
            if module == 2:
                before["dust"] = np.ones(len(m.grid), dtype=bool)
            if module == 20:
                before["surface19"] = np.ones(len(m.grid), dtype=bool)
            base = before.copy()
            model.apply(base, module, 101, "L-W01", {"age": 50})
            for v in m.variants.values():
                if v["step"] != step or v["effect"] not in (PHYSICS, BOTH) or v["id"] == "GOX80@1":
                    continue
                with self.subTest(recipe=v["id"]):
                    test = before.copy()
                    params = m.recipe(step, {step: v["id"]})[1]
                    model.apply(test, module, 101, "L-W01", dict(params, age=50))
                    self.assertTrue(any(not np.array_equal(test[k], base[k]) for k in base))

    def test_all_conditions_in_one_lot(self):
        self.run_catalog(False)

    def test_linked_catalog(self):
        self.run_catalog(True)

    def test_strip_catalog(self):
        self.run_catalog(True, "LINKED@2")

    def run_catalog(self, linked, version="LINKED@1"):
        a = Scenario()
        if linked:
            a.run = "Extended"
            a.send(
                "CREATE_RUN",
                args={
                    "master_rev": a.store.master.version,
                    "seed": 101,
                    "mode": "DYNAMIC",
                    "response": version,
                },
                rev=0,
            )
        self.addCleanup(a.tmp.cleanup)
        m = a.store.master
        a.lot("L", 6, "FULL")
        rows = []
        for step in m.steps:
            variants = [v for v in m.variants.values() if v["step"] == step]
            for i, v in enumerate(variants, 1):
                rows.append({"step": step, "recipe": v["id"], "target": [f"L-W{i:02}"]})
        a.send(
            "APPLY_LOT",
            "All",
            {"title": "All", "objective": "Test", "lot": "L", "slot_rev": 1, "rows": rows},
        )
        issue(a, "All")
        a.release("L")
        a.send("ADVANCE", args={"until": 1000000000})
        s = a.get()
        self.assertEqual(s["lots"]["L"]["lifecycle"], "CLOSED")
        self.assertEqual(s["results"]["valid"], 6 * 621)
        self.assertEqual(len(s["jobs"]), 613)
        for j in s["jobs"].values():
            if j["step"] in ("M15.05", "M21.01"):
                self.assertEqual(
                    max(t[3] for t in utilization.stages(m, j)), j["end_ms"] - j["start_ms"]
                )
            self.assertEqual(set(j["completed"]), set(j.get("batch_uids", s["lots"]["L"]["uids"])))
        executed = {(j["step"], u): j["recipe"] for j in s["jobs"].values() for u in j["completed"]}
        for row in rows:
            self.assertEqual(executed[row["step"], row["target"][0]], row["recipe"])
        for k, v in m.steps.items():
            self.assertEqual(executed[k, "L-W06"], v["recipe"])
        totals = a.get("coverage", experiment="All")["totals"]
        self.assertEqual(totals["planned"], 4720)
        self.assertEqual(totals["planned"], totals["valid"])
        with a.store.connect() as db:
            physical = data.read_state(db, a.run, "L-W01")
            self.assertEqual(float(physical["trench_nm"]), 430)
            self.assertEqual(float(physical["screen_s"]), 450)
            self.assertAlmostEqual(float(np.mean(physical["STI"])), 430, delta=10)
            baseline = data.read_state(db, a.run, "L-W06")
            self.assertNotIn("trench_nm", baseline)
            self.assertNotIn("screen_s", baseline)

    def test_p2_only_allows_reference_and_select(self):
        a = Scenario()
        self.addCleanup(a.tmp.cleanup)
        a.send(
            "APPLY_LOT",
            "P",
            {
                "title": "P",
                "objective": "compare",
                "lot": "L",
                "slot_rev": 0,
                "create": {"qty": 2, "carrier": "C", "plan_rev": "M15", "prior": "FW-01"},
                "rows": [{"step": "M15.05", "recipe": "M15.SELECT@1", "target": ["L-W01"]}],
            },
        )
        request(a, "Wrong", "M15.05", "M15.05.finish_s.118@1", [2], expect="P2_REQUIRED")
        request(a, "WrongStep", "M15.05", "M14.01.Ti_nm.23@1", [2], expect="INVALID_FLOW")
