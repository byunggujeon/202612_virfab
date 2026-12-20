"""Lot-driven submissions and combined execution in a single carrier."""

import unittest

from .scenario import Scenario


def request(a, exp, step, recipe, slots, create=None, **extra):
    args = {
        "lot": "L",
        "slot_rev": 0 if create else 1,
        "title": exp,
        "objective": "compare",
        "rows": [{"step": step, "recipe": recipe, "target": [f"L-W{i:02}" for i in slots]}],
    }
    if create:
        args["create"] = {"qty": 4, "carrier": "C", "plan_rev": create}
    a.send("APPLY_LOT", exp, args, **extra)


def reserve(a, name, ttl=1800000):
    s = a.get()
    e = s["experiments"][name]
    lot = s["lots"]["L"]
    positions = sorted(
        {lot.get("trial_route", lot["steps"]).index(row["step"]) for row in e["rows"]}
    )
    uids = {uid for row in e["rows"] for uid in row["target"]}
    a.send(
        "RESERVE",
        name,
        {
            "uids": [uid for uid in lot["uids"] if uid in uids],
            "windows": {"L": [[i, i + 1] for i in positions]},
            "slot_revs": {"L": 1},
            "ttl": ttl,
        },
    )


def issue(a, name):
    reserve(a, name)
    e = a.get()["experiments"][name]
    a.send("ALLOCATE", name, {"reservation_rev": e["rev"], "assignments": e["rows"]})
    e = a.get()["experiments"][name]
    a.send("APPROVE", name, {"content_hash": e["hash"], "decision": "APPROVE"})
    a.send("ISSUE", name, {"approval_ids": [e["hash"]], "expected_revs": e["lot_revs"]})


