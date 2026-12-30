"""Verify M23 tables against published observations and existing yield groups."""

import io
import json
import unittest
from xml.etree import ElementTree
from zipfile import ZipFile

from virfab import electrical

from .scenario import Scenario


class ElectricalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        a = cls.a = Scenario()
        cls.addClassCleanup(a.tmp.cleanup)
        for key in ("A", "B"):
            a.lot(key, 2)
            if key == "A":
                a.experiment("Test", [key])
            a.release(key)
        cls.state = a.finish()

    def test_both_levels_match_existing_results(self):
        a = self.a
        report = a.get("m23-summary")
        self.assertEqual(
            [m["spec"] for m in report["metrics"]],
            ["2.25 ~ 2.45", "≥ 110", "≤ 130", "≤ 20", "|Ig| ≤ 10"],
        )
        for by, rows in [("lot", "lots"), ("uid", "wafers")]:
            for k, reason, _ in electrical.COLUMNS:
                previous = a.get("yield", group_by=by, metric=k)["items"]
                expected = {r["group"]: r for r in previous}
                self.assertEqual(len(report[rows]), len(expected))
                for item in report[rows]:
                    r = expected[item[by]]
                    self.assertEqual(r["yield_ratio"], item["yield_ratio"])
                    self.assertEqual(r["bins"], item["bins"])
                    for key, val in item["metrics"][k].items():
                        if key == "out":
                            self.assertEqual(val, r["reasons"].get(reason, 0))
                        elif isinstance(val, float):
                            self.assertAlmostEqual(val, r[key])
                        else:
                            self.assertEqual(val, r[key])
        self.assertEqual(a.get("m23-summary", uid="A-W01")["lots"][0]["wafers"], 1)
        self.assertEqual(a.get("m23-summary", lot="B")["wafers"][0]["uid"], "B-W01")
        self.assertEqual(
            a.get("m23-summary", experiment="Test")["lots"], report["lots"][:1]
        )
        self.assertEqual(a.get("m23-summary", uid="absent")["lots"], [])

    def test_waiting_and_partial_yield(self):
        a = self.a
        out = self.state["lots"]["A"]["fab_out_ms"]
        self.assertFalse(a.get("m23-summary", lot="A", as_of=out - 1)["lots"])
        waiting = a.get("m23-summary", lot="A", as_of=out)["lots"][0]
        self.assertEqual(waiting["published"], 0)
        self.assertIsNone(waiting["yield_ratio"])
        first = min(
            p["published_ms"]
            for p in self.state["publications"]
            if p["step"] == "M23.01" and p["lot"] == "A"
        )
        report = a.get("m23-summary", lot="A", as_of=first)
        lot = report["lots"][0]
        self.assertEqual((lot["published"], lot["wafers"], lot["valid"]), (1, 2, 621))
        rows = a.get("observations", lot="A", step="M23.01", as_of=first, limit=1000)["items"]
        self.assertEqual(lot["yield_ratio"], sum(r["bin"] == "PASS" for r in rows) / 621)
        self.assertEqual(
            lot["metrics"]["ss_mVdec"]["out"], sum("SS" in r["reasons"] for r in rows)
        )
        self.assertEqual(sum(r["valid"] for r in report["wafers"]), 621)

    def test_hold_without_numeric_results(self):
        class Sample:
            def execute(self, sql, args):
                return self

            def fetchone(self):
                return [
                    json.dumps(
                        [
                            dict.fromkeys([k for k, _, _ in electrical.COLUMNS], None)
                            | {"reasons": ["CONTACT"]}
                        ]
                    )
                ]

        sample = {
            "step": "M23.01",
            "id": "s",
            "uid": "U",
            "lot": "A",
            "bins": {"HOLD": 1},
        }
        result = electrical.report(Sample(), {"id": "R", "lots": {}}, [sample], 10, {})
        for group in ["lots", "wafers"]:
            row = result[group][0]
            self.assertIsNone(row["yield_ratio"])
            self.assertEqual(row["bins"]["HOLD"], 1)
            self.assertIsNone(row["metrics"]["ig_pA"]["mean"])
            self.assertEqual(row["metrics"]["ig_pA"]["missing"], 1)

    def test_workbook(self):
        report = self.a.get("m23-summary")
        with ZipFile(io.BytesIO(electrical.workbook(report, "A"))) as book:
            strings = [
                "".join(si.itertext())
                for si in ElementTree.fromstring(book.read("xl/sharedStrings.xml"))
            ]
            for idx in (1, 2):
                root = ElementTree.fromstring(
                    book.read(f"xl/worksheets/sheet{idx}.xml")
                )
                rows = root.findall(".//{*}row")
                self.assertEqual(len(rows), 5)
                self.assertEqual(
                    strings[int(root.find(".//{*}c[@r='M2']/{*}v").text)], "|Ig| ≤ 10"
                )
                self.assertEqual(root.find(".//{*}pane").get("ySplit"), "3")
            self.assertNotIn("B-W01", strings)
            self.assertIn("A-W02", strings)
