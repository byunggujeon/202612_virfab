"""F05 cluster timings and protection against substituting a different chamber."""

import csv
import io
import itertools
import unittest
from zipfile import ZipFile

from virfab.engine import Engine
from virfab.master import ARCHIVE

from .scenario import Scenario
from .test_sorting import release


def acceptance(check):
    a = Scenario()
    release(a, "A", 3, ["M15.09"])
    with a.store.connect(True) as db:
        state = a.store.load(db, a.run)
        engine = Engine(a.store.master, a.store.model, state, db)
        job = state["jobs"]["A/M14.01"]
        while job["state"] == "PLANNED":
            engine.step()
        engine.advance(job["start_ms"] + 350000)
        a.store.save(db, state)
    fault = {"scope": "CH4", "cause": "test", "affected": []}
    a.send("FAIL", "PVD-01", dict(fault, scope="CH3"), expect="UNIT_OCCUPIED")
    a.send("FAIL", "PVD-01", fault)
    a.send("ADVANCE", args={"until": job["start_ms"] + 2000000})
    blocked = a.get()
    old = blocked["jobs"]["A/M14.01"]["cluster"]["history"]
    assert not blocked["jobs"]["A/M14.01"]["completed"]
    assert not any(t["op"] == "ALCU" for t in old)
    assert blocked["inventory"]["wafers"]["A1"]["location"] == "PVD-01.CH3"
    a.send("REPAIR", "PVD-01", {"unit": "CH4", "repair_record": "test"})
    a.send("QUALIFY", "PVD-01", {"scope": "CH4", "test_result": "FAIL"}, expect="QUAL_FAIL")
    assert a.get()["equipment"]["PVD-01"]["unavailable"] == {"CH4": "QUALIFY"}
    a.send("QUALIFY", "PVD-01", {"scope": "CH4", "test_result": "PASS"})
    s = a.finish()
    history = s["jobs"]["A/M14.01"]["cluster"]["history"]
    robots = [t for t in history if t["unit"] == "VR"]
    check(
        14,
        (
            old == history[: len(old)],
            [t["unit"] for t in history if t["op"] == "ALCU"],
            all(x["end_ms"] <= y["start_ms"] for x, y in itertools.pairwise(robots)),
            [t["op"] for t in old if t["unit"] == "CH3"],
        ),
        (True, ["CH4"] * 3, True, ["TIN"]),
    )


class PvdTests(unittest.TestCase):
    def test_cluster_matches_intervals(self):
        a = Scenario()
        self.addCleanup(a.tmp.cleanup)
        release(a, "L", 25, ["M15.09"])
        job = a.finish()["jobs"]["L/M14.01"]
        base = job["start_ms"]
        with ZipFile(ARCHIVE) as z:
            rows = csv.DictReader(io.StringIO(z.read("fixtures/intervals.csv").decode()))
            expected = sorted(
                (r["res"], r["op"], int(r["a"]), int(r["b"]), r["w"])
                for r in rows
                if r["case"] == "PVD"
            )
        actual = sorted(
            (
                t["unit"].replace("CH", "C"),
                t["op"],
                t["start_ms"] - base,
                t["end_ms"] - base,
                f"W{int(t['uid'][1:]):02}" if t["uid"] else "",
            )
            for t in job["cluster"]["history"]
        )
        self.assertEqual(len(expected), 427)
        self.assertEqual(actual, expected)
        self.assertEqual(job["end_ms"] - base, 6904000)
