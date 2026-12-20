import unittest

from virfab.catalog import extend
from virfab.scheduling import route

from .scenario import Scenario


def install(name, template, node, y=34):
    return {
        "kind": "TOOL",
        "id": name,
        "template": template,
        "node": node,
        "y": y,
        "qualified": True,
    }


def flow(name, first, last):
    return {"kind": "FLOW", "id": name, "first": first, "last": last}


class DesignTests(unittest.TestCase):
    def setUp(self):
        self.a = Scenario()
        self.addCleanup(self.a.tmp.cleanup)

    def publish(self, changes, run="Pilot"):
        a = self.a
        v = a.send(
            "EDIT_MASTER", run, {"base_rev": a.get()["master_rev"], "change_set": changes}, rev=0
        )["master_rev"]
        a.send("PUBLISH_MASTER", run, {"review_ids": [v], "effective_ms": 0}, rev=1)
        a.run = run
        a.send("CREATE_RUN", run, {"master_rev": v, "mode": "DYNAMIC", "seed": 101}, rev=0)

    def test_empty_then_install_and_reopen(self):
        a = self.a
        self.publish([{"kind": "EMPTY", "id": "Blank"}])
        self.assertFalse(a.get()["stations"])
        err = a.send(
            "CREATE_LOT",
            "A",
            {
                "product": "NMOS_01",
                "qty": 1,
                "carrier": "F",
                "slot_map": {"W": 1},
                "plan_rev": "M23",
            },
            expect="MISSING_TOOL",
        )
        self.assertEqual(err["steps"], ["M22.01", "M22.02", "M23.01"])
        self.publish(
            [
                install("Send", "OUT-01", "S19"),
                install("Receive", "RCV-01", "S20"),
                install("Probe", "ETEST-01", "S22"),
                {"kind": "STOCKER", "id": "Shelf", "slots": 7, "node": "S21", "y": 26},
            ],
            "Rebuilt",
        )
        a.lot("A")
        a.send("RELEASE_LOT", "A", {"plan_rev": "M23", "ready_ms": 0, "handoff": "MANUAL"})
        a.send("STEP")
        manifest = {"carrier": "F-A", "slot_map": {"A-W01": 1}}
        a.send("FAB_OUT", "A", {"manifest": manifest, "slot_rev": 1, "approval": "checked"})
        a.send("ADVANCE", args={"until": 1000000})
        lot = a.get()["lots"]["A"]
        self.assertEqual(lot["location"], "Receive")
        a.send("RECEIVE", "A", {"scan": manifest, "manifest_rev": 1}, rev=lot["transfer"]["rev"])
        s = a.finish()
        self.assertEqual(s["lots"]["A"]["lifecycle"], "CLOSED")
        self.assertEqual(s["jobs"]["A/M23.01"]["resources"], ["Probe", "Probe-SPA", "Probe-CARD"])
        self.assertEqual(s["stations"]["Shelf"]["capacity"], 7)
        a.run = "FAB"
        self.assertEqual(len(a.get()["equipment"]), 42)

    def test_rail_and_guards(self):
        a = self.a
        base = a.store.master
        link = {"kind": "LINK", "id": "N1", "node": "S1", "enabled": True}
        m = extend(
            base,
            [
                link,
                {"kind": "MOVE", "id": "IN-01", "node": "N1", "y": 15},
                {"kind": "REMOVE", "id": "FW-01"},
            ],
        )
        self.assertEqual(route(m, "IN-01", "S1", None), ["IN-01", "N1", "S1"])
        self.assertNotIn("FW-01", m.coordinates)
        self.assertIn("FW-01", base.coordinates)
        for i, (bad, code) in enumerate(
            [
                (dict(link, id="S3", node="S4", enabled=False), "INVALID_LINK"),
                (dict(link, id="S4", node="S5", enabled=False), "DISCONNECTED"),
                (install("P", "PVD-01", "S20", 12), "INVALID_PORT"),
                (install("P", "PVD-01", "S20", 39), "ZONE"),
                (install("P", "PVD-01", "S4"), "PORT_CONFLICT"),
                (flow("Bad", "M20.01", "M20.02"), "INVALID_FLOW"),
                (flow("Bad", "M22.02", "M23.01"), "INVALID_FLOW"),
                (
                    {
                        "kind": "RECIPE",
                        "id": "X@1",
                        "template": "GOX84@1",
                        "unit": "nm",
                        "value": "NaN",
                    },
                    "BAD_VALUE",
                ),
                (
                    {
                        "kind": "RECIPE",
                        "id": "X@1",
                        "template": "RTA45@1",
                        "unit": "s",
                        "value": "33.5",
                    },
                    "BAD_VALUE",
                ),
            ]
        ):
            with self.subTest(bad=bad):
                a.send(
                    "EDIT_MASTER",
                    "bad" + str(i),
                    {"base_rev": base.version, "change_set": [link, bad]},
                    rev=0,
                    expect=code,
                )
        self.assertFalse(a.get("masters")["versions"])

    def test_mid_module_and_compound_split(self):
        a = self.a
        self.publish(
            [
                flow("Read", "M05.03", "M05.03"),
                flow("Pair", "M05.02", "M10.02"),
                {
                    "kind": "RECIPE",
                    "id": "Ox82@1",
                    "template": "GOX84@1",
                    "unit": "nm",
                    "value": "82",
                },
            ]
        )
        a.lot("ReadBack", 1, "Read")
        a.release("ReadBack")
        for name in ("A", "B"):
            a.lot(name, 1, "Pair")
        a.send("CREATE_EXP", "E", {"title": "E", "objective": "Compare", "scope": "Pair"})
        a.send("EDIT_PLAN", "E", {"base_rev": 1, "scope": "Pair", "patch": {}})
        rows = [
            {
                "lot": n,
                "group_id": n,
                "target": [n + "-W01"],
                "step": "M10.02",
                "tools": a.store.master.steps["M10.02"]["choices"].split("|"),
            }
            for n in ("A", "B")
        ]
        rows[1]["conditions"] = {"M05.02": "Ox82@1", "M10.01": "RTA45@1"}
        a.send("EDIT_SPLIT", "E", {"rows": rows, "criteria": "All"})
        a.send("SUBMIT", "E", {"plan_rev": 2, "split_rev": 1})
        a.reserve("E", ["A", "B"])
        a.send("ALLOCATE", "E", {"reservation_rev": 5, "assignments": rows})
        e = a.get()["experiments"]["E"]
        a.send("APPROVE", "E", {"content_hash": e["hash"], "decision": "APPROVE"})
        a.send("ISSUE", "E", {"approval_ids": [e["hash"]], "expected_revs": e["lot_revs"]})
        for name in ("A", "B"):
            a.release(name)
        s = a.finish()
        self.assertTrue(all(l["lifecycle"] == "MODULE_DONE" for l in s["lots"].values()))
        self.assertEqual(s["jobs"]["B/M05.02"]["params"]["tox_nm"], "82")
        self.assertEqual(s["jobs"]["B/M10.01"]["params"]["soak_s"], "45")
        self.assertEqual(s["jobs"]["A/M05.02"]["params"]["tox_nm"], "80")
        self.assertEqual(len(a.get("results", lot="ReadBack")["items"]), 1)

    def test_robot_interruption(self):
        a = self.a
        self.publish(
            [
                {"kind": "REMOVE", "id": "PVD-01"},
                install("NewPVD", "PVD-01", "S4"),
                flow("Deposit", "M14.01", "M14.02"),
            ]
        )
        a.lot("A", 2, "Deposit")
        a.release("A")
        a.send("ADVANCE", args={"until": 151000})
        job = "A/M14.01"
        a.send("FAIL", "NewPVD", {"scope": "ATM", "cause": "jam", "affected": [job]})
        a.send("ADVANCE", args={"until": 501000})
        self.assertEqual(a.get()["jobs"][job]["cluster"]["positions"]["A-W01"], "ATM")
        a.send("REPAIR", "NewPVD", {"repair_record": "Cleared"})
        a.send("QUALIFY", "NewPVD", {"scope": "TOOL", "test_result": "PASS"})
        a.send("RELEASE", "H1", {"hold_id": "H1", "evidence": "checked"})
        s = a.finish()
        self.assertEqual(s["jobs"][job]["completed"], {"A-W01": 1060001, "A-W02": 1316001})
        self.assertEqual(s["jobs"][job]["interruptions"][0]["unit"], "ATM")
        self.assertEqual(s["lots"]["A"]["lifecycle"], "MODULE_DONE")

    def test_analysis_published_only(self):
        from virfab.analysis import die_statistics

        a = self.a
        a.lot("Gas", 1, "M20")
        a.experiment("FGA", ["Gas"], {"M21.01": "M21.FGA@1"})
        a.release("Gas")
        s = a.finish()
        pub = next(p for p in s["publications"] if p["step"] == "M23.01")
        filters = {"group_by": "recipe", "source_step": "M21.01", "experiment": "FGA"}
        self.assertFalse(a.get("yield", as_of=pub["published_ms"] - 1, **filters)["items"])
        (row,) = a.get("yield", **filters)["items"]
        self.assertEqual(row["group"], "M21.FGA@1")
        self.assertEqual(row["n"] + row["missing"], 621)
        self.assertEqual(row["bins"], pub["bins"])
        from collections import Counter

        raw = a.get("observations", sample=pub["id"], limit=1000)["items"]
        self.assertEqual(
            row["reasons"], Counter(reason for die in raw for reason in die["reasons"])
        )
        self.assertLessEqual(row["p05"], row["median"])
        self.assertFalse(a.get("yield", uid="other")["items"])
        stat = die_statistics([None, 1.5, "LT_0.50"])
        self.assertIsNone(stat["sd"])
        self.assertEqual((stat["mean"], stat["below_limit"], stat["missing"]), (1.5, 1, 1))

    def test_copy_verified_module_output(self):
        from virfab.physics import MODEL

        a = self.a
        self.publish([flow("Ox", "M05.02", "M05.02"), flow("Check", "M05.03", "M05.03")])
        a.lot("Target", 1, "Check", snapshot=False)
        a.lot("Source", 1, "Ox")
        args = {
            "model_rev": MODEL,
            "units": "F08",
            "source": "LOT_OUTPUT",
            "source_lot": "Source",
            "source_rev": 1,
            "uid_map": {"Target-W01": 1},
        }
        a.send("IMPORT_STATE", "Target", args, expect="PREREQUISITE")
        a.release("Source")
        s = a.finish()
        a.send("IMPORT_STATE", "Target", args, expect="STALE")
        args["source_rev"] = s["lots"]["Source"]["rev"]
        a.send("IMPORT_STATE", "Target", args)
        a.release("Target")
        a.send("ADVANCE", args={"until": 430000000})
        from virfab.data import read_state

        with a.store.connect() as db:
            original = read_state(db, a.run, "Source-W01")
            target = read_state(db, a.run, "Target-W01")
        self.assertTrue((original["tox"] == target["tox"]).all())
        self.assertEqual(len(a.get("observations", lot="Target")["items"]), 5)

    def test_full_flow_with_replaced_equipment(self):
        a = self.a
        m = a.store.master
        changes = [{"kind": "EMPTY", "id": "Blank"}]
        for key, tool in m.tools.items():
            node = m.links[key][0][0]
            changes.append(install("Lab-" + key, key, node, int(tool["port_y"])))
        self.publish(changes)
        a.lot("Complete", 1, "FULL")
        a.release("Complete")
        s = a.finish()
        self.assertEqual(s["lots"]["Complete"]["lifecycle"], "CLOSED")
        self.assertEqual(len(s["jobs"]), 108)
        self.assertTrue(all(j["tool"].startswith("Lab-") for j in s["jobs"].values()))
        self.assertEqual(s["results"]["valid"], 621)
