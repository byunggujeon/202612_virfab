import sqlite3
import unittest

from virfab.commands import Error
from virfab.store import Store, restore

from .scenario import Scenario


class HistoryTests(unittest.TestCase):
    def setUp(self):
        self.a = Scenario()
        self.addCleanup(self.a.tmp.cleanup)
        self.store = self.a.store
        self.token = self.a.token

    def request(self, scope="all", lots=None):
        rows = self.store.query(self.token, ["history"], {})["items"]
        versions = {r["id"]: r["version"] for r in rows if scope == "all" or r["id"] == self.a.run}
        request = {"scope": scope, "confirm": "DELETE", "runs": versions}
        if lots is not None:
            request["lots"] = lots
        return request

    def test_partial_cleanup_and_restart(self):
        a = self.a
        for key in ("T1", "keep"):
            a.lot(key)
            a.experiment("exp-" + key, [key])
            a.release(key)
        before = a.finish()
        keep = a.get("observations", lot="keep")["items"]
        a.store.delete_history(self.token, self.request("lots", ["T1"]))
        state = a.get()
        self.assertEqual(list(state["lots"]), ["keep"])
        self.assertEqual(list(state["experiments"]), ["exp-keep"])
        self.assertEqual(state["results"]["valid"], 621)
        self.assertEqual(keep, a.get("observations", lot="keep")["items"])
        self.assertEqual(state["equipment"], before["equipment"])
        self.assertFalse(any(r["target"].startswith("T1/") for r in a.get("events")["items"]))
        with self.store.connect() as db:
            self.assertEqual(
                db.execute("SELECT count(*) FROM physical WHERE uid='T1-W01'").fetchone()[0], 0
            )
        path = self.store.path.with_suffix(".copy")
        self.store.backup(path)
        target = path.with_suffix(".restored")
        restore(path, target)
        a.store = Store(target)
        a.lot("T1")
        a.release("T1")
        a.send("ADVANCE", args={"until": 500000000})
        after = a.get()
        self.assertEqual(after["results"]["valid"], 1242)
        for key, move in state["moves"].items():
            self.assertEqual(move, after["moves"][key])

    def test_roles_confirmation_and_conflicts(self):
        a = self.a
        a.lot("alpha")
        a.lot("beta")
        stale = self.request()
        viewer = self.store.account("observer", ["VIEW"])
        with self.assertRaisesRegex(Error, "FORBIDDEN"):
            self.store.delete_history(viewer, stale)
        with self.assertRaisesRegex(Error, "FIELD"):
            self.store.delete_history(self.token, dict(stale, confirm=False))
        a.experiment("both", ["alpha", "beta"], stop="RESERVED")
        with self.assertRaisesRegex(Error, "HISTORY_CHANGED"):
            self.store.delete_history(self.token, stale)
        with self.assertRaisesRegex(Error, "SHARED_EXPERIMENT"):
            self.store.delete_history(self.token, self.request("lots", ["alpha"]))
        self.store.delete_history(self.token, self.request("lots", ["alpha", "beta"]))
        self.assertIsNone(a.get()["next_ms"])
        a.lot("alpha")
        a.release("alpha")
        a.send("STEP")
        with self.assertRaisesRegex(Error, "LOT_BUSY"):
            self.store.delete_history(self.token, self.request("lots", ["alpha"]))
        a.send("PLAY", args={"rate": 1})
        with self.assertRaisesRegex(Error, "RUN_ACTIVE"):
            self.store.delete_history(self.token, self.request())

    def test_selected_all_and_atomic_rollback(self):
        a = self.a
        a.lot("a")
        stale = self.request()
        a.run = "other"
        a.create(101)
        with self.assertRaisesRegex(Error, "HISTORY_CHANGED"):
            self.store.delete_history(self.token, stale)
        with self.store.connect(True) as db:
            db.execute("""CREATE TRIGGER stop BEFORE DELETE ON runs WHEN OLD.id='other'
                        BEGIN SELECT RAISE(ABORT,'fault'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            self.store.delete_history(self.token, self.request())
        with self.store.connect(True) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM runs").fetchone()[0], 2)
            self.assertGreater(db.execute("SELECT count(*) FROM physical").fetchone()[0], 0)
            db.execute("DROP TRIGGER stop")
        self.store.delete_history(self.token, self.request("runs"))
        self.assertEqual(list(self.request()["runs"]), ["FAB"])
        self.store.delete_history(self.token, self.request())
        with self.store.connect() as db:
            for table in ("runs", "events", "physical", "samples", "commands"):
                self.assertEqual(db.execute(f"SELECT count(*) FROM {table}").fetchone()[0], 0)
            self.assertEqual(
                db.execute("SELECT count(*) FROM audit WHERE run IS NOT NULL").fetchone()[0], 0
            )
        a.run = "FAB"
        a.create(101)
        self.assertEqual(a.get()["ms"], 0)
        with self.assertRaisesRegex(Error, "HISTORY_CHANGED"):
            self.store.delete_history(self.token, stale)
