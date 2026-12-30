"""DOE preview, M23 comparisons and statistical guardrails."""

import io
import unittest
import zipfile
from collections import Counter
from xml.etree import ElementTree

import numpy as np

from virfab import data, quality, response, study
from virfab.commands import Error

from .scenario import Scenario
from .test_lot_trials import issue, request


class OptimizationTests(unittest.TestCase):
    def setUp(self):
        self.a = Scenario()
        self.addCleanup(self.a.tmp.cleanup)
        self.doe = {
            "lot": {"qty": 9, "profile": "FULL", "prior": False},
            "factors": {
                "M21.01": ["R-M21.01@1", "M21.FGA@1"],
                "M16.01": ["R-M16.01@1", "M16.LOW@1"],
            },
            "start": 2,
            "shuffle": True,
            "seed": 101,
            "repeats": 2,
        }

    def preview(self, **overrides):
        return self.a.get("doe", **(self.doe | overrides))

    def compare(self, sources, metric="ss_mVdec", minimum=2):
        return self.a.store.query(
            self.a.token,
            ["compare"],
            {
                "step": "M21.01",
                "sources": sources,
                "metric": metric,
                "minimum": minimum,
            },
        )

    def test_factorial_balance_capacity_and_repeatability(self):
        before = self.a.get()
        p = self.preview()
        self.assertEqual(p, self.preview())
        self.assertNotEqual(p, self.preview(seed=103))
        self.assertEqual(p["remaining"], 1)
        self.assertEqual(p["steps"], ["M16.01", "M21.01"])
        for block in (1, 2):
            rows = [r for r in p["assignments"] if r["block"] == block]
            self.assertEqual({r["combination"] for r in rows}, {1, 2, 3, 4})
            self.assertEqual(len({tuple(r["recipes"].items()) for r in rows}), 4)
        self.assertEqual(
            [r["uid"] for r in p["assignments"]], [f"W{i:02}" for i in range(2, 10)]
        )
        self.assertEqual(
            [r["combination"] for r in self.preview(shuffle=False)["assignments"]],
            [1, 2, 3, 4] * 2,
        )
        with self.assertRaisesRegex(Error, "DOE_CAPACITY"):
            self.preview(start=3)
        for levels in (["M21.FGA@1"] * 2, ["R-M21.01@1", "M16.LOW@1"], []):
            with self.assertRaisesRegex(Error, "DOE_LEVELS"):
                self.preview(factors={"M21.01": levels})
        self.assertEqual(before, self.a.get())

    def test_existing_conflict_stale_and_started(self):
        a = self.a
        a.lot("L", 4, "M20")
        args = {
            "lot": {"id": "L", "slot_rev": 1},
            "factors": {"M21.01": self.doe["factors"]["M21.01"]},
            "start": 1,
            "shuffle": False,
        }
        with self.assertRaisesRegex(Error, "STALE"):
            self.preview(lot={"id": "L", "slot_rev": 2})
        request(a, "Gas", "M21.01", "M21.FGA@1", [1])
        with self.assertRaisesRegex(Error, "CONDITION_CONFLICT"):
            self.preview(**args)
        issue(a, "Gas")
        a.release("L")
        a.send("STEP")
        with self.assertRaisesRegex(Error, "STARTED"):
            self.preview(**args)

    def test_execution_grouping_comparison_and_export(self):
        a = self.a
        sources = []
        for name in ("FAB", "Design"):
            if name == "Design":
                a.run = name
                a.create(101)
            a.lot("L", 8, "FULL")
            if name == "Design":
                p = self.preview(lot={"id": "L", "slot_rev": 1}, start=1)
                a.send(
                    "APPLY_LOT",
                    "Mix",
                    {
                        "lot": "L",
                        "slot_rev": 1,
                        "title": "Mix",
                        "objective": "effect",
                        "rows": p["rows"],
                    },
                )
                issue(a, "Mix")
            a.release("L")
            a.finish()
            sources.append({"run": name, "lot": "L"})
        sources[1]["experiment"] = "Mix"
        result = self.compare(sources)
        self.assertEqual(len(result["pairs"]), 8)
        self.assertEqual(sum(p["changed_other"] for p in result["pairs"]), 4)
        src = result["sources"][1]
        self.assertEqual(src["valid"], 8 * 621)
        self.assertEqual(len(src["groups"]), 4)
        self.assertTrue(any(g["best"] for g in src["groups"]))
        self.assertTrue(
            all(g["wafers"] == 2 and not g["matched_best"] for g in src["groups"])
        )
        self.assertTrue(
            all(
                not g["best"]
                for g in self.compare(sources, minimum=3)["sources"][1]["groups"]
            )
        )
        by_uid = {r["uid"]: r["recipe"] for r in src["wafers_detail"]}
        self.assertEqual(
            by_uid, {r["uid"]: r["recipes"]["M21.01"] for r in p["assignments"]}
        )
        book = study.workbook(quality.sheets(result))
        with zipfile.ZipFile(io.BytesIO(book)) as z:
            sheets = [n for n in z.namelist() if n.startswith("xl/worksheets/sheet")]
            self.assertEqual(len(sheets), 8)
            for n in sheets:
                ElementTree.fromstring(z.read(n))
        self.assertNotIn("interface_index", data.encode(result))
        with self.assertRaisesRegex(Error, "DUPLICATE_SOURCE"):
            self.compare(sources * 2)
        with self.assertRaisesRegex(Error, "FUTURE_DATA"):
            self.compare([dict(sources[1], as_of=a.get()["ms"] + 1)])
        past = self.compare([dict(sources[1], as_of=0)])["sources"][0]
        self.assertEqual(past["valid"], 0)
        self.assertEqual(past["groups"], [])

    def test_confirmations_and_unrelated_lots(self):
        a = self.a
        sources = []
        for name, seed in (("FAB", 101), ("Gas", 101), ("Other", 102)):
            if name != "FAB":
                a.run = name
                a.create(seed)
            a.lot("L", 3, "M20")
            if name == "Gas":
                request(a, "GasStudy", "M21.01", "M21.FGA@1", [1, 2, 3])
                issue(a, "GasStudy")
            if name == "Other":
                a.lot("K", 2, "M20")
                a.release("K")
            a.release("L")
            a.finish()
            sources.append({"run": name, "lot": "L"})
        r = self.compare([*sources, {"run": "Other", "lot": "K"}])
        self.assertEqual(len(r["pairs"]), 3)
        self.assertEqual(len(r["warnings"]), 2)
        self.assertEqual(r["sources"][3]["valid"], 1242)
        self.assertTrue(r["sources"][1]["groups"][0]["matched_best"])
        self.assertFalse(r["sources"][2]["groups"][0]["matched_best"])
        por, gas = (src["groups"][0] for src in r["sources"][:2])
        self.assertTrue(0 < gas["reasons"]["SS"] < por["reasons"]["SS"] < 3 * 621)
        self.assertTrue(0 < gas["reasons"]["IG"] < por["reasons"]["IG"])

    def test_capability_and_censoring(self):
        caps = quality.capability([2.32, 2.35, 2.38], "vth_V", 0)
        self.assertAlmostEqual(caps["cp"], 0.2 / 0.18)
        self.assertAlmostEqual(caps["cpk"], 0.1 / 0.09)
        self.assertIsNone(quality.capability([2.3] * 3, "vth_V", 0)["cpk"])
        self.assertIsNone(quality.capability([1, 2], "ig_pA", 1)["cpu"])
        self.assertAlmostEqual(
            quality.capability([126, 127, 128], "ss_mVdec", 0)["cpu"], 1
        )
        self.assertAlmostEqual(quality.capability([112, 113, 114], "ion_uA", 0)["cpl"], 1)

    def test_spc_limits_missing_and_alarm(self):
        def chart(xs):
            return quality.control(
                list(
                    reversed(
                        [
                            {"measured_ms": i, "uid": str(i), "value": x}
                            for i, x in enumerate(xs)
                        ]
                    )
                )
            )

        c = chart([1, 2, 3])
        self.assertAlmostEqual(c["ucl"], 2 + 3 / 1.128)
        self.assertAlmostEqual(c["mr_ucl"], 3.267)
        self.assertIsNone(chart([2, 2, 2])["ucl"])
        self.assertIsNone(chart([1, None, 4])["points"][2]["mr"])
        self.assertEqual(chart([1] * 20 + [100])["points"][-1]["alarm"], "I+MR")

    def test_versioned_strip_inputs_and_response(self):
        m = self.a.store.model
        settings = {k: v[0] for k, v in response.LEVELS.items()}

        def simulate(inputs):
            s = inputs.copy()
            for n in data.EFFECT.values():
                response.apply(m, s, n, 101, "L-W01", {"age": 50}, settings)
            return s

        ref = simulate({})
        for step, key in zip(
            response.STRIPS.values(),
            ("STI", "nplus", "Rsheet", "body", "Rc", "D16", "sspre"),
        ):
            q = {"extra_s": 5}
            self.assertFalse(response.inputs(step, q))
            change = response.inputs(step, q, response.STRIP_VERSION)
            self.assertNotEqual(change, {})
            self.assertTrue(np.any(simulate(change)[key] != ref[key]), step)
        a = self.a
        a.run = "Strip"
        a.send(
            "CREATE_RUN",
            args={
                "master_rev": a.store.master.version,
                "mode": "DYNAMIC",
                "response": response.STRIP_VERSION,
                "seed": 101,
            },
            rev=0,
        )
        self.assertEqual(
            Counter(v["effect"] for v in a.get("masters")["variants"].values()),
            {"물성": 70, "물성·시간": 260, "시간만": 115, "계측 위치": 60},
        )
