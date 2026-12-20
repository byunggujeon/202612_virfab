"""Exercise experiment links and post-issue changes on actual scheduled jobs."""

import unittest

from .scenario import Scenario


def submit(a, name, rows, token=None):
    a.send(
        "CREATE_EXP",
        name,
        {
            "title": name,
            "scope": a.get()["lots"][rows[0]["lot"]]["plan_rev"],
            "objective": "paired comparison",
        },
        token=token,
    )
    a.send("EDIT_SPLIT", name, {"rows": rows, "criteria": "all"}, token=token)
    a.send("SUBMIT", name, {"plan_rev": 1, "split_rev": 1}, token=token)


def review(a, name, partners=None):
    s = a.get()
    exp = s["experiments"][name]
    lots = [s["lots"][k] for k in exp["lots"]]
    a.send(
        "RESERVE",
        name,
        {
            "joint": partners or [],
            "ttl": 1800000,
            "uids": [u for l in lots for u in l["uids"]],
            "slot_revs": {l["id"]: l["slot_rev"] for l in lots},
            "windows": {l["id"]: [0, len(l["steps"])] for l in lots},
        },
    )
    e = a.get()["experiments"][name]
    a.send("ALLOCATE", name, {"reservation_rev": e["rev"], "assignments": e["rows"]})
    e = a.get()["experiments"][name]
    a.send("APPROVE", name, {"content_hash": e["hash"], "decision": "APPROVE"})
    return {"approval_ids": [e["hash"]], "expected_revs": e["lot_revs"]}


def joint(a):
    a.lot("L")
    pi = a.store.account("other", ["PI"])
    row = {
        "lot": "L",
        "group_id": "REF",
        "step": "M23.01",
        "target": ["L-W01"],
        "tools": ["ETEST-01", "ETEST-02"],
    }
    submit(a, "Lead", [row])
    submit(a, "Partner", [dict(row, tools=["ETEST-02"])], pi)
    args = review(a, "Lead", ["Partner"])
    refusal = a.send("ISSUE", "Lead", args, expect="APPROVAL_MISSING")
    before = a.get()
    consent = {"participant": "Partner", "content_hash": args["approval_ids"][0]}
    a.send("CO_APPROVE", "Lead", consent, expect="MISSING_OWNER")
    a.send("CO_APPROVE", "Lead", consent, token=pi)
    args["approval_ids"].append(a.get()["experiments"]["Lead"]["co_approvals"]["Partner"]["id"])
    a.send("ISSUE", "Lead", args)
    return pi, (refusal["missing"], len(before["eps"]), len(before["jobs"]))


def revise(a, name, patch, expiry=None):
    a.send("REVISE", name, {"affected": list(patch), "patch": patch, "reason": "new assignment"})
    e = a.get()["experiments"][name]
    a.send("SUBMIT", name, {"plan_rev": e["change"]["version"], "split_rev": e["split_rev"]})
    e = a.get()["experiments"][name]
    a.send("ALLOCATE", name, {"reservation_rev": e["rev"], "assignments": e["change"]["after"]})
    c = a.get()["experiments"][name]["change"]
    a.send(
        "APPROVE",
        name,
        {"content_hash": c["hash"], "decision": "APPROVE", "valid_until": expiry or {}},
    )
    return {"approval_ids": [c["hash"]], "expected_revs": c["job_revs"]}


def cancel(a, name, key, impact, token=None):
    a.send("REQUEST_CANCEL", name, {"jobs": [key], "impact": {key: impact}}, token=token)
    c = a.get()["experiments"][name]["change"]
    a.send("CONFIRM_CANCEL", name, {"job_revs": c["job_revs"], "approvals": [c["hash"]]})


def gas(a):
    rows = []
    for i in range(1, 7):
        key = f"R{i}"
        a.lot(key, 4, "M20")
        rows.append(
            {
                "lot": key,
                "group_id": key,
                "target": a.get()["lots"][key]["uids"],
                "step": "M21.01",
                "recipe": "M21.FGA@1" if i in (2, 3, 6) else "R-M21.01@1",
                "tools": ["FGA-01"],
            }
        )
    submit(a, "Gas", rows)
    a.send("ISSUE", "Gas", review(a, "Gas"))
    for row in rows:
        a.release(row["lot"])
    for _ in range(100):
        if a.get()["jobs"]["R2/M21.01"]["state"] == "RUNNING":
            break
        a.send("STEP")
    before = a.get()
    assert before["jobs"]["R2/M21.01"]["state"] == "RUNNING"
    patch = {"R5/M21.01": {"recipe": "M21.FGA@1"}, "R6/M21.01": {"recipe": "R-M21.01@1"}}
    a.send("ISSUE", "Gas", revise(a, "Gas", patch))
    changed = a.get()
    assert all(changed["eps"][k] == v for k, v in before["eps"].items())
    assert {
        k for k, j in changed["jobs"].items() if j["eps"] != before["jobs"][k]["eps"]
    } == patch.keys()
    new = [e for k, e in changed["eps"].items() if k not in before["eps"]]
    result = a.finish()
    assert all(l["state"] == "DONE" for l in result["lots"].values())
    jobs = [result["jobs"][r["lot"] + "/M21.01"] for r in rows]
    return (
        [j["params"]["gas"] for j in jobs],
        sum(len(e["slot_map"]) for e in new),
        all(j.get("started_eps") == j["eps"] for j in jobs),
        len(new),
    )