class TrialTests(unittest.TestCase):
    def setUp(self):
        self.a = Scenario()
        self.addCleanup(self.a.tmp.cleanup)

    def test_mixed_batch(self):
        a = self.a
        request(a, "Gas", "M21.01", "M21.FGA@1", [2, 4], "M20")
        issue(a, "Gas")
        self.assertEqual(a.get("coverage")["totals"]["planned"], 1272)
        a.release("L")
        s = a.finish()
        self.assertEqual(s["lots"]["L"]["lifecycle"], "CLOSED")
        self.assertEqual(s["inventory"]["total"], 4)
        self.assertEqual(s["results"]["valid"], 2484)
        self.assertEqual(len(s["lots"]), 1)
        for k, gas, slots in (("", "N2", [1, 3]), ("~g2", "FGA", [2, 4])):
            j = s["jobs"]["L/M21.01" + k]
            self.assertEqual(j["params"]["gas"], gas)
            self.assertEqual([p["home"] for p in j["boat"] if "uid" in p], slots)
            self.assertEqual(set(j["q_ms"]), set(j["completed"]))
            self.assertLessEqual(max(j["q_ms"].values()), 7200000)
        self.assertEqual(a.get("coverage", experiment="Gas")["totals"]["valid"], 1272)
        self.assertEqual(a.get("statistics", experiment="Gas")["pair_count"], 1242)
        self.assertEqual(len(a.get("yield", group_by="recipe", source_step="M21.01")["items"]), 2)

    def test_full_overlapping(self):
        a = self.a
        a.lot("L", 4, "FULL")
        request(a, "Oxide", "M05.02", "GOX84@1", [1, 2])
        request(a, "RTA", "M10.01", "RTA45@1", [2, 3])
        issue(a, "RTA")
        issue(a, "Oxide")
        a.release("L")
        a.send("STEP")
        self.assertEqual(a.get()["jobs"]["L/M01.01"]["state"], "RUNNING")
        request(a, "Late", "M15.05", "M15.SELECT@1", [2, 4])
        issue(a, "Late")
        s = a.finish()
        self.assertEqual(s["lots"]["L"]["lifecycle"], "CLOSED")
        pubs = {p["uid"]: p for p in s["publications"] if p["step"] == "M23.01"}
        self.assertEqual(pubs["L-W02"]["experiments"], ["Oxide", "RTA", "Late"])
        self.assertEqual(pubs["L-W01"]["experiments"], ["Oxide"])
        self.assertEqual(pubs["L-W04"]["experiments"], ["Late"])
        self.assertFalse(a.get("results", experiment="Late", step="M05.03")["items"])
        self.assertEqual(a.get("coverage", experiment="Late")["totals"]["missing"], 0)
        self.assertEqual(
            s["jobs"]["L/M10.01~g2"]["end_ms"] - s["jobs"]["L/M10.01~g2"]["start_ms"], 230000
        )
        self.assertEqual(len(s["jobs"]["L/M05.02"]["boat"]), 25)

    def test_conflict_and_shared_execution(self):
        a = self.a
        request(a, "One", "M21.01", "M21.FGA@1", [2], "M20")
        request(a, "Conflict", "M21.01", "R-M21.01@1", [2], expect="CONDITION_CONFLICT")
        request(a, "Other", "M21.01", "R-M21.01@1", [1, 3])
        issue(a, "One")
        issue(a, "Other")
        request(a, "Both", "M21.01", "M21.FGA@1", [2, 4])
        issue(a, "Both")
        a.release("L")
        s = a.finish()
        self.assertEqual(len([j for j in s["jobs"].values() if j["step"] == "M21.01"]), 2)
        self.assertEqual(s["results"]["valid"], 2484)
        self.assertEqual(a.get("coverage")["totals"]["valid"], 2544)
        self.assertEqual(a.get("coverage", experiment="One")["totals"]["valid"], 636)
        self.assertEqual(a.get("coverage", experiment="Both")["totals"]["valid"], 1272)
        self.assertEqual(
            a.get("results", uid="L-W02", step="M23.01")["items"][0]["experiments"], ["One", "Both"]
        )

    def test_midrun_gate_and_resume(self):
        a = self.a
        a.lot("L", 2, "FULL")
        a.release("L")
        a.send("STEP")
        request(a, "Late", "M01.01", "R-M01.01@1", [1], expect="STARTED")
        request(a, "During", "M05.02", "GOX84@1", [1])
        blocked = a.get()
        a.send("ADVANCE", args={"until": 100000000})
        s = a.get()
        self.assertEqual(s["lots"]["L"]["wait"], "TRIAL_APPROVAL")
        self.assertIsNone(s["jobs"]["L/M05.02"]["start_ms"])
        self.assertEqual(s["jobs"]["L/M01.01"]["start_ms"], blocked["jobs"]["L/M01.01"]["start_ms"])
        issue(a, "During")
        final = a.finish()
        self.assertEqual(final["lots"]["L"]["lifecycle"], "CLOSED")
        self.assertEqual(final["jobs"]["L/M05.02"]["recipe"], "GOX84@1")
        self.assertFalse(a.get("coverage", experiment="During", as_of=99999999)["items"])

    def test_new_lot_atomic_and_roles(self):
        a = self.a
        request(a, "Bad", "M21.01", "M21.FGA@1", [5], "M20", expect="INVALID_TARGET")
        self.assertFalse(a.get()["lots"])
        with a.store.connect() as db:
            self.assertFalse(db.execute("SELECT * FROM physical").fetchone())
        op = a.store.account("operator", ["OP"])
        request(a, "Bad", "M21.01", "M21.FGA@1", [1], "M20", expect="FORBIDDEN", token=op)
        request(a, "Good", "M21.01", "M21.FGA@1", [1], "M20")
        a.release("L", expect="EPS_REQUIRED")
        a.send("CANCEL", "Good", {"scope": "ALL"})
        a.release("L")
        a.send("STEP")
        request(a, "Q", "M21.01", "M21.FGA@1", [1], expect="STARTED")
        self.assertEqual(a.finish()["lots"]["L"]["lifecycle"], "CLOSED")

    def test_lot_p2(self):
        a = self.a
        a.send(
            "APPLY_LOT",
            "Metal",
            {
                "lot": "L",
                "slot_rev": 0,
                "title": "Metal",
                "objective": "split",
                "create": {"qty": 4, "carrier": "F", "plan_rev": "M15", "prior": "FW-01"},
                "rows": [
                    {"step": "M15.05", "recipe": "R-M15.05@1", "target": ["L-W01", "L-W03"]},
                    {"step": "M15.05", "recipe": "M15.SELECT@1", "target": ["L-W02", "L-W04"]},
                ],
            },
        )
        issue(a, "Metal")
        a.release("L")
        a.finish()
        r = a.get("p2", experiment="Metal")
        self.assertEqual((r["expected"], r["valid"]), (104, 104))
        self.assertIsNotNone(r["groups"][0]["delta_nm"])
        self.assertEqual([v["arm"] for v in r["lots"]], ["REF", "EXP"])
        self.assertEqual(a.get("results", uid="L-W02")["items"][0]["etch_recipe"], "M15.SELECT@1")
        self.assertEqual(a.get("coverage")["totals"]["valid"], 104)

    def test_expiry_and_cancel_during_wait(self):
        a = self.a
        a.lot("L", 2, "M20")
        a.release("L")
        request(a, "Waiting", "M21.01", "M21.FGA@1", [1])
        reserve(a, "Waiting", 1000)
        a.send("ADVANCE", args={"until": 500})
        self.assertEqual(a.get()["lots"]["L"]["wait"], "TRIAL_APPROVAL")
        a.send("ADVANCE", args={"until": 2000})
        self.assertEqual(a.get()["experiments"]["Waiting"]["status"], "EXPIRED")
        self.assertEqual(a.get()["jobs"]["L/M20.01"]["start_ms"], 1000)
        a.send("CANCEL", "Waiting", {"scope": "ALL"})
        self.assertEqual(a.finish()["jobs"]["L/M21.01"]["params"]["gas"], "N2")

    def test_history_and_fork_keep_issued_conditions_separate(self):
        a = self.a
        request(a, "Gas", "M21.01", "M21.FGA@1", [2, 3], "M20")
        issue(a, "Gas")
        a.send("CHECKPOINT", args={"checkpoint_id": "Issued"}, rev=a.get()["rev"])
        a.release("L")
        a.finish()
        p = a.get("results", step="M23.01", uid="L-W02")["items"][0]
        self.assertEqual(p["trial_jobs"], ["L/M21.01~g2"])
        self.assertEqual(a.get("statistics", eps=p["trial_eps"][0])["pair_count"], 1242)
        a.send("FORK", args={"checkpoint_id": "Issued", "new_id": "Copy"}, rev=a.get()["rev"])
        history = a.store.query(a.token, ["history"], {})["items"]
        version = next(r["version"] for r in history if r["id"] == a.run)
        a.store.delete_history(
            a.token, {"scope": "lots", "runs": {a.run: version}, "confirm": "DELETE", "lots": ["L"]}
        )
        self.assertEqual(a.get()["eps"], {})
        self.assertFalse(a.get()["experiments"])
        a.run = "Copy"
        a.release("L")
        self.assertEqual(a.finish()["results"]["valid"], 2484)

    def test_legacy_eps_and_alternate_issuer_protected(self):
        a = self.a
        a.lot("L", 2, "M20")
        a.experiment("E", ["L"])
        request(a, "Gas", "M21.01", "M21.FGA@1", [1], expect="SHARED_RIGHT")
        self.assertEqual(a.get()["jobs"]["L/M21.01"]["recipe"], "R-M21.01@1")

    def test_newly_issued_visit_is_immutable(self):
        a = self.a
        request(a, "Gas", "M21.01", "M21.FGA@1", [2], "M20")
        reserve(a, "Gas")
        e = a.get()["experiments"]["Gas"]
        a.send("ALLOCATE", "Gas", {"reservation_rev": e["rev"], "assignments": e["rows"]})
        e = a.get()["experiments"]["Gas"]
        args = {"content_hash": e["hash"], "decision": "APPROVE"}
        a.send("APPROVE", "Gas", args, token=a.store.account("other", ["PI"]), expect="FORBIDDEN")
        a.send("APPROVE", "Gas", args)
        a.send(
            "ISSUE",
            "Gas",
            {"approval_ids": ["bad"], "expected_revs": e["lot_revs"]},
            expect="APPROVAL_MISSING",
        )
        self.assertFalse(a.get()["eps"])
        a.send("ISSUE", "Gas", {"approval_ids": [e["hash"]], "expected_revs": e["lot_revs"]})
        a.send("CANCEL", "Gas", {"scope": "ALL"}, expect="PHASE")
        a.release("L")
        a.send("STEP")
        request(a, "Override", "M21.01", "R-M21.01@1", [2], expect="STARTED")
