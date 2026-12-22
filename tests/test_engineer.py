"""Engineer roles and the transaction boundary between submission and approval."""

import unittest

from virfab.store import ROLES

from .scenario import Scenario
from .test_lot_trials import request, reserve


class EngineerTests(unittest.TestCase):
    def setUp(self):
        self.a = Scenario()
        self.addCleanup(self.a.tmp.cleanup)

    def test_legacy_tokens_keep_identity_and_other_roles(self):
        a = self.a
        self.assertEqual(ROLES, {"ENGR", "ECO", "OP", "EQ", "ADMIN", "QA", "VIEW"})
        for old in ("PI", "PNA", "PI,PNA"):
            with self.subTest(old=old):
                token = a.store.account("old", ["VIEW"])
                with a.store.connect(True) as db:
                    db.execute(
                        "UPDATE accounts SET roles=? WHERE actor='old'", (old + ",EQ",)
                    )
                me = a.store.query(token, ["me"], {})
                self.assertEqual(me["actor"], "old")
                self.assertEqual(me["roles"], ["ENGR", "EQ", "VIEW"])
                self.assertTrue(
                    {
                        "CREATE_LOT",
                        "APPLY_LOT",
                        "RESERVE",
                        "ALLOCATE",
                        "AUTO_ALLOCATE",
                        "APPROVE",
                        "CO_APPROVE",
                        "RETURN",
                        "SET_PM",
                    }
                    <= set(me["ops"])
                )
                self.assertFalse(
                    {"ISSUE", "CONFIRM_CANCEL", "RELEASE_LOT"} & set(me["ops"])
                )
                with a.store.connect() as db:
                    self.assertEqual(
                        db.execute(
                            "SELECT roles FROM accounts WHERE actor='old'"
                        ).fetchone()[0],
                        old + ",EQ",
                    )

    def test_lot_auto_allocation_requires_owner_then_eco(self):
        a = self.a
        owner = a.store.account("owner", ["ENGR"])
        other = a.store.account("other", ["ENGR"])
        eco = a.store.account("issuer", ["ECO"])
        request(a, "Trial", "M21.01", "M21.FGA@1", [2, 4], "M20", token=owner)
        s = a.get()
        e = s["experiments"]["Trial"]
        self.assertEqual((e["status"], e["pi"]), ("ALLOCATED", "owner"))
        self.assertEqual(e["allocator"], "SYSTEM")
        self.assertEqual(e["reservation"]["uids"], ["L-W02", "L-W04"])
        self.assertFalse(s["eps"])
        self.assertNotIn("approval", e)
        a.send("ADVANCE", args={"until": 1800001})
        self.assertEqual(a.get()["experiments"]["Trial"]["status"], "ALLOCATED")
        issue = {"approval_ids": [e["hash"]], "expected_revs": e["lot_revs"]}
        approve = {"decision": "APPROVE", "content_hash": e["hash"]}
        a.send("ISSUE", "Trial", issue, token=eco, expect="APPROVAL_MISSING")
        for token in (other, eco):
            a.send("APPROVE", "Trial", approve, token=token, expect="FORBIDDEN")
        a.send("APPROVE", "Trial", approve, token=owner)
        a.send("ISSUE", "Trial", issue, token=owner, expect="FORBIDDEN")
        a.send("ISSUE", "Trial", issue, token=eco)
        self.assertEqual(a.get()["experiments"]["Trial"]["issuer"], "issuer")

    def test_existing_incomplete_requests_resume_without_resubmission(self):
        a = self.a
        token = a.store.account("old", ["ENGR"])
        request(
            a,
            "Gas",
            "M21.01",
            "M21.FGA@1",
            [1],
            "M20",
            token=token,
            allocation="manual",
        )
        request(
            a, "Other", "M21.01", "R-M21.01@1", [2], token=token, allocation="manual"
        )
        reserve(a, "Gas")
        with a.store.connect(True) as db:
            db.execute("UPDATE accounts SET roles='PI' WHERE actor='old'")
        before = a.get()["experiments"]
        for key in before:
            a.send("AUTO_ALLOCATE", key, token=token)
            e = a.get()["experiments"][key]
            self.assertEqual((e["status"], e["pi"]), ("ALLOCATED", "old"))
            self.assertEqual(e["rows"], before[key]["rows"])
            a.send("AUTO_ALLOCATE", key, token=token, expect="PHASE")
            a.send(
                "APPROVE",
                key,
                {"decision": "APPROVE", "content_hash": e["hash"]},
                token=token,
            )

    def test_conflict_rolls_back_submission_and_joint_binding(self):
        a = self.a
        a.lot("L")
        rows = [
            {
                "lot": "L",
                "target": ["L-W01"],
                "group_id": "REF",
                "step": "M23.01",
                "tools": ["ETEST-01"],
            }
        ]
        submit = {"plan_rev": 1, "split_rev": 1}
        for name in ("Partner", "Lead", "Conflict"):
            a.send(
                "CREATE_EXP",
                name,
                {"title": name, "scope": "M23", "objective": "check"},
            )
            a.send("EDIT_SPLIT", name, {"rows": rows, "criteria": "all"})
        a.send("SUBMIT", "Partner", dict(submit, allocation="manual"))
        before = a.get()
        a.send(
            "SUBMIT",
            "Lead",
            dict(submit, joint=["Partner", "Missing"]),
            expect="WIP_CONFLICT",
        )
        self.assertEqual(a.get(), before)
        a.send("SUBMIT", "Lead", dict(submit, joint=["Partner"]))
        s = a.get()
        self.assertEqual(s["experiments"]["Lead"]["status"], "ALLOCATED")
        self.assertEqual(s["experiments"]["Partner"]["status"], "JOINED")
        a.send("SUBMIT", "Conflict", submit, expect="WIP_CONFLICT")
        self.assertEqual(a.get(), s)
