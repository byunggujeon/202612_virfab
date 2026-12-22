import unittest
from statistics import fmean

from virfab import p2
from virfab.commands import Error

from .scenario import Scenario


def admit(a, name, qty, fw, fail=False):
    a.lot(name, qty, "M15", snapshot=False)
    lot = a.get()["lots"][name]
    args = {
        "model_rev": p2.MODEL,
        "uid_map": lot["slot_map"],
        "source": "SIM_INPUT",
        "units": "F07",
        "prior": fw,
    }
    if fail:
        args["fail_uid"] = lot["uids"][-1]
    a.send("IMPORT_STATE", name, args)


def issue(a, arms):
    a.experiment("Test", list(arms), {"M15.05": "M15.SELECT@1"}, arms=arms)
    for lot in arms:
        a.release(lot)


def retry(a):
    sample = a.get("p2", experiment="Test")["unresolved"][0]["sample"]
    row = next(r for r in a.get("observations", sample=sample)["items"] if r["quality"] == "FAILED")
    args = {"metric": "loss_obs", "repeat_id": 2, "reason": "recheck"}
    a.send("REQUEST_REMEASURE", row["obs_id"], args, rev=1)
    return row


def correct(a, row, value, **kwargs):
    args = {
        "supersedes": row["version"],
        "reason": "audit",
        "evidence": {"value": value, "unit": row["unit"], "source": "test log"},
    }
    return a.send("CORRECT", row["obs_id"], args, rev=row["rev"], **kwargs)


class P2Tests(unittest.TestCase):
    def test_dynamic_four_lots(self):
        a = Scenario(seed=70260)
        self.addCleanup(a.tmp.cleanup)
        arms = {"R1": "REF", "R2": "REF", "E1": "EXP", "E2": "EXP"}
        for name in arms:
            admit(a, name, 6, "FW-0" + name[1], name == "E2")
        issue(a, arms)
        a.finish()
        before = a.get("p2", experiment="Test")
        self.assertEqual((before["valid"], before["attempts"]), (623, 624))
        self.assertEqual(retry(a)["uid"], "E2-W06")
        a.send("ADVANCE", args={"until": 500000000})
        after = a.get("p2", experiment="Test")
        self.assertEqual((after["valid"], after["attempts"], after["pairs"]), (624, 625, 312))
        self.assertEqual(after["residue"], "RESIDUE_REQUIRED")
        self.assertTrue(all(g["delta_nm"] is not None for g in after["groups"]))

    def setUp(self):
        self.a = Scenario()
        self.addCleanup(self.a.tmp.cleanup)

    def test_groups_retry_and_asof(self):
        a = self.a
        admit(a, "A", 1, "FW-01")
        admit(a, "B", 2, "FW-01", True)
        admit(a, "C", 3, "FW-02")
        issue(a, {"A": "REF", "B": "EXP", "C": "REF"})
        s = a.finish()
        self.assertEqual(s["jobs"]["A/M15.05"]["params"]["select"], "1")
        self.assertEqual(s["jobs"]["B/M15.05"]["params"]["select"], "0.95")
        result = a.get("p2", experiment="Test")
        self.assertEqual((result["attempts"], result["valid"], result["pairs"]), (156, 155, 77))
        self.assertEqual(result["residue"], "RESIDUE_REQUIRED")
        self.assertAlmostEqual(
            result["groups"][0]["ref_nm"],
            fmean(r["mean_nm"] for r in result["lots"] if r["arm"] == "REF"),
        )
        self.assertIsNotNone(result["groups"][1]["delta_nm"])
        self.assertIsNone(result["groups"][2]["delta_nm"])
        hold = s["lots"]["B"]["read_hold"]
        a.send("RELEASE", hold, {"hold_id": hold, "evidence": "x"}, expect="DISPOSITION_REQUIRED")
        failed = retry(a)
        self.assertIsNone(failed["value"])
        self.assertEqual(failed["site"], "S06")
        a.send(
            "REQUEST_REMEASURE",
            failed["obs_id"],
            {"metric": "loss_obs", "repeat_id": 2, "reason": "again"},
            rev=1,
            expect="INVALID_TARGET",
        )
        end = s["ms"] + p2.RETRY_DELAY
        a.send("ADVANCE", args={"until": end + 500000})
        before = a.get("p2", experiment="Test", as_of=end - 1)
        self.assertEqual(before["valid"], 155)
        after = a.get("p2", experiment="Test", as_of=end)
        self.assertEqual((after["attempts"], after["valid"], after["pairs"]), (157, 156, 78))
        self.assertEqual(after["unresolved"], [])
        self.assertEqual(a.get()["lots"]["B"]["lifecycle"], "MODULE_DONE")
        rows = a.get("observations", uid="B-W02")["items"]
        self.assertEqual(
            [(r["attempt"], r["repeat_id"]) for r in rows if r.get("site") == "S06"],
            [(1, 1), (2, 2), (3, 2)],
        )
        self.assertEqual(len(a.get("observations", uid="B-W02", as_of=end - 1)["items"]), 27)

    def test_roles_and_residue(self):
        a = self.a
        admit(a, "A", 1, "FW-02")
        issue(a, {"A": "EXP"})
        a.finish()
        residue = a.get("observations")["items"][-1]
        token = a.store.account("user", ["ENGR"])
        correct(a, residue, "CLEAR", token=token, expect="FORBIDDEN")
        correct(a, residue, 0, expect="SOURCE_MISMATCH")
        correct(a, residue, "CLEAR")
        self.assertEqual(a.get("p2", experiment="Test")["residue"], "INSPECTED")
        self.assertEqual(
            a.get("p2", experiment="Test", as_of=399999999)["residue"], "RESIDUE_REQUIRED"
        )
        self.assertIsNone(a.get("p2", experiment="Test")["groups"][0]["delta_nm"])
        with self.assertRaisesRegex(Error, "FUTURE_DATA"):
            a.get("p2", experiment="Test", as_of=400000001)
