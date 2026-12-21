"""Lot amendments, response-chain isolation and observation-only research reports."""

import csv
import io
import unittest
import zipfile
from xml.etree import ElementTree

import numpy as np

from virfab import data, response, study
from virfab.master import Master
from virfab.physics import Model

from .scenario import Scenario
from .test_lot_trials import issue, request


def linked(a, settings=None, expect="OK"):
    a.run = "Study"
    a.send(
        "CREATE_RUN",
        args={
            "response": response.VERSION,
            "settings": settings or {},
            "master_rev": a.store.master.version,
            "mode": "DYNAMIC",
            "seed": 101,
        },
        rev=0,
        expect=expect,
    )


def change(a, step, items, cancel=False, name="E", **extra):
    patch = {step: {f"L-W{i:02}": v for i, v in items.items()}}
    if cancel:
        a.send("REQUEST_CANCEL", name, {"jobs": [step], "impact": patch}, **extra)
    else:
        a.send("REVISE", name, {"affected": [step], "patch": patch, "reason": "review"}, **extra)


def publish(a, name="E"):
    e = a.get()["experiments"][name]
    c = e["change"]
    if c["status"] == "REVIEW":
        a.send("CONFIRM_CANCEL", name, {"job_revs": c["job_revs"], "approvals": [c["hash"]]})
    else:
        a.send("ALLOCATE", name, {"reservation_rev": e["rev"], "assignments": c["rows"]})
        c = a.get()["experiments"][name]["change"]
        a.send("APPROVE", name, {"decision": "APPROVE", "content_hash": c["hash"]})
        a.send("ISSUE", name, {"expected_revs": c["job_revs"], "approval_ids": [c["hash"]]})


