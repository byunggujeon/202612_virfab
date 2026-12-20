"""Failure boundaries on a partially completed lot and its restored checkpoint."""

import unittest

from virfab.data import save_state
from virfab.store import Store, restore

from .scenario import Scenario


class RecoveryTests(unittest.TestCase):
    def test_reproducible_physical_bytes(self):
        a = Scenario()
        self.addCleanup(a.tmp.cleanup)
        with a.store.connect(True) as db:
            save_state(db, a.run, "A", "M01.01", {"dust": [1.2], "Na15": [4.1]})
            save_state(db, a.run, "B", "M01.01", {"Na15": [4.1], "dust": [1.2]})
            rows = db.execute("SELECT fields FROM physical ORDER BY uid").fetchall()
            self.assertEqual(rows[0][0], rows[1][0])

    def test_progress_and_disposition(self):
        a = Scenario()
        self.addCleanup(a.tmp.cleanup)
        a.lot("A", 3, "FULL")
        a.release("A")
        a.send("ADVANCE", args={"until": 40000})
        key = "A/M01.01"
        fault = {"scope": "TOOL", "cause": "test", "affected": [key]}
        a.send("FAIL", "IN-01", dict(fault, affected=[]), expect="LOCKED")
        a.send("FAIL", "IN-01", fault)
        a.send("ADVANCE", args={"until": 200000})
        snap = a.get()
        self.assertNotIn("suspended", snap)
        self.assertEqual(snap["jobs"][key]["completed"], {"A-W01": 37501})
        self.assertEqual(snap["lots"]["A"]["state"], "INTERRUPTED")
        self.assertEqual(snap["stations"]["IN-01"]["free"], 1)
        path = a.store.path.with_name("backup.db")
        a.store.backup(path)
        target = path.with_name("copy.db")
        restore(path, target)
        a.store = Store(target)
        approval = {"hold_id": "H1", "evidence": "confirmed remaining steps"}
        a.send("RELEASE", "H1", approval, expect="QUAL_REQUIRED")
        a.send("REPAIR", "IN-01", {"repair_record": "motor"})
        a.send("QUALIFY", "IN-01", {"scope": "TOOL", "test_result": "FAIL"}, expect="QUAL_FAIL")
        a.send("QUALIFY", "IN-01", {"scope": "TOOL", "test_result": "PASS"})
        op = a.store.account("operator", ["OP"])
        a.send("RELEASE", "H1", approval, token=op, expect="FORBIDDEN")
        a.send("ADVANCE", args={"until": 240000})
        self.assertEqual(a.get()["equipment"]["IN-01"]["status"], "REVIEW")
        a.send("RELEASE", "H1", approval)
        a.send("RELEASE", "H1", approval, expect="NOT_HELD")
        a.send("ADVANCE", args={"until": 312501})
        job = a.get()["jobs"][key]
        self.assertEqual(job["completed"], {"A-W01": 37501, "A-W02": 275001, "A-W03": 312501})
        self.assertEqual(job["state"], "DONE")
        self.assertEqual(sum(e["op"] == "WAFER_END" for e in a.get("events")["items"]), 3)

    def test_expired_q_during_qa_review(self):
        a = Scenario()
        self.addCleanup(a.tmp.cleanup)
        a.lot("Q", 2, "M20")
        a.release("Q")
        a.send("ADVANCE", args={"until": 170000})
        a.send("FAIL", "CLN-01", {"scope": "TOOL", "cause": "fault", "affected": ["Q/M20.01"]})
        a.send("REPAIR", "CLN-01", {"repair_record": "checked"})
        a.send("QUALIFY", "CLN-01", {"scope": "TOOL", "test_result": "PASS"})
        a.send("ADVANCE", args={"until": 7400000})
        lot = a.get()["lots"]["Q"]
        self.assertEqual(lot["wait"], "QA_REVIEW")
        self.assertEqual(lot["holds"], ["H1", "H2"])
        self.assertEqual(lot["overdue"]["Q-W01"]["expired_ms"], 7365002)
        a.send("RELEASE", "H1", {"hold_id": "H1", "evidence": "finish operation"})
        a.send("ADVANCE", args={"until": 8000000})
        lot = a.get()["lots"]["Q"]
        self.assertEqual(lot["wait"], "Q_REVIEW")
        self.assertEqual(lot["holds"], ["H2"])
        self.assertEqual(lot["cursor"], 1)
        self.assertNotIn("loaded_ms", lot)
        a.send(
            "RELEASE", "H2", {"hold_id": "H2", "evidence": "test"}, expect="DISPOSITION_REQUIRED"
        )

    def test_q_lower_bound(self):
        a = Scenario()
        self.addCleanup(a.tmp.cleanup)
        a.lot("Q", 25, "M20")
        a.release("Q")
        a.send("STEP")
        q = a.get()["lots"]["Q"]
        self.assertEqual(q["wait"], "Q_SPLIT_REQUIRED")
        self.assertEqual(q["q_lower_ms"], 8085000)
        self.assertFalse(q["dry"])