def acceptance(check):
    a = Scenario()
    _, missing = joint(a)
    check(45, missing, (["Partner"], 0, 0))
    a.release("L")
    s = a.finish()
    key = "L/M23.01"
    check(
        44,
        (
            sum(e["op"] == "TRACK_IN" and e["target"] == key for e in a.get("events")["items"]),
            sum(e["job"] == key for e in s["eps"].values()),
            s["jobs"][key]["tool"],
            [a.get("results", experiment=n)["valid"] for n in ("Lead", "Partner")],
        ),
        (1, 1, "ETEST-02", [621, 621]),
    )
    sample = s["publications"][0]["id"]
    a.send(
        "CREATE_EXP",
        "Reader",
        {"scope": "M23", "title": "Read", "objective": "reuse", "read_samples": [sample]},
    )
    check(
        52,
        (
            a.get("results", experiment="Reader", as_of=s["ms"] - 1)["valid"],
            a.get("results", experiment="Reader")["valid"],
            a.get("results")["valid"],
            len(a.get()["publications"]),
            a.get("observations", experiment="Reader")["items"][0]["obs_id"]
            == a.get("observations", experiment="Lead")["items"][0]["obs_id"],
        ),
        (0, 621, 621, 1, True),
    )
    a.tmp.cleanup()

    a = Scenario()
    pi, _ = joint(a)
    cancel(a, "Partner", key, "DETACH", pi)
    a.release("L")
    s = a.finish()
    check(
        51,
        (
            s["jobs"][key]["owners"],
            s["jobs"][key]["state"],
            a.get("results", experiment="Partner")["valid"],
            a.get("results", experiment="Lead")["valid"],
        ),
        (["Lead"], "DONE", 0, 621),
    )
    a.tmp.cleanup()

    a = Scenario()
    a.lot("L")
    a.experiment("X", ["L"], tools=["ETEST-01"])
    a.release("L")
    a.send("ADVANCE", args={"until": 450000})
    before = a.get()
    args = revise(a, "X", {key: {"tools": ["ETEST-02"]}})
    a.send("ISSUE", "X", args)
    changed = a.get()
    s = a.finish()
    check(
        48,
        (
            before["lots"]["L"]["location"],
            changed["lots"]["L"]["location"],
            s["moves"]["T2"]["dest"],
            s["moves"]["T3"]["source"],
            s["jobs"][key]["tool"],
            s["moves"]["T2"]["delivered_ms"] <= s["moves"]["T3"]["pickup_ms"],
        ),
        ("TS1", "TS1", "ETEST-01", "ETEST-01", "ETEST-02", True),
    )
    a.send(
        "REVISE",
        "X",
        {"affected": [key], "patch": {key: {"tools": ["ETEST-01"]}}, "reason": "late"},
        expect="STARTED",
    )
    check(
        49,
        (
            a.get("audit")["items"][-1]["code"],
            s["eps"] == a.get()["eps"],
            s["publications"] == a.get()["publications"],
        ),
        ("STARTED", True, True),
    )
    a.send("CREATE_EXP", "Flow", {"scope": "M23", "title": "Flow", "objective": "review"})
    errors = []
    for flow in (["M22.01", "M23.01"], ["M22.01", "M22.02", "M22.01"]):
        errors.append(
            a.send(
                "EDIT_PLAN",
                "Flow",
                {"scope": "M23", "base_rev": 1, "patch": {}, "flow": flow},
                expect="INVALID_FLOW",
            )["index"]
        )
    a.send("SUBMIT", "Flow", {"plan_rev": 1, "split_rev": 0}, expect="MISSING_INPUT")
    check(50, (errors, a.get()["experiments"]["Flow"]["status"]), ([1, 2], "DRAFT"))
    a.tmp.cleanup()

    a = Scenario()
    for k in "ABC":
        a.lot(k)
    a.experiment("All", list("ABC"), tools=["ETEST-01"], arms={k: k for k in "ABC"})
    old = a.get()
    args = revise(
        a, "All", {k + "/M23.01": {"tools": ["ETEST-02"]} for k in "ABC"}, {"B/M23.01": 100}
    )
    a.send("ADVANCE", args={"until": 100})
    refusal = a.send("ISSUE", "All", args, expect="EXPIRED")
    check(
        88,
        (
            refusal["jobs"],
            a.get()["eps"] == old["eps"],
            all(j["eps"] == old["jobs"][k]["eps"] for k, j in a.get()["jobs"].items()),
        ),
        (["B/M23.01"], True, True),
    )
    a.tmp.cleanup()

    a = Scenario(seed=81220)
    check(47, gas(a), (["N2", "FGA", "FGA", "N2", "FGA", "N2"], 8, True, 2))
    a.tmp.cleanup()


