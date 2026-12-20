"""Scenarios for Sorter reconciliation and UID conservation."""

import copy
import unittest

from virfab.commands import Error
from virfab.lineage import PR_ROUTE
from virfab.store import Store

from .scenario import Scenario


def release(a, key, qty, stops, grade="STANDARD"):
    a.send(
        "CREATE_LOT",
        key,
        {
            "product": "NMOS_01",
            "qty": qty,
            "plan_rev": "FULL",
            "grade": grade,
            "carrier": "F-" + key,
            "slot_map": {key + str(i): i for i in range(1, qty + 1)},
        },
    )
    a.send("RELEASE_LOT", key, {"plan_rev": "FULL", "sort_stops": stops, "ready_ms": a.get()["ms"]})


def destination(name, uids):
    return {
        "id": name,
        "carrier": "F-" + name,
        "slot_map": {uid: i + 1 for i, uid in enumerate(uids)},
    }


def split_args():
    return {
        "groups": [["A1"], ["A2"]],
        "destinations": [destination("B", ["A1"]), destination("C", ["A2"])],
        "map_rev": 1,
        "approval": "OP-1",
    }


def merge_args(a, keys):
    lots = a.get()["lots"]
    return {
        "sources": keys,
        "map_revs": {k: {"rev": lots[k]["rev"], "slot_rev": lots[k]["slot_rev"]} for k in keys},
        "destination": destination("Merged", [u for k in keys for u in lots[k]["uids"]]),
        "approval": "OP-2",
    }


def scan(a, key, moved=(), bad=False, **kwargs):
    record = a.get()["sorts"][key]
    staged = set(record["moved"]) | set(moved)
    actual = {
        src: {
            "carrier": v["carrier"],
            "slot_map": {u: i for u, i in v["slot_map"].items() if u not in staged},
        }
        for src, v in record["original"].items()
    }
    for dest in record["destinations"]:
        actual[dest["id"]] = {
            "carrier": dest["carrier"],
            "slot_map": {u: i for u, i in dest["slot_map"].items() if u in staged},
        }
    if bad:
        actual["B"]["slot_map"]["A1"] = 2
    return a.send(
        "SCAN_SORT", key, {"scan": actual, "moved": list(moved)}, rev=record["rev"], **kwargs
    )


def acceptance(check):
    a = Scenario()
    release(a, "PR", 2, ["M07.05"])
    s = a.finish()
    assert s["lots"]["PR"]["state"] == "PR_REVIEW"
    args = {"kind": "REWORK", "route": PR_ROUTE, "reason": "PR inspection"}

    def pr(op, body, expected="OK"):
        return a.send(op, "PR1", body, rev=a.get()["lots"]["PR"]["rev"], expect=expected)

    approval = pr("REQUEST_DISPOSITION", args)["record_id"]
    a.send("APPROVE_DISPOSITION", approval, {"decision": "APPROVE", "evidence": "check"}, rev=1)
    work = {"approval": approval, "new_route": PR_ROUTE}
    pr("REWORK", work)
    a.send("ADVANCE", args={"until": 500000000})
    s = a.get()
    visits = [s["jobs"][key] for key in s["lots"]["PR"]["jobs"] if s["jobs"][key].get("rework")]
    pr("REQUEST_DISPOSITION", args, "REWORK_LIMIT")
    pr("REWORK", work, "REWORK_LIMIT")
    check(
        36,
        (
            [j["step"] for j in visits],
            all(list(j["completed"]) == ["PR1"] for j in visits),
            len(s["jobs"]["PR/M07.05"]["completed"]),
            s["jobs"]["PR/M07.06"]["state"],
        ),
        (PR_ROUTE, True, 2, "PLANNED"),
    )
    a.send("RESUME_LOT", "PR")
    a.send("ADVANCE", args={"until": 900000000})
    assert a.get()["inventory"]["counts"] == {"CLOSED": 2}
    pr("REQUEST_DISPOSITION", args, "REWORK_LIMIT")
    a = Scenario()
    release(a, "A", 2, ["M01.02"])
    before = a.finish()["inventory"]
    bad = split_args()
    bad["groups"][1].append("A1")
    a.send("SPLIT", "A", bad, expect="CONSERVATION")
    check(34, (a.get()["inventory"] == before, list(a.get()["lots"])), (True, ["A"]))
    key = a.send("SPLIT", "A", split_args())["record_id"]
    scan(a, key)
    scan(a, key, ["A1"], True, expect="SCAN_MISMATCH")
    a.store = Store(a.store.path)
    a.store.restart()
    mid = a.get()["inventory"]
    scan(a, key)
    scan(a, key, ["A2"])
    after = a.get()["inventory"]
    check(
        35,
        (
            mid["wafers"]["A1"]["location"],
            mid["wafers"]["A2"]["location"],
            mid["wafers"]["A1"]["lot"],
            after["wafers"]["A1"]["lot"],
            after["balanced"],
        ),
        ("STAGED", "SRT-01", "A", "B", True),
    )
    key = a.send("MERGE", "B", merge_args(a, ["B", "C"]))["record_id"]
    scan(a, key)
    scan(a, key, ["A1", "A2"])
    s = a.get()
    check(
        87,
        (
            s["lots"]["Merged"]["qty"],
            s["lots"]["Merged"]["parents"],
            s["inventory"]["counts"],
            [w["path"] for w in s["inventory"]["wafers"].values()],
        ),
        (2, ["B", "C"], {"ACTIVE": 2}, [["A", "B", "Merged"], ["A", "C", "Merged"]]),
    )
    a = Scenario()
    for k in ("A", "B"):
        release(a, k, 1, ["M01.02"], grade=k)
    before = a.finish()["inventory"]
    a.send("MERGE", "A", merge_args(a, ["A", "B"]), expect="INCOMPATIBLE")
    check(
        39, (a.get()["inventory"] == before, a.get()["inventory"]["counts"]), (True, {"ACTIVE": 2})
    )
    a = Scenario()
    release(a, "A", 8, ["M15.09"])
    s = a.finish()
    assert s["lots"]["A"]["state"] == "AT_SORTER"
    observations = a.get("observations", uid="A1")["items"]
    ident = a.send(
        "REQUEST_DISPOSITION",
        "A1",
        {"kind": "SCRAP", "reason": "defect"},
        rev=s["lots"]["A"]["rev"],
    )["record_id"]
    args = {"approval": ident, "uid_set": ["A1"]}
    a.send("SCRAP", "A1", args, rev=a.get()["lots"]["A"]["rev"], expect="NO_APPROVAL")
    a.send("APPROVE_DISPOSITION", ident, {"decision": "APPROVE", "evidence": "inspection"}, rev=1)
    a.send("SCRAP", "A1", args, rev=a.get()["lots"]["A"]["rev"])
    s = a.get()
    check(
        38,
        (
            s["inventory"]["counts"],
            s["inventory"]["balanced"],
            s["lots"]["A"]["qty"],
            bool(observations) and observations == a.get("observations", uid="A1")["items"],
        ),
        ({"ACTIVE": 7, "SCRAPPED": 1}, True, 7, True),
    )


