"""Exercise query cutoffs, immutable reports, and paused branch isolation."""

import unittest

from virfab.commands import Error
from virfab.store import Store, restore
from virfab.utilization import union

from .scenario import Scenario
from .test_issuance import cancel
from .test_p2 import admit, issue, retry


class MonitoringTests(unittest.TestCase):
    def setUp(self):
        self.a = Scenario()
        self.addCleanup(self.a.tmp.cleanup)

    def checkpoint(self, key="Before", **kw):
        return self.a.send("CHECKPOINT", args={"checkpoint_id": key}, rev=self.a.get()["rev"], **kw)

    def fork(self, key="Before", new="Other", **kw):
        return self.a.send(
            "FORK", args={"checkpoint_id": key, "new_id": new}, rev=self.a.get()["rev"], **kw
        )

    def setup_test(self, qty=1):
        a = self.a
        a.lot("L", qty)
        a.experiment("E", ["L"])
        a.release("L")
        return a.finish()

    def test_usage_and_interruptions(self):
        a = self.a
        self.assertEqual(union([(1, 5), (5, 6), (2, 4), (9, 12)]), 8)
        a.lot("L", 3, "FULL")
        a.release("L")
        a.send("ADVANCE", args={"until": 40000})
        a.send("FAIL", "IN-01", {"scope": "TOOL", "cause": "stop", "affected": ["L/M01.01"]})
        a.send("ADVANCE", args={"until": 80000})
        win = a.get("utilization", tool="IN-01", from_ms=30000)
        row = win["items"][0]["units"][0]
        self.assertEqual((row["run_ms"], row["busy_ms"]), (10000, 50000))
        self.assertEqual(win["intervals"][0]["op"], "BLOCKED")
        with self.assertRaisesRegex(Error, "INVALID_WINDOW"):
            a.get("utilization", to_ms=80001)
        a.send("REPAIR", "IN-01", {"repair_record": "done"})
        a.send("QUALIFY", "IN-01", {"scope": "TOOL", "test_result": "PASS"})
        a.send("RELEASE", "H1", {"hold_id": "H1", "evidence": "ok"})
        a.send("ADVANCE", args={"until": 152501})
        row = a.get("utilization", tool="IN-01")["items"][0]["units"][0]
        self.assertEqual((row["run_ms"], row["busy_ms"]), (112500, 152500))

    def test_full_utilization(self):
        a = self.a
        a.lot("L", 3, "FULL")
        a.release("L")
        s = a.finish()
        for item in a.get("utilization")["items"]:
            self.assertTrue(0 <= item["utilization"] <= item["occupancy"] <= 1)
        for tool, active in (
            ("FGA-01", [4200000]),
            ("PVD-01", [165000, 195000, 300000, 720000]),
            ("MET-01", [726000]),
        ):
            detail = a.get("utilization", tool=tool)
            self.assertEqual([v["run_ms"] for v in detail["items"][0]["units"]], active)
        ops = {r["op"] for r in a.get("utilization", tool="PSV-01")["intervals"]}
        self.assertEqual(ops, {"OXIDE", "NITRIDE"})
        job = s["jobs"]["L/M21.01"]
        check = a.get(
            "utilization", tool=job["tool"], from_ms=job["end_ms"] - 900000, to_ms=job["end_ms"]
        )
        self.assertEqual(check["items"][0]["occupancy"], 1)
        self.assertEqual(check["items"][0]["utilization"], 0)
        self.assertEqual(len(check["intervals"]), 1)

    def test_remeasure_in_coverage(self):
        a = self.a
        admit(a, "A", 1, "FW-01")
        admit(a, "B", 1, "FW-02", True)
        issue(a, {"A": "REF", "B": "EXP"})
        self.assertEqual(a.get("coverage")["totals"]["missing"], 52)
        before = a.finish()["ms"]
        retry(a)
        a.send("ADVANCE", args={"until": before + 20000000})
        past = a.get("coverage", as_of=before, experiment="Test")["totals"]
        self.assertEqual((past["attempts"], past["valid"], past["retry"]), (52, 51, 1))
        now = a.get("coverage", lot="B")["totals"]
        self.assertEqual(
            (now["attempts"], now["received"], now["valid"], now["retry"]), (27, 26, 26, 0)
        )

    def test_exclusion_preserves_plan(self):
        a = self.a
        a.lot("L")
        a.experiment("E", ["L"])
        a.release("L")
        a.send("STEP")
        cancel(a, "E", "L/M23.01", "CANCEL")
        past = a.get("coverage", as_of=0)["totals"]
        self.assertEqual(past["missing"], 621)
        result = a.get("coverage", experiment="E")["items"][0]
        self.assertEqual((result["planned"], result["missing"], result["excluded"]), (621, 0, 621))
        self.assertTrue(result["reason"])

    def test_statistics_and_versions(self):
        a = self.a
        s = self.setup_test(4)
        ms = s["publications"][0]["published_ms"]
        self.assertIsNone(a.get("statistics", as_of=ms - 1)["correlation"])
        first = a.get("statistics", as_of=ms, experiment="E")
        self.assertEqual(first["pair_count"], 621)
        r = a.get("statistics")
        self.assertEqual(len(r["points"]), 2000)
        self.assertEqual(sum(v["count"] for v in r["histogram"]), 2484)
        self.assertTrue(-1 <= r["correlation"] <= 1)
        args = {"metric_rev": r["metric_rev"], "as_of": ms, "filters": {"experiment": "E"}}
        view = a.store.account("viewer", ["VIEW"])
        a.send("SAVE_ANALYSIS", "T", args, token=view, expect="FORBIDDEN")
        a.send("SAVE_ANALYSIS", "T", dict(args, as_of=s["ms"] + 1), expect="FUTURE_DATA")
        a.send("SAVE_ANALYSIS", "T", args)
        a.send("SAVE_ANALYSIS", "T", args, expect="STALE")
        a.send("SAVE_ANALYSIS", "T", dict(args, as_of=s["ms"]), rev=1)
        self.assertEqual(a.get("analyses", id="T", rev=1), first)
        self.assertEqual(a.get("analyses", id="T", rev=2)["pair_count"], 2484)
        self.assertEqual(len(a.get("analyses")["items"]), 2)

    def test_fork_active_job_and_restore(self):
        a = self.a
        a.lot("L", 2, "M20")
        a.experiment("E", ["L"])
        a.release("L")
        while not a.get()["publications"]:
            a.send("STEP")
        before = a.get()
        self.checkpoint()
        final = a.finish()
        a.lot("extra")
        backup = a.store.path.with_name("source.db")
        a.store.backup(backup)
        target = backup.with_name("new.db")
        restore(backup, target)
        a.store = Store(target)
        self.assertEqual(a.get("checkpoints", id="Before"), before)
        self.fork()
        self.fork(expect="EXISTS")
        a.run = "Other"
        s = a.get()
        self.assertEqual(s["parent_run"], "FAB")
        self.assertEqual(s["parent_ms"], before["ms"])
        self.assertEqual(s["publications"], before["publications"])
        self.assertNotIn("extra", s["lots"])
        self.assertEqual(a.get("statistics")["pair_count"], 0)
        self.assertEqual(a.finish()["publications"], final["publications"])
        a.lot("child")
        a.run = "FAB"
        self.assertNotIn("child", a.get()["lots"])

    def test_checkpoint_rejections(self):
        a = self.a
        viewer = a.store.account("viewer", ["VIEW"])
        self.checkpoint(token=viewer, expect="FORBIDDEN")
        self.checkpoint()
        self.checkpoint(expect="EXISTS")
        self.fork(token=viewer, expect="FORBIDDEN")
        self.fork("other", expect="BAD_CHECKPOINT")
        a.send("PLAY", args={"rate": 1})
        self.fork(expect="MODE")
        a.store.tick()
        self.assertEqual(a.get()["status"], "PAUSED")
        with a.store.connect(True) as db:
            db.execute("UPDATE checkpoints SET digest='invalid'")
        self.fork(expect="BAD_CHECKPOINT")
        self.assertEqual(len(a.store.query(a.token, ["runs"], {})["items"]), 1)

    def test_cleanup_is_local(self):
        a = self.a
        self.checkpoint("Empty")
        s = self.setup_test()
        self.checkpoint()
        self.fork()
        a.send("SAVE_ANALYSIS", "T", {"as_of": s["ms"], "filters": {}, "metric_rev": "M23-DIE@1"})
        history = a.store.query(a.token, ["history"], {})["items"]
        version = next(r["version"] for r in history if r["id"] == a.run)
        a.store.delete_history(
            a.token, {"scope": "lots", "lots": ["L"], "runs": {a.run: version}, "confirm": "DELETE"}
        )
        self.assertFalse(a.get("analyses")["items"])
        self.assertEqual([r["id"] for r in a.get("checkpoints")["items"]], ["Empty"])
        self.assertFalse(a.get("results")["items"])
        a.run = "Other"
        self.assertEqual(a.get("statistics")["pair_count"], 621)

    def test_unmatched_eps_is_quarantined(self):
        a = self.a
        self.setup_test()
        with a.store.connect(True) as db:
            s = a.store.load(db, a.run)
            s["publications"][0]["eps"] = "wrong"
            a.store.save(db, s)
        self.assertEqual(a.get("coverage")["totals"]["quarantine"], 621)
        self.assertEqual(a.get("statistics")["pair_count"], 0)

    def test_censored_summary_and_backup_integrity(self):
        from virfab.monitoring import metric_summary

        self.assertEqual(metric_summary(["LT_0.50", 1.5])["mean_bounds"], [0.75, 1.0])
        a = self.a
        self.setup_test()
        self.checkpoint()
        with a.store.connect(True) as db:
            db.execute("UPDATE samples SET data='[]'")
        self.fork(expect="BAD_CHECKPOINT")
        path = a.store.path.with_name("copy.db")
        dest = path.with_name("restored.db")
        a.store.backup(path)
        with self.assertRaisesRegex(Error, "BAD_CHECKPOINT"):
            restore(path, dest)
        self.assertFalse(dest.exists())