class IssueTests(unittest.TestCase):
    def test_joint_expiry_and_conflict(self):
        a = Scenario()
        self.addCleanup(a.tmp.cleanup)
        a.lot("L")
        row = {
            "lot": "L",
            "group_id": "REF",
            "step": "M23.01",
            "target": ["L-W01"],
            "tools": ["ETEST-01"],
        }
        for name in ("A", "B"):
            submit(a, name, [row])
        submit(a, "C", [dict(row, tools=["ETEST-02"])])
        request = {
            "joint": ["B", "C"],
            "ttl": 10,
            "uids": ["L-W01"],
            "slot_revs": {"L": 1},
            "windows": {"L": [0, 3]},
        }
        a.send("RESERVE", "A", request, expect="WIP_CONFLICT")
        self.assertEqual(a.get()["experiments"]["B"]["status"], "SUBMITTED")
        a.send("RESERVE", "A", dict(request, joint=["B"]))
        a.send("CANCEL", "B", {"scope": "ALL"}, expect="LOCKED")
        a.send("ADVANCE", args={"until": 10})
        s = a.get()["experiments"]
        self.assertEqual(s["A"]["status"], "EXPIRED")
        self.assertEqual(s["B"]["status"], "SUBMITTED")
        self.assertNotIn("lead", s["B"])

    def test_shared_rights_and_qualification(self):
        a = Scenario()
        self.addCleanup(a.tmp.cleanup)
        joint(a)
        key = "L/M23.01"
        a.send(
            "REVISE",
            "Lead",
            {"affected": [key], "patch": {key: {"tools": ["ETEST-01"]}}, "reason": "change"},
            expect="SHARED_RIGHT",
        )
        cancel(a, "Lead", key, "DETACH")
        a.send(
            "CREATE_EXP",
            "R",
            {
                "title": "R",
                "objective": "reuse",
                "scope": "M23",
                "read_samples": ["L/M23.01/L-W01"],
            },
            expect="INVALID_TARGET",
        )
        a.release("L")
        s = a.finish()
        self.assertEqual(s["jobs"][key]["owners"], ["Partner"])
        self.assertEqual(a.get("results", experiment="Partner")["valid"], 621)
        self.assertEqual(a.get("results", experiment="Lead")["valid"], 0)

    def test_reissue_rechecks_equipment(self):
        a = Scenario()
        self.addCleanup(a.tmp.cleanup)
        a.lot("L")
        a.experiment("E", ["L"], tools=["ETEST-01"])
        args = revise(a, "E", {"L/M23.01": {"tools": ["ETEST-02"]}})
        a.send("FAIL", "ETEST-02", {"scope": "TOOL", "cause": "check", "affected": []})
        a.send("ISSUE", "E", args, expect="QUAL_FAIL")
        self.assertEqual(a.get()["jobs"]["L/M23.01"]["tools"], ["ETEST-01"])
        a.send("CANCEL", "E", {"scope": "ALL"})
        self.assertNotIn("lock", a.get()["jobs"]["L/M23.01"])
        self.assertEqual(a.get()["experiments"]["E"]["status"], "ISSUED")

    def test_acceptance(self):
        acceptance(lambda n, v, w: self.assertEqual(v, w, n))

    def test_return_unlocks(self):
        a = Scenario()
        self.addCleanup(a.tmp.cleanup)
        a.lot("L")
        a.experiment("E", ["L"], tools=["ETEST-01"])
        revise(a, "E", {"L/M23.01": {"tools": ["ETEST-02"]}})
        a.release("L")
        a.send("ADVANCE", args={"until": 2000000})
        self.assertEqual(a.get()["lots"]["L"]["wait"], "EPS_REVIEW")
        a.send("RETURN", "E", {"feedback": "use original"})
        self.assertEqual(a.finish()["jobs"]["L/M23.01"]["tool"], "ETEST-01")

    def test_exclusive_cancel(self):
        a = Scenario()
        self.addCleanup(a.tmp.cleanup)
        a.lot("L")
        a.experiment("E", ["L"])
        a.release("L")
        a.send("STEP")
        cancel(a, "E", "L/M23.01", "CANCEL")
        s = a.finish()
        self.assertEqual(s["lots"]["L"]["state"], "PARTIAL_END")
        self.assertFalse(s["publications"])
