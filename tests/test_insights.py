"""Published M23, actual recipe groups and per-UID metrology joins."""

import io
import unittest
from zipfile import ZipFile

from virfab import insights, study
from virfab.commands import Error

from .scenario import Scenario
from .test_lot_trials import issue, request


def populate(a):
    a.lot("L", 8, "M20")
    request(a, "Gas", "M21.01", "M21.FGA@1", [5, 6, 7, 8])
    issue(a, "Gas")
    a.release("L")
    a.lot("Ref", 4, "M20")
    a.release("Ref")
    a.finish()


class InsightsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.a = Scenario("Yield-Lab")
        cls.addClassCleanup(cls.a.tmp.cleanup)
        populate(cls.a)
        cls.r = cls.a.get("yield-insights")

    def test_combined(self):
        r = self.r
        self.assertEqual(r["totals"]["valid"], 12 * 621)
        self.assertEqual(r["matched"], 12)
        self.assertEqual(len(r["trends"]["lot"]), 2)
        self.assertEqual(len(r["correlations"]), 19)
        self.assertEqual(r["candidates"][0]["step"], "M21.01")
        self.assertTrue(15 < r["candidates"][0]["gap_pp"] < 60)
        self.assertAlmostEqual(
            sum(d["loss_pp"] for d in r["reasons"]), 100 - r["totals"]["yield_pct"]
        )
        inline = self.a.get("inline", step="M21.02", metric="sspost")
        points = {i["uid"]: i for i in inline["rows"]}
        for w in r["wafers"]:
            i = points[w["uid"]]
            self.assertEqual(w["sources"]["M21.02"]["samples"], [i["sample"]])
            self.assertAlmostEqual(w["inline"]["sspost"], i["mean"])
            self.assertNotIn("Lg", w["inline"])
        missing = self.a.get("yield-insights", step="M07.06")
        self.assertEqual(missing["matched"], 0)
        self.assertFalse(missing["tools"])
        self.assertFalse(missing["comparisons"])

    def test_as_of(self):
        t = self.r["wafers"][0]["published_ms"]
        one = self.a.get("yield-insights", start=str(t), as_of=str(t))
        self.assertEqual(
            one["totals"]["wafers"], sum(w["published_ms"] == t for w in self.r["wafers"])
        )
        self.assertEqual(one["trends"]["day"][0]["bucket"], t // insights.DAY)
        self.assertFalse(self.a.get("yield-insights", as_of=str(t - 1))["wafers"])
        for q in [
            {"as_of": str(t), "start": str(t + 1)},
            {"metric": "bad"},
            {"reason": "bad"},
            {"step": "bad"},
            {"reference": "missing"},
            {"extra": "1"},
        ]:
            with self.assertRaises(Error):
                self.a.get("yield-insights", **q)

    def test_experiment(self):
        r = self.a.get("yield-insights", experiment="Gas", metric="ss_mVdec")
        self.assertEqual({w["uid"] for w in r["controls"]}, {f"L-W0{i}" for i in range(1, 5)})
        self.assertEqual({w["uid"] for w in r["wafers"]}, {f"L-W0{i}" for i in range(5, 9)})
        (c,) = r["comparisons"]
        self.assertEqual((c["target"], c["n_base"], c["n_target"]), ("M21.FGA@1", 4, 4))
        self.assertAlmostEqual(c["p"], 2 / 70)
        self.assertTrue(-4 < c["difference"] < -0.5)
        self.assertAlmostEqual(c["relative_pct"], 100 * c["delta_pp"] / r["base"]["yield_pct"])
        self.assertTrue(all(w["changes"]["M21.01"] == c["target"] for w in r["wafers"]))
        reference = self.a.get("yield-insights", experiment="Gas", reference="Ref", lot="L")
        self.assertEqual({w["lot"] for w in reference["controls"]}, {"Ref"})
        self.assertEqual(reference["comparisons"][0]["target"], "L")
        self.assertFalse(self.a.get("yield-insights", lot="L", reference="L")["comparisons"])

    def test_overlapping_failures(self):
        d = {k: 2 for k in insights.FIELDS}
        row = insights.dies(
            [
                dict(d, bin="PASS", ig_pA="LT_0.50"),
                dict(d, bin="FAIL", reasons=["SS", "IG"]),
                dict(d, bin="FAIL", reasons=["SS"]),
                dict(d, bin="HOLD", ss_mVdec=100),
            ]
        )
        self.assertEqual(
            (row["valid"], row["held"], row["ss_mVdec"], row["counts"]["ig_pA"]), (3, 1, 2, 2)
        )
        ss, ig = insights.breakdown([row], row)[:2]
        self.assertEqual((ss["count"], ss["single"], ss["shared"], ss["loss_pp"]), (2, 1, 1, 50))
        self.assertEqual(ig["share_pct"], 25)
        self.assertIsNone(insights.dies([{"bin": "HOLD"}])["yield_pct"])

    def test_units_and_pm(self):
        w = self.r["wafers"][0]
        s = {
            "equipment": {
                "T": {
                    "pm": [[10, 12], [25, 30], [44, 55]],
                    "automatic_services": [{"start_ms": 25}],
                }
            }
        }
        rows = [
            dict(w, tool="T", start_ms=t, recipe=str(t), published_ms=t * insights.DAY)
            for t in (1, 12, 30)
        ]
        tools, events = insights.by_tool(s, rows, 50, "SS")
        self.assertEqual(tools[0]["pm_count"], 2)
        self.assertEqual([w["cycle"] for w in rows], [0, 1, 2])
        self.assertEqual([e["automatic"] for e in events], [True, False])
        for e in events:
            self.assertEqual((e["before"]["wafers"], e["after"]["wafers"]), (1, 1))
            self.assertTrue(e["recipes_changed"])
        self.assertEqual([d["bucket"] for d in insights.trend(rows, "week")], [0, 1, 4])
        self.assertIsNone(insights.by_tool(s, rows[:1], 50, "SS")[1][0]["delta_pp"])

    def test_permutation(self):
        perm = insights.permutation
        self.assertIsNone(perm([0, 1], [1] * 8)[0])
        self.assertIsNone(perm([1] * 4, [1] * 4)[0])
        self.assertAlmostEqual(perm([0] * 4, [1] * 4)[0], 2 / 70)
        result = perm([0] * 18, [1] * 18)
        self.assertEqual(result, perm([0] * 18, [1] * 18))
        self.assertGreater(result[0], 0)
        self.assertLess(result[0], 0.05)

    def test_workbook(self):
        sheets = insights.sheets(self.r)
        self.assertEqual(len(sheets), 16)
        self.assertEqual(len(sheets["Wafer 통합표"]), 12)
        self.assertEqual(len(sheets["계측 근거"]), 12)
        with ZipFile(io.BytesIO(study.workbook(sheets))) as z:
            self.assertIn("정비 전후", z.read("xl/workbook.xml").decode())
            self.assertNotIn(b"<f>", z.read("xl/worksheets/sheet10.xml"))