class SortingTests(unittest.TestCase):
    def setUp(self):
        self.a = Scenario()
        self.addCleanup(self.a.tmp.cleanup)
        release(self.a, "A", 2, ["M15.09"])
        self.a.finish()

    def test_resume_after_transfer_and_history(self):
        a = self.a
        old = a.get("observations", uid="A1")["items"]
        key = a.send("SPLIT", "A", split_args())["record_id"]
        scan(a, key)
        scan(a, key, ["A1", "A2"])
        key = a.send("MERGE", "B", merge_args(a, ["B", "C"]))["record_id"]
        scan(a, key)
        scan(a, key, ["A1", "A2"])
        a.send("RESUME_LOT", "Merged")
        a.send("ADVANCE", args={"until": 800000000})
        s = a.get()
        self.assertEqual(s["inventory"]["counts"], {"CLOSED": 2})
        self.assertEqual(s["results"]["valid"], 1242)
        self.assertEqual(a.get("observations", uid="A1")["items"][: len(old)], old)
        self.assertNotIn("Merged/M15.05", s["jobs"])
        a.lot("keep")
        version = a.store.query(a.token, ["history"], {})["items"][0]["version"]
        request = {"runs": {a.run: version}, "scope": "lots", "confirm": "DELETE", "lots": ["A"]}
        with self.assertRaisesRegex(Error, "SHARED_LINEAGE"):
            a.store.delete_history(a.token, request)
        request["lots"] = ["A", "B", "C", "Merged"]
        a.store.delete_history(a.token, request)
        self.assertEqual(a.get()["inventory"]["total"], 1)
        self.assertFalse(a.get()["sorts"])
        self.assertFalse(a.get("observations", uid="A1")["items"])

    def test_conflicts(self):
        a = self.a
        args = split_args()
        bad = copy.deepcopy(args)
        bad["destinations"][1]["carrier"] = "F-B"
        a.send("SPLIT", "A", bad, expect="SLOT")
        viewer = a.store.account("view", ["VIEW"])
        a.send("SPLIT", "A", args, expect="FORBIDDEN", token=viewer)
        key = a.send("SPLIT", "A", args)["record_id"]
        a.send("RESUME_LOT", "A", expect="LOCKED")
        scan(a, key, ["A1"], expect="INVALID_MOVE")
        scan(a, key)
        scan(a, key, ["A1"])
        a.send("CANCEL_SORT", key, rev=3, expect="STAGED")
        scan(a, key, ["A1"], expect="INVALID_MOVE")
        self.assertEqual(a.get()["inventory"]["wafers"]["A1"]["location"], "STAGED")