class Research(unittest.TestCase):
    def setUp(self):
        self.a = Scenario()
        self.addCleanup(self.a.tmp.cleanup)

    def gas(self):
        request(self.a, "E", "M21.01", "M21.FGA@1", [1, 2], "M20")
        issue(self.a, "E")

    def test_edit_add_cancel_and_original_eps(self):
        a = self.a
        self.gas()
        before = a.get()["eps"]
        change(a, "M21.01", {2: "M21.01.temp_C.390@1", 3: "M21.FGA@1"})
        a.release("L", expect="EPS_REQUIRED")
        publish(a)
        change(a, "M21.01", {1: "M21.FGA@1"}, True)
        publish(a)
        a.release("L")
        s = a.finish()
        self.assertEqual(s["lots"]["L"]["lifecycle"], "CLOSED")
        self.assertEqual([s["eps"][k] for k in before], list(before.values()))
        e = s["experiments"]["E"]
        self.assertEqual(e["plan_rev"], 3)
        self.assertEqual(e["reservation"]["uids"], ["L-W02", "L-W03"])
        self.assertEqual(len(e["versions"]), 2)
        self.assertEqual(len(e["trial_history"]), 2)
        self.assertEqual(a.get("coverage", experiment="E")["totals"]["valid"], 1272)
        self.assertEqual(s["jobs"]["L/M21.01"]["batch_uids"], ["L-W01", "L-W04"])

    def test_shared_withdrawal_is_detach(self):
        a = self.a
        self.gas()
        request(a, "Shared", "M21.01", "M21.FGA@1", [1])
        issue(a, "Shared")
        change(a, "M21.01", {1: "R-M21.01@1"}, expect="CONDITION_CONFLICT")
        change(a, "M21.01", {1: "M21.FGA@1", 2: "M21.FGA@1"}, True)
        self.assertEqual(
            [x["action"] for x in a.get()["experiments"]["E"]["change"]["edits"]], ["DETACH", "POR"]
        )
        publish(a)
        a.release("L")
        s = a.finish()
        self.assertEqual(s["experiments"]["E"]["status"], "CANCELLED")
        self.assertEqual(s["jobs"]["L/M21.01"]["batch_uids"], ["L-W01"])
        self.assertEqual(a.get("coverage", experiment="Shared")["totals"]["valid"], 636)
        self.assertFalse(a.get("coverage", experiment="E")["items"])

    def test_roles_rollback_and_return(self):
        a = self.a
        self.gas()
        change(
            a,
            "M21.01",
            {1: "R-M21.01@1"},
            token=a.store.account("Other", ["PI"]),
            expect="FORBIDDEN",
        )
        change(a, "M21.01", {1: "GOX84@1"}, expect="INVALID_TARGET")
        change(a, "M21.01", {1: "R-M21.01@1"})
        request(a, "Racing", "M20.02", "R-M20.02@1", [1], expect="LOCKED")
        e = a.get()["experiments"]["E"]
        a.send(
            "ALLOCATE",
            "E",
            {"reservation_rev": e["rev"], "assignments": e["rows"]},
            expect="CHANGED",
        )
        a.send("RETURN", "E", {"feedback": "keep"})
        self.assertEqual(a.get()["experiments"]["E"]["plan_rev"], 1)
        change(a, "M21.01", {1: "M21.FGA@1"}, True)
        a.send("CONFIRM_CANCEL", "E", {"approvals": [], "job_revs": {}}, expect="CHANGED")
        a.send("CANCEL", "E", {"scope": "ALL"})
        self.assertEqual(a.get()["experiments"]["E"]["rights"], e["rights"])

    def test_inflight_guard_and_historical_coverage(self):
        a = self.a
        self.gas()
        change(a, "M21.02", {1: "M21.02.sites.13@1"})
        publish(a)
        a.release("L")
        a.send("STEP")
        change(a, "M21.01", {1: "R-M21.01@1"}, expect="STARTED")
        change(a, "M21.02", {1: "M21.02.sites.25@1"})
        first = a.get()["ms"]
        s = a.finish()
        self.assertEqual(s["lots"]["L"]["wait"], "TRIAL_APPROVAL")
        previous = s["jobs"]["L/M21.01"]
        publish(a)
        a.send("ADVANCE", args={"until": s["ms"] + 400000000})
        s = a.get()
        self.assertEqual(previous, s["jobs"]["L/M21.01"])
        self.assertEqual(s["lots"]["L"]["lifecycle"], "CLOSED")
        self.assertEqual(a.get("coverage", experiment="E", as_of=first)["totals"]["planned"], 1296)
        self.assertEqual(a.get("coverage", experiment="E")["totals"]["valid"], 1332)

    def test_linked_defaults_and_limits(self):
        a = self.a
        linked(a, {"energy_pct": 177}, expect="INVALID_MASTER")
        linked(a, {"focus_um": True}, expect="INVALID_MASTER")
        linked(a)
        self.assertEqual(a.get()["settings"]["oxidation_s"], 1800)
        self.assertEqual(
            a.get("masters")["variants"]["M07.02.extra_ms.200@1"]["effect"], "물성·시간"
        )
        a.run = "FAB"
        self.assertEqual(a.get("masters")["variants"]["M07.02.extra_ms.200@1"]["effect"], "시간만")

    def test_linked_causality_and_por(self):
        m = Master()
        model = Model(m.grid)

        def simulate(link=True, dose=0, **edits):
            settings = {k: v[0] for k, v in response.LEVELS.items()} | edits
            s = {"M07.02_extra_ms": dose}
            for module in data.EFFECT.values():
                if link:
                    response.apply(model, s, module, 101, "L-W01", {"age": 50}, settings)
                else:
                    model.apply(s, module, 101, "L-W01", {"age": 50})
            return s

        old, por, treat = simulate(False), simulate(), simulate(dose=500)
        for field in old:
            np.testing.assert_allclose(por[field], old[field], atol=1e-12)
        self.assertTrue(np.all(treat["Lg"] < por["Lg"]))
        self.assertTrue(np.all(treat["Leff"] < por["Leff"]))
        self.assertTrue(np.all(treat["beta"] > por["beta"]))
        self.assertTrue(np.all(simulate(oxidation_C=910)["tox"] > por["tox"]))
        self.assertTrue(np.all(simulate(pressure_pct=104)["cap"] < por["cap"]))
        self.assertTrue(np.all(simulate(energy_pct=105)["M08_depth_nm"] > por["M08_depth_nm"]))

    def test_full_report_exports_and_time_bound(self):
        a = self.a
        linked(a, {"oxidation_s": 1830})
        request(a, "E", "M07.02", "M07.02.extra_ms.500@1", [1, 2], "FULL")
        issue(a, "E")
        a.release("L")
        s = a.finish()
        j = s["jobs"]["L/M05.02"]
        self.assertEqual(j["end_ms"] - j["start_ms"], 7230000)
        self.assertEqual(s["lots"]["L"]["lifecycle"], "CLOSED")
        args = {"step": "M07.02", "metric": "ion_uA", "experiment": "E"}
        self.assertEqual(len(a.get("study", **args)["wafers"]), 2)
        r = a.get("study", **args, control="include")
        self.assertEqual(len(r["wafers"]), 4)
        self.assertEqual(sum(g["valid"] for g in r["groups"]), 2484)
        self.assertEqual(len(r["maps"][r["por"]]), 621)
        self.assertIn("Lg", [c["metric"] for c in r["correlations"]])
        self.assertFalse(a.get("study", **args, as_of=0)["groups"])
        with zipfile.ZipFile(io.BytesIO(study.export(r, r["por"], "xlsx"))) as book:
            self.assertEqual(
                len([n for n in book.namelist() if n.startswith("xl/worksheets/sheet")]), 6
            )
            for n in book.namelist():
                if n.endswith(".xml"):
                    ElementTree.fromstring(book.read(n))
        records = list(
            csv.DictReader(io.StringIO(study.export(r, r["por"], "csv").decode("utf-8-sig")))
        )
        self.assertEqual(len(records), 4)
        self.assertEqual({row["role"] for row in records}, {"대상", "동일 Lot POR"})

    def test_only_numeric_observations_enter_statistics(self):
        self.assertIsNone(study.correlation([(1, 2), (2, 3)]))
        self.assertIsNone(study.correlation([(1, 2), (1, 3), (1, 5)]))
        self.assertAlmostEqual(study.correlation([(1, 2), (2, 4), (3, 6)]), 1)
        x = study.describe([None, 1, "LT_0.50", 3])
        self.assertEqual((x["n"], x["mean"], x["below_limit"], x["missing"]), (2, 2, 1, 1))
