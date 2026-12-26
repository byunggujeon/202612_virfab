"""Published inline results, visit weighting, process attribution and saved reports."""

import csv
import io
import unittest
from statistics import stdev
from zipfile import ZipFile

from virfab import inline, p2
from virfab.commands import Error

from .scenario import Scenario
from .test_lot_trials import issue, request
from .test_p2 import admit, correct, retry
from .test_p2 import issue as issue_p2
from .test_research import linked

GATE = {"step": "M07.09", "metric": "Lg", "source": "M07.02"}


class InlineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        a = cls.a = Scenario()
        cls.addClassCleanup(a.tmp.cleanup)
        linked(a)
        a.lot("L", 4, "FULL")
        request(a, "Dose", "M07.02", "M07.02.extra_ms.500@1", [1, 2])
        issue(a, "Dose")
        a.release("L")
        cls.ms = a.finish()["ms"]

    def test_catalog(self):
        a = self.a
        catalog = a.get("masters")["inline"]
        self.assertEqual(len(catalog), 12)
        self.assertEqual(sum(len(c["metrics"]) for c in catalog.values()), 20)
        for step, info in catalog.items():
            for metric, unit in info["metrics"].items():
                with self.subTest(step=step, metric=metric):
                    r = a.get("inline", step=step, metric=metric)
                    self.assertEqual((r["uids"], r["unit"]), (4, unit))
                    self.assertTrue(
                        all(w["source_completed_ms"] <= w["start_ms"] for w in r["rows"])
                    )
                    self.assertEqual(r["chart"] is None, metric == "RESIDUE")
                    self.assertTrue(all(v["metric"] == metric for w in r["rows"] for v in w["raw"]))

    def test_recent_period_uses_publication_cutoff(self):
        a = self.a
        before = a.get("inline", **GATE)["rows"][0]["published_ms"]
        for hours in [8, 24, 72]:
            r = a.get("inline", **GATE, as_of=before, last_hours=hours)
            start = max(0, before - hours * 3600000)
            exact = a.get("inline", **GATE, as_of=before, start=start, end=before)
            self.assertEqual(r, exact)
            self.assertTrue(r["rows"])
            self.assertNotIn("last_hours", r["filters"])
        for params in [{"last_hours": 1}, {"last_hours": 8, "end": 10}]:
            with self.assertRaises(Error):
                a.get("inline", **GATE, **params)

    def test_time_scope_and_experiment(self):
        a = self.a
        r = a.get("inline", **GATE, lots=["L"], experiment="Dose")
        self.assertEqual([w["uid"] for w in r["rows"]], ["L-W01", "L-W02"])
        self.assertEqual(r["attempts"], 10)
        w = r["rows"][0]
        self.assertEqual(w["source_recipe"], "M07.02.extra_ms.500@1")
        self.assertEqual(w["n"], 5)
        self.assertEqual(a.get("inline", **GATE, as_of=w["published_ms"] - 1)["rows"], [])
        self.assertEqual(a.get("inline", **GATE, as_of=w["published_ms"])["rows"][0], w)
        one = a.get("inline", **GATE, start=w["measured_ms"], end=w["measured_ms"], uid=w["uid"])
        self.assertEqual(one["uids"], 1)
        self.assertEqual(a.get("inline", **GATE, source_recipe=w["source_recipe"])["uids"], 2)
        self.assertEqual(a.get("inline", **GATE, tool=w["source_tool"])["uids"], 0)
        self.assertEqual(a.get("inline", **GATE, lots=["X"])["rows"], [])

    def test_chamber_path(self):
        path = "CH1 → CH2 → CH3 → CH4"
        r = self.a.get("inline", step="M14.02", metric="Al", source_chamber=path, chamber="CH1")
        self.assertEqual(r["uids"], 4)
        w = r["rows"][0]
        self.assertEqual((w["source_basis"], w["basis"]), ("PVD 이력", "시간 모델"))
        self.assertEqual(r["groups"]["source_chamber"][0]["group"], "PVD-01 / " + path)
        self.assertEqual(r["groups"]["chamber"][0]["group"], "BMT-01 / CH1")

    def test_bad_filters(self):
        for extra in [
            {"metric": "Al"},
            {"lcl": 1},
            {"lsl": 2, "target": 2},
            {"lots": "L"},
            {"start": 9, "end": 1},
            {"as_of": self.ms + 1},
            {"source": "M07.09"},
            {"step": "M15.08", "metric": "RESIDUE", "target": 0},
        ]:
            with self.subTest(extra=extra), self.assertRaises(Error):
                self.a.get("inline", **(GATE | extra))

    def test_saved_versions_and_export(self):
        a = self.a
        f = GATE | {"lsl": 100, "usl": 101}
        args = {"metric_rev": inline.REV, "filters": f, "as_of": self.ms}
        viewer = a.store.account("reader", ["VIEW"])
        a.send("SAVE_ANALYSIS", "Gate", args, token=viewer, expect="FORBIDDEN")
        a.send("SAVE_ANALYSIS", "Gate", args)
        a.send("SAVE_ANALYSIS", "Gate", args, expect="STALE")
        a.send("SAVE_ANALYSIS", "Gate", args | {"filters": GATE}, rev=1)
        self.assertEqual(a.get("analyses")["items"], [])
        self.assertEqual(
            [r["rev"] for r in a.get("analyses", metric_rev=inline.REV)["items"]], [2, 1]
        )
        saved = a.get("analyses", id="Gate", rev=1)
        self.assertEqual(saved, a.get("inline", **f))
        self.assertEqual(saved["chart"]["alerts"], 4)
        readings = list(
            csv.DictReader(io.StringIO(inline.export(saved, "csv").decode("utf-8-sig")))
        )
        self.assertEqual(len(readings), 20)
        self.assertEqual(readings[0]["source_job"], saved["rows"][0]["source_job"])
        with ZipFile(io.BytesIO(inline.export(saved, "xlsx"))) as z:
            self.assertEqual(
                len([k for k in z.namelist() if k.startswith("xl/worksheets/sheet")]), 6
            )
            self.assertIn("규격 이탈", z.read("xl/sharedStrings.xml").decode())


