"""Editable inspection plans and UID-level groups with actual carrier separation."""

import unittest
from copy import deepcopy

from virfab.p2 import MODEL

from .scenario import Scenario


class PlanningTests(unittest.TestCase):
    def setUp(self):
        self.a = Scenario()
        self.addCleanup(self.a.tmp.cleanup)

    def draft(self, profile="M20", flow=None, stops=None, p2=False):
        a = self.a
        a.lot("L", 4, profile, snapshot=not p2)
        lot = a.get()["lots"]["L"]
        if p2:
            a.send(
                "IMPORT_STATE",
                "L",
                {
                    "source": "SIM_INPUT",
                    "model_rev": MODEL,
                    "units": "F07",
                    "prior": "FW-01",
                    "uid_map": lot["slot_map"],
                },
            )
        a.send("CREATE_EXP", "E", {"scope": profile, "title": "Test", "objective": "Split"})
        steps = flow or lot["steps"]
        a.send(
            "EDIT_PLAN",
            "E",
            {
                "scope": profile,
                "base_rev": 1,
                "patch": {"M15.05": "M15.SELECT@1"} if p2 else {},
                "flow": steps,
                "stops": stops or [],
            },
        )
        rows = []
        for i, arm in enumerate(("REF", "EXP")):
            row = {
                "lot": "L",
                "target": lot["uids"][i::2],
                "step": steps[-1],
                "tools": a.store.master.steps[steps[-1]]["choices"].split("|"),
                "group_id": arm,
                "destination": {"id": arm, "carrier": "F-" + arm},
            }
            if profile == "M20" and i:
                row["conditions"] = {"M21.01": "M21.FGA@1"}
            rows.append(row)
        return rows

    def approve(self, rows):
        a = self.a
        e = a.get()["experiments"]["E"]
        lot = a.get()["lots"]["L"]
        a.send("EDIT_SPLIT", "E", {"rows": rows, "criteria": "Evaluate"})
        a.send("SUBMIT", "E", {"plan_rev": e["plan_rev"], "split_rev": 1})
        a.send(
            "RESERVE",
            "E",
            {
                "uids": lot["uids"],
                "slot_revs": {"L": 1},
                "ttl": 1800000,
                "windows": {"L": [0, len(e.get("flow", lot["steps"]))]},
            },
        )
        a.send("ALLOCATE", "E", {"reservation_rev": 5, "assignments": rows})
        exp = a.get()["experiments"]["E"]
        a.send("APPROVE", "E", {"content_hash": exp["hash"], "decision": "APPROVE"})
        return {"approval_ids": [exp["hash"]], "expected_revs": exp["lot_revs"]}

    def test_uid_gas_and_repeat(self):
        a = self.a
        steps = a.store.master.flows["M20"].copy()
        steps.insert(4, "M21.02")
        rows = self.draft(flow=steps)
        a.send("ISSUE", "E", self.approve(rows))
        s = a.get()
        self.assertEqual(s["experiments"]["E"]["issued_lots"], ["REF", "EXP"])
        self.assertEqual(s["lots"]["L"]["lifecycle"], "TRANSFERRED")
        self.assertEqual(s["lots"]["EXP"]["slot_map"], {"L-W02": 2, "L-W04": 4})
        self.assertEqual(s["eps"]["E/EXP/M21.02~2@1"]["visit"], 2)
        self.assertEqual(s["jobs"]["EXP/M21.01"]["params"]["gas"], "FGA")
        self.assertEqual(s["jobs"]["REF/M21.01"]["params"]["gas"], "N2")
        order = next(iter(s["sorts"].values()))
        self.assertEqual([scan["diff"] for scan in order["scans"]], [{}, {}])
        for lot in ("EXP", "REF"):
            a.release(lot)
        s = a.finish()
        self.assertEqual(s["results"]["valid"], 2484)
        self.assertTrue(s["inventory"]["balanced"])
        self.assertEqual(s["inventory"]["total"], 4)
        self.assertEqual(s["inventory"]["wafers"]["L-W02"]["path"], ["L", "EXP"])
        results = a.get("results", uid="L-W02", step="M21.02", experiment="E")["items"]
        self.assertEqual([r["visit"] for r in results], [1, 2])
        self.assertEqual(len({r["id"] for r in results}), 2)
        self.assertTrue(all(r["group_id"] == "EXP" for r in results))

    def test_invalid_partitions_and_rollback(self):
        a = self.a
        rows = self.draft()
        for bad, code in (
            (["L-W01", "L-W04"], "CONSERVATION"),
            (["L-W02"], "CONSERVATION"),
            ([], "INVALID_SPLIT"),
        ):
            invalid = deepcopy(rows)
            invalid[1]["target"] = bad
            a.send("EDIT_SPLIT", "E", {"rows": invalid, "criteria": "test"}, expect=code)
        invalid = deepcopy(rows)
        invalid[1]["destination"]["id"] = "L"
        a.send("EDIT_SPLIT", "E", {"rows": invalid, "criteria": "test"}, expect="SLOT")
        rows[1]["tools"] = ["ETEST-01"]
        args = self.approve(rows)
        a.send("FAIL", "ETEST-01", {"scope": "TOOL", "affected": [], "cause": "review"})
        a.send("ISSUE", "E", args, expect="QUAL_FAIL")
        s = a.get()
        self.assertEqual(list(s["lots"]), ["L"])
        self.assertFalse(s["eps"] or s.get("sorts"))
        self.assertEqual(s["experiments"]["E"]["status"], "APPROVED")
        self.assertEqual(s["lots"]["L"]["qty"], 4)

    def test_inspection_order_and_gate(self):
        a = self.a
        a.send("CREATE_EXP", "E", {"scope": "FULL", "title": "Test", "objective": "plan"})
        steps = list(a.store.master.steps)
        i = steps.index("M05.03")
        steps[i : i + 2] = ["M05.04", "M05.03", "M05.03"]
        steps.remove("M06.02")

        def edit(path, stops, expect):
            a.send(
                "EDIT_PLAN",
                "E",
                {"base_rev": 1, "flow": path, "scope": "FULL", "patch": {}, "stops": stops},
                expect=expect,
            )

        for mandatory in ("M05.02", "M07.05", "M15.08", "M20.02", "M22.02"):
            edit([step for step in steps if step != mandatory], [], "INVALID_FLOW")
        edit(["M05.03", *steps], [], "INVALID_FLOW")
        edit(steps, [steps.index("M20.01")], "INVALID_STOP")
        edit(steps, [i], "OK")
        self.assertEqual(a.get()["experiments"]["E"]["flow"], steps)

    def test_plan_stop_and_release(self):
        a = self.a
        rows = self.draft(stops=[2])
        rows = [dict(rows[0], target=a.get()["lots"]["L"]["uids"])]
        del rows[0]["destination"]
        a.send("ISSUE", "E", self.approve(rows))
        a.release("L")
        a.send("ADVANCE", args={"until": 30000000})
        s = a.get()
        self.assertEqual(s["holds"]["H1"]["after_job"], "L/M21.01")
        self.assertEqual(s["jobs"]["L/M21.02"]["state"], "PLANNED")
        a.send("RELEASE", "H1", {"hold_id": "H1", "evidence": "reviewed"})
        self.assertEqual(a.finish()["lots"]["L"]["lifecycle"], "CLOSED")

    def test_p2_same_parent(self):
        a = self.a
        rows = self.draft(profile="M15", p2=True)
        a.send("ISSUE", "E", self.approve(rows))
        for lot in ("REF", "EXP"):
            a.release(lot)
        s = a.finish()
        self.assertEqual(s["jobs"]["EXP/M15.05"]["params"]["select"], "0.95")
        self.assertEqual(s["jobs"]["REF/M15.05"]["params"]["select"], "1")
        report = a.get("p2", experiment="E")
        self.assertEqual([r["valid"] for r in report["lots"]], [52, 52])

    def test_spare_group_is_independent(self):
        a = self.a
        rows = self.draft()
        rows[1].pop("conditions")
        rows[1].update(group_id="SPARE", spare=True)
        rows[0]["tools"] = ["ETEST-02"]
        a.send("ISSUE", "E", self.approve(rows))
        s = a.get()
        self.assertEqual(s["experiments"]["E"]["spare_lots"], ["EXP"])
        self.assertEqual(s["experiments"]["E"]["issued_lots"], ["REF"])
        self.assertEqual(s["lots"]["EXP"]["jobs"], [])
        a.experiment("Next", ["EXP"], patch={"M21.01": "M21.FGA@1"}, tools=["ETEST-01"])
        for lot in ("REF", "EXP"):
            a.release(lot)
        s = a.finish()
        self.assertEqual(s["jobs"]["EXP/M23.01"]["tool"], "ETEST-01")
        self.assertEqual(s["jobs"]["REF/M23.01"]["tool"], "ETEST-02")
        self.assertEqual(
            {r["uid"] for r in a.get("results", experiment="E")["items"]}, {"L-W01", "L-W03"}
        )
        self.assertEqual(
            {r["uid"] for r in a.get("results", experiment="Next")["items"]}, {"L-W02", "L-W04"}
        )

    def test_three_groups_and_extra_wash(self):
        a = self.a
        steps = a.store.master.flows["M15"][:-1]
        steps.insert(7, "M15.07")
        rows = self.draft(profile="M15", flow=steps)
        third = deepcopy(rows[1])
        third["destination"] = {"id": "Third", "carrier": "F-3"}
        third["target"] = [rows[1]["target"].pop()]
        rows.append(third)
        a.send("ISSUE", "E", self.approve(rows))
        for lot in ("REF", "EXP", "Third"):
            a.release(lot)
        s = a.finish()
        self.assertEqual(len(s["sorts"]["S1"]["moved"]), 4)
        for name in ("REF", "EXP", "Third"):
            wash = s["jobs"][name + "/M15.07~2"]
            self.assertGreater(wash["end_ms"], wash["start_ms"])
            self.assertNotIn(name + "/M15.09", s["jobs"])
            self.assertEqual(s["lots"][name]["lifecycle"], "MODULE_DONE")

    def test_master_scope_edit(self):
        from virfab.catalog import extend

        master = extend(
            self.a.store.master,
            [
                {
                    "id": "Lab",
                    "kind": "FLOW",
                    "first": "M05.01",
                    "last": "M05.04",
                    "visits": ["M05.01", "M05.02", "M05.04", "M05.03", "M05.03"],
                }
            ],
        )
        self.assertEqual(master.flows["Lab"].count("M05.03"), 2)
        self.assertEqual(self.a.store.master.flows["FULL"].count("M05.03"), 1)

    def test_published_repeat_and_history_cleanup(self):
        from virfab.commands import Error

        a = self.a
        changes = [
            {
                "kind": "FLOW",
                "id": "Check",
                "first": "M05.02",
                "last": "M05.04",
                "visits": ["M05.02", "M05.04", "M05.03", "M05.03"],
            }
        ]
        version = a.send(
            "EDIT_MASTER",
            "Repeat",
            {"base_rev": a.store.master.version, "change_set": changes},
            rev=0,
        )["master_rev"]
        a.send("PUBLISH_MASTER", "Repeat", {"review_ids": [version], "effective_ms": 0}, rev=1)
        a.run = "Run2"
        a.send("CREATE_RUN", a.run, {"master_rev": version, "mode": "DYNAMIC", "seed": 101}, rev=0)
        a.lot("Input", 1, "Check")
        a.experiment("Read", ["Input"])
        a.release("Input")
        a.finish()
        records = a.get("results", experiment="Read")["items"]
        self.assertEqual([p["visit"] for p in records], [1, 2])
        self.assertEqual([p["position"] for p in records], [2, 3])
        a.run = "FAB"
        rows = self.draft()
        a.send("ISSUE", "E", self.approve(rows))
        a.release("REF")
        a.release("EXP")
        a.finish()
        report = a.get("yield", group_by="group_id")
        self.assertEqual({r["group"]: r["wafers"] for r in report["items"]}, {"EXP": 2, "REF": 2})
        info = a.store.query(a.token, ["history"], {})["items"]
        version = next(row["version"] for row in info if row["id"] == a.run)
        payload = {"scope": "lots", "confirm": "DELETE", "runs": {a.run: version}, "lots": ["EXP"]}
        with self.assertRaises(Error) as err:
            a.store.delete_history(a.token, payload)
        self.assertEqual(err.exception.body["code"], "SHARED_LINEAGE")
        payload["lots"] = ["L", "REF", "EXP"]
        a.store.delete_history(a.token, payload)
        state = a.get()
        self.assertFalse(
            any(
                state.get(k)
                for k in ("lots", "jobs", "sorts", "publications", "eps", "experiments")
            )
        )
