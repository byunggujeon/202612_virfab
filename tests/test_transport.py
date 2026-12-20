"""Port occupancy, stocker pressure and interrupted OHT moves on temporary runs."""

import unittest

from virfab.store import Store

from .scenario import Scenario


def released(a, key):
    a.lot(key, 1, "FULL")
    a.release(key)


def park(a, key, dest="STK-02", **kwargs):
    lot = a.get()["lots"][key]
    return a.send(
        "MOVE",
        lot["carrier"],
        {"from": lot["location"], "to": dest, "slot_rev": lot["slot_rev"]},
        rev=lot["rev"],
        **kwargs,
    )


def fail(a, car="FE1"):
    v = a.get()["vehicles"][car]
    a.send(
        "FAIL",
        car,
        {"scope": "OHT", "cause": "drive fault", "affected": [v["active"]] if v["active"] else []},
        rev=v["rev"],
    )


def repair(a, car="FE1"):
    a.send("REPAIR", car, {"repair_record": "motor replaced"}, rev=a.get()["vehicles"][car]["rev"])
    rev = a.get()["vehicles"][car]["rev"]
    a.send("QUALIFY", car, {"scope": "OHT", "test_result": "FAIL"}, rev=rev, expect="QUAL_FAIL")
    a.send("QUALIFY", car, {"scope": "OHT", "test_result": "PASS"}, rev=rev)


def events(a, move):
    return [e["op"] for e in a.get("events")["items"] if e["target"] == move]


def acceptance(check):
    a = Scenario()
    for key in ("A", "B", "C"):
        released(a, key)
    a.send("STEP")
    s = a.get()
    slots = s["stations"]["IN-01"]["slots"]
    a.send("STEP")
    jobs = a.get()["jobs"]
    check(
        13,
        (
            sorted((i, d["lot"]) for i, d in slots.items()),
            s["lots"]["C"]["wait"],
            sum(j["state"] == "RUNNING" for j in s["jobs"].values()),
            jobs["A/M01.01"]["end_ms"],
            jobs["B/M01.01"]["start_ms"],
        ),
        ([(1, "A"), (2, "B")], "SOURCE_PORT", 1, 37501, 37501),
    )

    a.tmp.cleanup()
    a = Scenario()
    for n in range(9):
        key = f"L{n}"
        released(a, key)
        last = park(a, key)["move_id"]
    a.send("ADVANCE", args={"until": 3000000})
    before = a.get()
    assert before["next_ms"] is None and "PICKUP" not in events(a, last)
    outbound = park(a, "L0", "STK-01")["move_id"]
    a.send("ADVANCE", args={"until": 5000000})
    after = a.get()
    check(
        17,
        (
            before["stations"]["STK-02"]["free"],
            before["lots"]["L8"]["location"],
            before["lots"]["L8"]["wait"],
            before["moves"][last]["state"],
            after["moves"][last]["pickup_ms"] > after["moves"][outbound]["pickup_ms"],
            events(a, last).count("PICKUP"),
            len(after["stations"]["STK-02"]["slots"]),
            after["lots"]["L8"]["state"],
        ),
        (0, "IN-01", "DEST_FULL", "WAITING", True, 1, 8, "STORED"),
    )

    a.tmp.cleanup()
    a = Scenario()
    released(a, "A")
    a.send("STEP")
    a.send("STEP")
    original = a.get()["moves"]["T1"]
    entry = next(start for nodes, start, _ in original["guards"] if nodes == ["SRT-01"])
    a.send("ADVANCE", args={"until": entry - 1})
    fail(a)
    a.send("ADVANCE", args={"until": original["return_ms"] + 100})
    a.store = Store(a.store.path)
    stopped = a.get()
    m = stopped["moves"]["T1"]
    a.send("CANCEL_MOVE", "T1", {"move_id": "T1"}, rev=m["rev"], expect="IN_TRANSIT")
    park(a, "A", expect="LOCKED")
    assert stopped["blocked_nodes"] and m["section"]
    assert stopped["stations"]["IN-01"]["free"] == 2 and stopped["inventory"]["balanced"]
    repair(a)
    new = a.get()["moves"]["T1"]
    a.send("ADVANCE", args={"until": new["drop_ms"]})
    result = a.get()
    check(
        19,
        (
            stopped["inventory"]["wafers"]["A-W01"]["location"],
            [v["state"] for v in stopped["stations"]["SRT-01"]["slots"].values()],
            len(result["moves"]),
            result["lots"]["A"]["location"],
            result["blocked_nodes"],
            events(a, "T1").count("PICKUP"),
            events(a, "T1").count("DROP"),
        ),
        ("FE1", ["RESERVED"], 1, "SRT-01", [], 1, 1),
    )
    check(
        29,
        (
            events(a, "T1").count("STALE_MOVE"),
            m["interruptions"][0]["cause"],
            m["interruptions"][0]["generation"],
            new["generation"],
            new["drop_ms"] > original["return_ms"],
            result["moves"]["T1"]["delivered_ms"] == new["drop_ms"],
        ),
        (2, "drive fault", 1, 2, True, True),
    )
    a.tmp.cleanup()