class InlineQualityTests(unittest.TestCase):
    def test_site_weighting_and_exclusions(self):
        def value(x, v, i=1):
            return {"x_mm": x, "y_mm": 0, "repeat_id": i, "value": v, "quality": "OK"}

        r = inline.point_stats([value(0, 1), value(0, 3, 2), value(120, 8), value(-50, "LT_0.50")])
        self.assertEqual((r["mean"], r["delta"], r["nu"]), (5, 6, 60))
        self.assertEqual((r["n"], r["valid"], r["excluded"]), (2, 3, 1))
        self.assertIsNone(inline.point_stats([value(0, -1), value(1, 1)])["nu"])

    def test_spc_and_missing_visit(self):
        rows = [{"uid": str(i), "measured_ms": i, "mean": i, "excluded": 0} for i in range(1, 9)]
        f = {"lsl": -1, "usl": 7, "cl": 0, "lcl": -6, "ucl": 6}
        c = inline.spc(rows, f)
        self.assertAlmostEqual(c["capability"]["cp"], 8 / (6 * stdev(range(1, 9))))
        self.assertAlmostEqual(c["capability"]["cpk"], 2.5 / (3 * stdev(range(1, 9))))
        self.assertEqual(
            rows[-1]["alerts"], ["규격 이탈", "관리한계 이탈", "6점 상승", "중심선 한쪽 8점"]
        )
        self.assertAlmostEqual(inline.spc(rows, {})["ucl"], 4.5 + 3 / 1.128)
        rows[3]["excluded"] = 1
        c = inline.spc(rows, f)
        self.assertIsNone(c["capability"]["cp"])
        self.assertIsNone(rows[4]["mr"])
        self.assertEqual(rows[-1]["alerts"], ["규격 이탈", "관리한계 이탈"])

    def test_pm_history(self):
        a = Scenario()
        self.addCleanup(a.tmp.cleanup)
        a.lot("A", 2, "M20")
        a.release("A")
        a.send("ADVANCE", args={"until": 30000000})
        a.send("SET_PM", "FGA-01", {"start_ms": 30000001, "end_ms": 30600000, "scope": "TOOL"})
        a.send("ADVANCE", args={"until": 31000000})
        a.lot("B", 2, "M20")
        a.release("B")
        a.finish()
        r = a.get("inline", step="M21.02", metric="sspost")
        self.assertEqual(len(r["groups"]["source_pm"]), 2)
        self.assertEqual([w["source_last_pm"] for w in r["rows"]], [None, None, 30600000, 30600000])
        self.assertEqual(r["rows"][-1]["source_age"], 0)

    def test_retry_and_correct_as_of(self):
        a = Scenario()
        self.addCleanup(a.tmp.cleanup)
        admit(a, "A", 1, "FW-01")
        admit(a, "B", 2, "FW-01", True)
        issue_p2(a, {"A": "REF", "B": "EXP"})
        ms = a.finish()["ms"]
        f = {"step": "M15.08", "metric": "loss_obs", "uid": "B-W02"}
        before = a.get("inline", **f)
        self.assertEqual((before["attempts"], before["excluded"]), (26, 1))
        self.assertEqual(before["chart"]["capability"]["n"], 0)
        retry(a)
        a.send("ADVANCE", args={"until": ms + p2.RETRY_DELAY + 500000})
        after = a.get("inline", **f)
        w = after["rows"][0]
        self.assertEqual((after["attempts"], w["valid"], w["n"], w["excluded"]), (27, 26, 13, 0))
        self.assertEqual(a.get("inline", **f, as_of=ms), before)
        residue = f | {"metric": "RESIDUE"}
        snapshot = a.get("inline", **residue)
        row = next(
            r for r in a.get("observations", uid="B-W02")["items"] if r["metric"] == "RESIDUE"
        )
        correct(a, row, "CLEAR")
        self.assertEqual(a.get("inline", **residue)["rows"][0]["result"], "CLEAR")
        self.assertEqual(a.get("inline", **residue, as_of=ms)["rows"], snapshot["rows"])
