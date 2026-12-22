"""Regression coverage for the engineer desk and Lot/Wafer records."""

import unittest

from virfab.commands import Error

from .scenario import Scenario
from .test_lot_trials import issue, request
from .test_research import change, publish
from .test_sorting import merge_args, release, scan, split_args


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        a = self.a = Scenario()
        self.addCleanup(a.tmp.cleanup)
        a.lot("L", 4, "M20")
        self.body = {
            "name": "E",
            "title": "Gas",
            "objective": "compare",
            "profile": "M20",
            "prior": "",
            "lot": "L",
            "newId": "",
            "carrier": "",
            "qty": 4,
            "slotRev": 1,
            "label": "",
            "slots": a.get()["lots"]["L"]["slot_map"],
            "rows": [{"step": "M21.01", "recipe": "M21.FGA@1", "slots": [2]}],
        }
        self.args = {
            "lot": "L",
            "slot_rev": 1,
            "title": "Gas",
            "objective": "compare",
            "rows": [{"step": "M21.01", "recipe": "M21.FGA@1", "target": ["L-W02"]}],
            "copies": [{"id": "E-B", "lot": "B", "slot_rev": 1}],
        }

    def save(self, rev="", token=None):
        a = self.a
        return a.store.save_note(
            token or a.token, a.run, {"id": "lot/L", "rev": rev, "body": self.body}
        )

    def test_private_and_versioned(self):
        a = self.a
        first = self.save()
        other = a.store.account("other", ["ENGR"])
        self.assertFalse(a.store.query(other, ["runs", a.run, "notebook"], {})["items"])
        theirs = self.save(token=other)
        second = self.save(first["rev"])
        with self.assertRaisesRegex(Error, "DRAFT_CHANGED"):
            self.save(theirs["rev"])
        with self.assertRaisesRegex(Error, "FORBIDDEN"):
            self.save(token=a.store.account("viewer", ["VIEW"]))
        self.assertEqual(a.get("notebook")["items"], [second])
        versions = {r["id"]: r["version"] for r in a.store.query(a.token, ["history"], {})["items"]}
        a.store.delete_history(
            a.token, {"scope": "lots", "lots": ["L"], "runs": versions, "confirm": "DELETE"}
        )
        self.assertEqual(a.get("notebook")["items"], [])

    def test_batch_stale_draft_rolls_back_then_consumes(self):
        a = self.a
        a.lot("B", 3, "M20")
        old = self.save()
        latest = self.save(old["rev"])
        draft = {"id": old["id"], "rev": old["rev"]}
        args = {**self.args, "draft": draft}
        a.send("APPLY_LOT", "E", args, expect="DRAFT_CHANGED")
        self.assertEqual(a.get()["experiments"], {})
        self.assertEqual(a.get("notebook")["items"], [latest])
        draft["rev"] = latest["rev"]
        reply = a.send("APPLY_LOT", "E", args)
        self.assertIn("E-B", reply["affected_ids"])
        self.assertFalse(a.get("notebook")["items"])
        exp = a.get()["experiments"]
        self.assertEqual(exp["E-B"]["rows"][0]["target"], ["B-W02"])
        issue(a, "E")
        self.assertEqual(a.get()["experiments"]["E-B"]["status"], "ALLOCATED")

    def test_batch_missing_slot_rolls_back(self):
        a = self.a
        a.lot("B", 1, "M20")
        a.send("APPLY_LOT", "E", self.args, expect="INVALID_TARGET")
        self.assertFalse(a.get()["experiments"])
        self.assertFalse(a.get()["lots"]["L"].get("trial_ids"))

    def test_route_and_published_events(self):
        a = self.a
        key = "L-W02"
        self.assertGreater(a.get("journey", lot="L")["eta"], 0)
        request(a, "E", "M21.01", "M21.FGA@1", [2])
        pending = a.get("journey", lot="L")
        self.assertIsNone(pending["eta"])
        self.assertEqual([r["step"] for r in pending["steps"] if r["pending"]], ["M21.01"])
        issue(a, "E")
        self.assertEqual(
            [r["kind"] for r in a.get("wafer", uid=key)["events"]], ["신청", "승인", "발행"]
        )
        a.release("L")
        final = a.finish()
        route = a.get("journey", lot="L")
        self.assertTrue(route["done"])
        self.assertEqual(route["remaining"], 0)
        self.assertLessEqual(route["eta"], final["ms"])
        for number, gas in ((1, "N2"), (2, "FGA")):
            events = a.get("wafer", uid=f"L-W{number:02}")["events"]
            batch = [e for e in events if e.get("step") == "M21.01" and e.get("job")]
            self.assertEqual([r["params"]["gas"] for r in batch], [gas])
            self.assertTrue(batch[0]["end"])
            self.assertEqual(batch[0]["experiment"], ["E"] if number == 2 else [])
            test = next(r for r in events if r["kind"] == "전기검사")
            self.assertAlmostEqual(test["ratio"], test["bins"].get("PASS", 0) / 621)
            self.assertFalse(any(e["ms"] > final["ms"] for e in events))

    def test_change_events_are_uid_specific(self):
        a = self.a
        request(a, "E", "M21.01", "M21.FGA@1", [1, 2])
        issue(a, "E")
        change(a, "M21.01", {2: "M21.01.temp_C.390@1", 3: "M21.FGA@1"})
        publish(a)

        def changes(n):
            return [
                r
                for r in a.get("wafer", uid=f"L-W{n:02}")["events"]
                if r["kind"].startswith("변경")
            ]

        self.assertFalse(changes(1))
        self.assertIn("390", changes(2)[-1]["detail"])
        self.assertNotIn("390", changes(3)[-1]["detail"])
        self.assertFalse(changes(4))

    def test_common_plan_and_missing_snapshot(self):
        a = self.a
        a.lot("C", 1, "M23", snapshot=False)
        self.assertIsNone(a.get("journey", lot="C")["eta"])
        a.lot("D")
        a.experiment("Plan", ["D"])
        events = a.get("wafer", uid="D-W01")["events"]
        self.assertEqual([e["kind"] for e in events], ["신청", "승인", "발행"])

    def test_hold_and_release(self):
        a = self.a
        a.send("HOLD", "L", {"scope": "LOT", "reason_code": "STOP"})
        self.assertIsNone(a.get("journey", lot="L")["eta"])
        a.send("ADVANCE", args={"until": 500000})
        a.send("RELEASE", "H1", {"hold_id": "H1", "evidence": "reviewed"})
        event = a.get("wafer", uid="L-W01")["events"][0]
        self.assertEqual((event["kind"], event["detail"], event["end"]), ("보류", "STOP", 500000))
        self.assertIsNotNone(a.get("journey", lot="L")["eta"])

    def test_uid_through_split_and_merge(self):
        a = self.a
        release(a, "A", 2, ["M15.09"])
        a.finish()
        for op, source, args in (
            ("SPLIT", "A", split_args),
            ("MERGE", "B", lambda: merge_args(a, ["B", "C"])),
        ):
            key = a.send(op, source, args())["record_id"]
            scan(a, key)
            scan(a, key, ["A1", "A2"])
        a.send("RESUME_LOT", "Merged")
        a.send("ADVANCE", args={"until": 800000000})
        self.assertGreater(a.get("journey", lot="B")["eta"], 0)
        report = a.get("wafer", uid="A1")
        self.assertEqual(report["wafer"]["path"], ["A", "B", "Merged"])
        self.assertEqual(
            [r["lot"] for r in report["events"] if r["kind"] == "재편"], ["B", "Merged"]
        )
        self.assertEqual(sum("job" in r for r in report["events"]), 108)
        self.assertTrue(
            any(r.get("source") == "PVD 이력" and r["chambers"] for r in report["events"])
        )