class TransportTests(unittest.TestCase):
    def setUp(self):
        self.a = Scenario()
        self.addCleanup(self.a.tmp.cleanup)
        released(self.a, "A")

    def test_acceptance(self):
        acceptance(lambda number, actual, expected: self.assertEqual(actual, expected, number))

    def test_cancel_before_pickup(self):
        a = self.a
        park(a, "A", "STK-04", expect="ACCESS")
        park(a, "A", token=a.store.account("reader", ["VIEW"]), expect="FORBIDDEN")
        a.send(
            "MOVE",
            "F-A",
            {"from": "IN-01", "to": "STK-01", "slot_rev": 2},
            rev=a.get()["lots"]["A"]["rev"],
            expect="STALE",
        )
        park(a, "A")
        m = a.get()["moves"]["T1"]
        a.send("CANCEL_MOVE", "T1", {"move_id": "T1"}, rev=m["rev"])
        self.assertEqual(a.get()["stations"]["STK-02"]["free"], 8)
        self.assertIsNone(a.get()["vehicles"]["FE1"]["active"])
        a.send("ADVANCE", args={"until": m["return_ms"]})
        self.assertNotIn("PICKUP", events(a, "T1"))
        self.assertNotIn("DROP", events(a, "T1"))
        self.assertEqual(a.get()["moves"]["T1"]["state"], "CANCELLED")

    def test_fail_before_pickup_and_resume_from_storage(self):
        a = self.a
        park(a, "A")
        fail(a)
        a.send("ADVANCE", args={"until": 300000})
        self.assertEqual(a.get()["lots"]["A"]["location"], "IN-01")
        repair(a)
        a.send("ADVANCE", args={"until": 600000})
        self.assertEqual(a.get()["lots"]["A"]["state"], "STORED")
        a.send("RESUME_LOT", "A")
        a.send("ADVANCE", args={"until": 900000})
        self.assertEqual(a.get()["stations"]["STK-02"]["free"], 8)
        self.assertEqual(a.get()["jobs"]["A/M01.01"]["state"], "DONE")

    def test_separate_rail_interruptions(self):
        a = self.a
        park(a, "A")
        for key in ("C", "D"):
            a.lot(key)
            a.release(key)
            park(a, key, "STK-04")
        fail(a)
        fail(a, "BE1")
        repair(a)
        a.send("ADVANCE", args={"until": 200000})
        state = a.get()
        self.assertEqual(state["lots"]["A"]["state"], "STORED")
        self.assertEqual(state["lots"]["C"]["wait"], "OHT_DOWN")
        self.assertEqual(state["lots"]["D"]["wait"], "OHT_DOWN")
        self.assertNotIn("STK-02", state["blocked_nodes"])
        self.assertIn("STK-04", state["blocked_nodes"])
        repair(a, "BE1")
        a.send("ADVANCE", args={"until": 500000})
        state = a.get()
        self.assertEqual(state["stations"]["STK-04"]["free"], 6)
        self.assertFalse(state["blocked_nodes"])
        for m in state["moves"]:
            self.assertEqual(events(a, m).count("DROP"), 1)

    def test_legacy_loaded_run(self):
        a = self.a
        for _ in range(3):
            a.send("STEP")
        with a.store.connect(True) as db:
            s = a.store.load(db, a.run)
            del s["stations"], s["vehicles"], s["blocked_nodes"]
            lot = s["lots"]["A"]
            del lot["port"], lot["move"]
            m = s["moves"]["T1"]
            self.assertEqual(m["state"], "MOVING")
            s["equipment"][m["dest"]].update(job=m["job"], status="RESERVED")
            for field in (
                "carrier",
                "generation",
                "manual",
                "port",
                "source_port",
                "prior_state",
                "requested_ms",
                "rev",
                "slot_rev",
            ):
                del m[field]
            s["queue"] = [event for event in s["queue"] if event[3] != "RETURN_HOME"]
            s["queue"][0][-1] = None
            a.store.save(db, s)
        self.assertEqual(a.get()["vehicles"]["FE1"]["active"], "T1")
        self.assertEqual(a.get()["stations"]["SRT-01"]["free"], 3)
        a.send("STEP")
        self.assertEqual(a.get()["lots"]["A"]["location"], "SRT-01")
        self.assertEqual(events(a, "T1").count("DROP"), 1)

    def test_cleanup(self):
        a = self.a
        park(a, "A")
        a.send("ADVANCE", args={"until": 300000})
        version = a.store.query(a.token, ["history"], {})["items"][0]["version"]
        a.store.delete_history(
            a.token, {"scope": "lots", "lots": ["A"], "runs": {a.run: version}, "confirm": "DELETE"}
        )
        self.assertEqual(a.get()["stations"]["STK-02"]["free"], 8)
        self.assertFalse(a.get()["moves"])
        self.assertFalse(events(a, "T1"))
        self.assertNotIn("MOVE", [e["op"] for e in a.get("audit")["items"]])
