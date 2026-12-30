"""Run with python -m tests.acceptance. All dynamic cases use temporary DBs."""

import argparse
import csv
import hashlib
import itertools
import json
import math
import sqlite3
import sys
import traceback
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from virfab.commands import Error
from virfab.data import summary
from virfab.master import Master, layout_report
from virfab.physics import MODEL, Model, bin_device, etch, leakage, particle_scan
from virfab.scheduling import plan_move, route
from virfab.store import Store, restore

from .reference import reference_tests
from .scenario import Scenario


def rejects(fn):
    try:
        fn()
    except Error as exc:
        return exc.body["code"]
    return "ALLOWED"


def master_tests(check):
    m = Master()
    check(
        1,
        [len(m.tables[k]) for k in ("modules", "visits", "equipment", "stockers", "die_grid")],
        [23, 108, 42, 6, 621],
    )
    check(
        6,
        (m.layout["contacts"], m.layout["channel_um2"], m.layout["opens"], m.layout["short"]),
        ({"S": 2, "D": 2, "G": 1, "B": 1}, 150, [], False),
    )
    layout = m.tables["layout"]
    cut = [r for r in layout if (r["layer"], r["net"]) != ("M1_LINE", "S")]
    lost = layout.copy()
    lost.remove(next(r for r in layout if r["layer"] == "CONTACT" and r["net"] == "S"))
    bridge = {
        "layer": "M1_LINE",
        "net": "S",
        "xmin_um": -10,
        "xmax_um": 10,
        "ymin_um": -1,
        "ymax_um": 1,
    }
    check(
        7,
        (
            layout_report(cut)["opens"],
            layout_report(lost)["contacts"]["S"],
            layout_report(layout + [bridge])["short"],
        ),
        (["S"], 1, True),
    )
    check(
        8,
        (
            len(set(m.grid)),
            all(
                math.hypot(10 * x + a, 10 * y + b) <= 147
                for x, y in m.grid
                for a in (-5, 5)
                for b in (-5, 5)
            ),
        ),
        (621, True),
    )
    try:
        route(m, "S3", "S4", None)
    except ValueError as exc:
        check(18, str(exc), "ACCESS")
    else:
        check(18, "ALLOWED", "ACCESS")
    calendar = {"ms": 0, "free": {}}
    first = plan_move(m, calendar, "BIM-01", "BS-01", None)
    second = plan_move(m, calendar, "BIM-01", "BS-01", None)
    overlap = sum(
        bool(set(nodes) & set(others)) and start < b and a < end
        for nodes, start, end in first["guards"]
        for others, a, b in second["guards"]
    )
    check(16, (first["vehicle"] != second["vehicle"], overlap), (True, 0))
    a, b = etch(1000, 80, 25, 1, 1)
    c, d = etch(1000, 80, 25, 1, 0.95)
    check(56, (a == c, b > 0, d == b * 0.95), (True, True, True))
    import numpy as np

    from virfab.data import measure

    clear, loss = etch(1240, 80, 25, 1, 1)
    measured, _ = measure(
        Model(m.grid),
        "M15.08",
        {"clear": np.array([clear]), "margin": np.array([350]), "loss_obs": np.zeros(len(m.grid))},
    )
    check(57, (clear > 122, loss, measured[-1]["value"]), (True, 0, "REVIEW"))
    counts = []
    for kind in ("UNIFORM", "EDGE", "PATCH", "LINE"):
        causes, obs = particle_scan(101, kind)
        assert all(math.hypot(r["x_mm"], r["y_mm"]) <= 147 for r in causes)
        assert sum(c["detected"] for c in causes) == sum(r["source"] is not None for r in obs)
        counts.append(len(causes))
    check(58, counts, [140] * 4)
    check(68, leakage([1.0, "LT_0.50"]), [0.5, 0.75])
    check(
        69, summary([{"bins": {"HOLD": 3}}]), {"bins": {"HOLD": 3}, "valid": 0, "yield_ratio": None}
    )
    check(
        70,
        [bin_device(2.1, ss, 90, 100, 10, die_spec=1) for ss in (130, 130.00001)],
        [("PASS", []), ("FAIL", ["SS"])],
    )


def catalog_tests(check):
    a = Scenario()
    cells = [
        {
            "kind": "CELL",
            "id": f"Lab-{i}",
            "template": "ETEST-01",
            "analyzer": f"Analyzer-{i}",
            "card": f"Card-{i}",
            "qualified": i == 1,
        }
        for i in (1, 2)
    ]
    recipe = {"kind": "RECIPE", "id": "FGA-Lab@1", "template": "M21.FGA@1", "unit": "enum"}
    base = a.get()["master_rev"]
    a.send(
        "EDIT_MASTER",
        "invalid",
        {"base_rev": base, "change_set": [dict(recipe, unit="")]},
        expect="BAD_UNIT",
    )
    assert not a.get("masters")["versions"]
    rev = a.send("EDIT_MASTER", "lab", {"base_rev": base, "change_set": cells + [recipe]}, rev=0)[
        "master_rev"
    ]
    a.send("PUBLISH_MASTER", "lab", {"review_ids": [rev], "effective_ms": 0}, rev=1)
    original = len(a.get()["equipment"])
    a.run = "new"
    a.send("CREATE_RUN", a.run, {"master_rev": rev, "mode": "DYNAMIC", "seed": 101}, rev=0)
    a.lot("Pilot", 7, "M20")
    a.experiment("Thermal", ["Pilot"], {"M21.01": "FGA-Lab@1"}, tools=["Lab-1"])
    a.release("Pilot")
    s = a.finish()
    check(
        2,
        (original, len(s["equipment"]), s["jobs"]["Pilot/M23.01"]["resources"]),
        (42, 44, ["Lab-1", "Analyzer-1", "Card-1"]),
    )
    check(
        3,
        (
            s["equipment"]["Lab-2"]["reason"],
            "Lab-2" in a.get("masters")["steps"]["M23.01"]["choices"],
        ),
        ("UNQUALIFIED", False),
    )
    check(
        5,
        (
            s["jobs"]["Pilot/M21.01"]["recipe"],
            len(s["jobs"]["Pilot/M21.01"]["completed"]),
            s["results"]["valid"],
        ),
        ("FGA-Lab@1", 7, 4347),
    )


def clock_tests(check):
    a = Scenario()

    def play(n):
        cmd = {
            "id": f"play{n}",
            "op": "PLAY",
            "target": a.run,
            "expected_rev": 1,
            "epoch": 0,
            "reason": "race",
            "args": {"rate": 1},
        }
        return a.store.command(a.token, a.run, cmd)[1]["code"]

    with ThreadPoolExecutor(2) as workers:
        check(28, sorted(workers.map(play, [1, 2])), ["OK", "STALE_CLOCK"])
    a.store.restart()
    viewer = a.store.account("observer", ["VIEW"])
    original = a.get()
    status, res = a.store.command(
        viewer,
        a.run,
        {
            "id": "forbid",
            "op": "ISSUE",
            "target": "E",
            "expected_rev": 0,
            "reason": "x",
            "args": {},
        },
    )
    check(
        76,
        (status, res["code"], a.get() == original, a.get("audit")["items"][-1]["code"]),
        (403, "FORBIDDEN", True, "FORBIDDEN"),
    )
    cmd = {
        "id": "once",
        "op": "RATE",
        "target": a.run,
        "expected_rev": original["rev"],
        "epoch": original["epoch"],
        "reason": "test",
        "args": {"rate": 10},
    }
    first = a.store.command(a.token, a.run, cmd)
    again = a.store.command(a.token, a.run, cmd)
    conflict = a.store.command(a.token, a.run, dict(cmd, args={"rate": 60}))
    check(
        77,
        (first[0], first == again, conflict[1]["code"], a.get()["epoch"] - original["epoch"]),
        (200, True, "KEY_CONFLICT", 1),
    )
    a.lot("L")
    a.release("L")
    a.send("STEP")
    a.send("PLAY", args={"rate": 0})
    path = a.store.path.with_suffix(".bak")
    a.store.backup(path)
    target = path.with_suffix(".recovered")
    restore(path, target)
    a.store = Store(target)
    restored = a.get()
    after = a.finish()
    check(
        31,
        (restored["status"], restored["ms"], len(after["publications"]), after["results"]["valid"]),
        ("PAUSED", 1, 1, 621),
    )
    with path.open("ab") as file:
        file.write(b"corrupted")
    check(78, rejects(lambda: restore(path, path.with_suffix(".bad"))), "BAD_CHECKPOINT")
    a = Scenario()
    a.lot("L")
    a.release("L")
    a.send("STEP")
    with a.store.connect(True) as db:
        db.execute(
            "CREATE TRIGGER fault BEFORE INSERT ON events WHEN NEW.op='LOT_END' BEGIN SELECT RAISE(ABORT,'fault'); END"
        )
    before = a.get()
    try:
        a.send("STEP")
    except sqlite3.IntegrityError:
        pass
    rolled_back = before == a.get()
    with a.store.connect(True) as db:
        db.execute("DROP TRIGGER fault")
    a.send("STEP")
    last = [r["op"] for r in a.get("events")["items"] if r["ms"] == a.get()["ms"]]
    check(30, (rolled_back, last), (True, ["WAFER_END", "LOT_END"]))


def operation_tests(check):
    a = Scenario()
    for name in ("L", "B", "C"):
        a.lot(name)
    a.experiment("A", ["L"], tools=["ETEST-01"])
    a.experiment("B1", ["B"], tools=["ETEST-01"])
    for name in ("L", "B", "C"):
        a.release(name)
    for reason in ("PENDING", "CHECK"):
        a.send("HOLD", "L", {"scope": "LOT", "reason_code": reason})
    a.send("RELEASE", "H1", {"hold_id": "H1", "evidence": "review"})
    a.send("STEP")
    snap = a.get()
    check(37, (snap["lots"]["L"]["holds"], snap["lots"]["L"]["state"]), (["H2"], "READY"))
    check(32, (snap["lots"]["B"]["state"], snap["status"]), ("RUNNING", "PAUSED"))
    a.send("RELEASE", "H2", {"hold_id": "H2", "evidence": "review"})
    a.send("ADVANCE", args={"until": 300001})
    mid = a.get()
    check(
        40, (mid["lots"]["B"]["lifecycle"], mid["jobs"]["B/M23.01"]["start_ms"]), ("FAB_OUT", None)
    )
    a.send("ADVANCE", args={"until": 1500000})
    check(
        67,
        (
            a.get("observations")["items"],
            rejects(lambda: a.get("curves", sample="B/M23.01/B-W01", index=0)),
            rejects(lambda: a.get("observations", as_of=1500001)),
            rejects(lambda: a.get("physical")),
        ),
        ([], "NOT_FOUND", "FUTURE_DATA", "NOT_FOUND"),
    )
    result = a.finish()
    spans = {}
    for job in result["jobs"].values():
        assert job["state"] == "DONE"
        for resource in job["resources"]:
            spans.setdefault(resource, []).append((job["start_ms"], job["end_ms"]))
    for bookings in spans.values():
        bookings.sort()
        assert all(end <= start for (_, end), (start, _) in itertools.pairwise(bookings))
    a.run = "OTHER"
    a.create(101)
    a.lot("L")
    a.release("L")
    a.send("STEP")
    check(
        4,
        (len(spans["OUT-01"]), len(spans["ETEST-01"]), a.get()["jobs"]["L/M22.01"]["start_ms"]),
        (3, 2, 1),
    )
    a = Scenario()
    a.lot("L", 1, "M15", snapshot=False)
    a.release("L", expect="PREREQUISITE")
    check(11, (a.get()["lots"]["L"]["state"], len(a.get()["jobs"])), ("CREATED", 0))
    slots = {
        "product": "NMOS_01",
        "qty": 1,
        "slot_map": {"Z": 1},
        "carrier": "F-L",
        "plan_rev": "FULL",
    }
    a.send("CREATE_LOT", "Z", slots, expect="SLOT")
    check(33, list(a.get()["lots"]), ["L"])
    a.send("FAIL", "ETEST-01", {"scope": "TOOL", "cause": "fault", "affected": []})
    a.send("HOLD", "L", {"scope": "LOT", "reason_code": "REVIEW"})
    a.send("REPAIR", "ETEST-01", {"repair_record": "fixed"})
    a.send("QUALIFY", "ETEST-01", {"test_result": "FAIL", "scope": "TOOL"}, expect="QUAL_FAIL")
    a.lot("test")
    a.release("test")
    s = a.finish()
    check(
        23,
        (
            s["equipment"]["ETEST-01"]["status"],
            s["jobs"]["test/M23.01"]["tool"],
            s["lots"]["L"]["holds"],
        ),
        ("QUALIFY", "ETEST-02", ["H1"]),
    )
    a = Scenario()
    for name in ("Cold", "Hot", "Held"):
        a.lot(name)
        a.release(name)
    for name in ("Hot", "Held"):
        a.send("PRIORITY", name, {"priority": "HOT"})
    a.send("HOLD", "Held", {"scope": "LOT", "reason_code": "TEST"})
    a.send("STEP")
    check(
        24,
        [a.get()["lots"][k]["state"] for k in ("Cold", "Hot", "Held")],
        ["READY", "RUNNING", "READY"],
    )


def batch_tests(check):
    a = Scenario()
    a.lot("G", 4, "M20")
    a.send("SET_PM", "FGA-01", {"start_ms": 2000000, "end_ms": 3000000, "scope": "TOOL"})
    a.release("G")
    a.send("STEP")
    assert a.get()["lots"]["G"]["wait"] == "Q_PM"
    a.send("ADVANCE", args={"until": 3000000})
    assert a.get()["jobs"]["G/M20.01"]["start_ms"] == 3000000
    a.send("SET_DUMMY", "FGA-01", {"slot": 1, "status": "REVOKED", "limit": 1})
    a.lot("other")
    a.release("other")
    a.send("ADVANCE", args={"until": 7000000})
    s = a.get()
    check(
        15,
        (
            s["lots"]["G"]["wait"],
            s["jobs"]["G/M21.01"]["start_ms"],
            s["jobs"]["other/M23.01"]["state"],
        ),
        ("DUMMY_REQUIRED", None, "DONE"),
    )
    a.send("SET_DUMMY", "FGA-01", {"slot": 1, "status": "APPROVED", "limit": 1})
    a.send("STEP")
    a.send("ADVANCE", args={"until": 7400000})
    job = a.get()["jobs"]["G/M21.01"]
    assert [b["slot"] for b in job["boat"] if "uid" in b] == [3, 10, 16, 23]
    assert len([b for b in job["boat"] if "dummy" in b]) == 21
    assert a.get()["equipment"]["FGA-01"]["dummies"]["1"]["uses"] == 1

    results = []
    for delta in (7200000, 7200001):
        a = Scenario()
        a.lot("Q", 2, "M20")
        a.release("Q")
        a.send("STEP")
        forecast = a.get()["lots"]["Q"]["forecast"]
        a.send("ADVANCE", args={"until": forecast["load_ms"] - 1})
        assert a.get()["lots"]["Q"]["state"] == "MOVING"
        a.send("HOLD", "Q", {"scope": "LOT", "reason_code": "DELAY"})
        until = forecast["first_dry_ms"] + delta
        a.send("ADVANCE", args={"until": until - 1})
        a.send("RELEASE", "H1", {"hold_id": "H1", "evidence": "checked"})
        a.send("STEP")
        s = a.get()
        lot = s["lots"]["Q"]
        results.append(
            (
                s["jobs"]["Q/M21.01"].get("q_ms", {}).get("Q-W01"),
                lot["wait"],
                list(lot.get("overdue", {})),
            )
        )
    check(20, results, [(7200000, None, []), (None, "Q_REVIEW", ["Q-W01"])])
    a.send("RELEASE", "H2", {"hold_id": "H2", "evidence": "checked"}, expect="DISPOSITION_REQUIRED")
    review = {"uid": "Q-W01", "lower_nm": 938.5, "loss_nm": 0.9, "evidence": "reference"}
    a.send("REVIEW_REWASH", "Q", review)
    lot = a.get()["lots"]["Q"]
    assert lot["reviews"][0]["decision"] == "BLOCK" and lot["holds"] == ["H2"]
    assert lot["dry"]["Q-W01"] == forecast["first_dry_ms"]


def transfer_tests(check):
    a = Scenario()
    a.lot("X", 2)
    a.send("RELEASE_LOT", "X", {"plan_rev": "M23", "ready_ms": 0, "handoff": "MANUAL"})
    a.send("STEP")
    lot = a.get()["lots"]["X"]
    assert lot["wait"] == "FAB_OUT"
    manifest = {"carrier": "F-X", "slot_map": lot["slot_map"]}
    args = {"manifest": manifest, "slot_rev": 1, "approval": "verified"}
    a.send("FAB_OUT", "X", dict(args, slot_rev=2), expect="EXIT_BLOCK")
    a.send(
        "FAB_OUT", "X", dict(args, manifest=dict(manifest, carrier="other")), expect="EXIT_BLOCK"
    )
    a.send("FAB_OUT", "X", args)
    a.send("ADVANCE", args={"until": 1000000})
    t = a.get()["lots"]["X"]["transfer"]
    assert t["status"] == "AWAIT_SCAN"
    wrong = {"scan": dict(manifest, slot_map={"X-W01": 2, "X-W02": 1}), "manifest_rev": 1}
    for _ in range(2):
        a.send("RECEIVE", "X", wrong, rev=t["rev"], expect="SCAN_MISMATCH", id="scan1")
    a.send("ADVANCE", args={"until": 2000000})
    s = a.get()
    t = s["lots"]["X"]["transfer"]
    check(
        41,
        (
            t["status"],
            len(t["attempts"]),
            len(t["attempts"][0]["diff"]),
            s["jobs"]["X/M23.01"]["start_ms"],
            s["results"]["valid"],
        ),
        ("QUARANTINE", 1, 2, None, 0),
    )
    a.send("RELEASE", "H1", {"hold_id": "H1", "evidence": "checked"}, expect="DISPOSITION_REQUIRED")
    a.send("HOLD", "X", {"scope": "LOT", "reason_code": "OTHER"})
    a.send("RECEIVE", "X", {"scan": manifest, "manifest_rev": 1}, rev=t["rev"])
    a.send("STEP")
    assert a.get()["lots"]["X"]["holds"] == ["H2"]
    assert a.get()["jobs"]["X/M23.01"]["start_ms"] is None
    a.send("RELEASE", "H2", {"hold_id": "H2", "evidence": "checked"})
    assert a.finish()["results"]["valid"] == 1242


def flow_tests(check):
    import io

    import numpy as np

    from virfab.data import read_state

    invalid = Scenario()
    invalid.lot("Invalid")
    # Fault injection into the private predecessor snapshot, never via an operating API.
    with invalid.store.connect(True) as db:
        fields = read_state(db, invalid.run, "Invalid-W01")
        fields["Leff"][0] = -1
        blob = io.BytesIO()
        np.savez(blob, **fields)
        db.execute(
            "UPDATE physical SET fields=? WHERE run=? AND uid=?",
            (blob.getvalue(), invalid.run, "Invalid-W01"),
        )
    invalid.release("Invalid")
    report = invalid.finish()
    check(
        59,
        (
            report["holds"]["H1"]["code"],
            report["results"]["valid"],
            report["lots"]["Invalid"]["state"],
        ),
        ("MODEL_DOMAIN", 0, "WAIT_RESULT"),
    )
    a = Scenario()
    a.lot("fresh", 2, "FULL")
    a.experiment("FULLX", ["fresh"], {"M21.01": "M21.FGA@1"})
    a.release("fresh")
    s = a.finish()
    check(
        10,
        (
            len(s["jobs"]),
            sum(len(j["completed"]) for j in s["jobs"].values()),
            s["lots"]["fresh"]["lifecycle"],
            s["results"]["valid"],
        ),
        (108, 216, "CLOSED", 1242),
    )
    a = Scenario()
    for name in ("P", "Q"):
        a.lot(name, 2, "M15")
    a.experiment("REF", ["P"])
    a.experiment("EXP", ["Q"], {"M15.05": "M15.SELECT@1"})
    a.release("P")
    a.release("Q")
    s = a.finish()
    check(
        12,
        (
            [l["lifecycle"] for l in s["lots"].values()],
            s["results"]["valid"],
            len(s["publications"]),
        ),
        (["MODULE_DONE"] * 2, 0, 4),
    )
    check(22, s["jobs"]["Q/M15.05"]["setup_ms"], 390000)
    a = Scenario()
    a.lot("W")
    a.experiment("X", ["W"], stop="RESERVED")
    a.experiment("Y", ["W"], stop="SUBMITTED")
    a.reserve("Y", ["W"], "WIP_CONFLICT")
    check(42, [e["status"] for e in a.get()["experiments"].values()], ["RESERVED", "SUBMITTED"])
    a.send("ADVANCE", args={"until": 1800000})
    a.send("ALLOCATE", "X", {"reservation_rev": 5, "assignments": []}, expect="EXPIRED")
    check(43, a.get()["experiments"]["X"]["status"], "EXPIRED")
    a.reserve("Y", ["W"])
    a = Scenario()
    for name in ("A", "B"):
        a.lot(name)
    a.experiment("BOTH", ["A", "B"])
    for name in ("A", "B"):
        a.release(name)
    s = a.finish()
    check(
        46,
        (
            len({r["uid"] for r in s["publications"] if r["experiment"] == "BOTH"}),
            s["results"]["valid"],
        ),
        (2, 1242),
    )


def replay_tests(check):
    histories = []
    for rate in (1, 10000, 0):
        a = Scenario()
        a.lot("A", 2)
        a.release("A")
        with patch("virfab.store.time.monotonic_ns", return_value=0):
            a.send("PLAY", args={"rate": rate, "until": 8000000})
        with patch("virfab.store.time.monotonic_ns", return_value=8000000 * 1000000):
            for _ in range(30):
                if not a.store.tick():
                    break
        s = a.get()
        pubs = s["publications"]
        assert (
            len(pubs) == 2 and pubs[-1]["published_ms"] + 30000 == s["jobs"]["A/M23.01"]["end_ms"]
        )
        assert a.get("results", as_of=pubs[0]["published_ms"] - 1)["valid"] == 0
        assert a.get("results", as_of=pubs[0]["published_ms"])["valid"] == 621
        histories.append(
            (
                a.get("events"),
                pubs,
                a.get("observations", limit=1000),
                a.get("observations", after=1000),
            )
        )
    check(27, len({str(h[:2]) for h in histories}), 1)
    check(54, len({str(h[2:]) for h in histories}), 1)


def correction_tests(check):
    from virfab.data import record_sample

    from .test_p2 import admit, correct, issue

    a = Scenario()
    admit(a, "Read", 1, "FW-01")
    issue(a, {"Read": "EXP"})
    a.finish()
    initial = a.get("observations")["items"][0]
    with a.store.connect(True) as db:
        args = db.execute("SELECT run,id,uid,step,meta,data,curves,n FROM samples").fetchone()
        assert record_sample(db, *args) is None
    corrected = round(initial["value"] + 0.12, 3)
    for _ in range(2):
        correct(a, initial, corrected, id="same")
    correct(a, initial, corrected, expect="STALE")
    prior = a.get("observations", as_of=399999999)["items"]
    current = a.get("observations")["items"]
    check(
        71,
        (
            len(prior),
            len(current),
            prior[0]["rev"],
            current[0]["rev"],
            prior[0]["value"] == initial["value"],
            current[0]["value"] == corrected,
            current[0]["supersedes"] == initial["version"],
            a.get("p2", experiment="Test")["attempts"],
        ),
        (27, 27, 1, 2, True, True, True, 26),
    )


def run():
    from .test_issuance import acceptance as issuance_tests
    from .test_pvd import acceptance as pvd_tests
    from .test_sorting import acceptance as sorting_tests
    from .test_transport import acceptance as transport_tests

    parser = argparse.ArgumentParser()
    parser.add_argument("--reference", action="store_true")
    parser.add_argument("--browser", action="store_true")
    parser.add_argument(
        "--install",
        action="store_true",
        help="AT-081 with a fresh uv environment and local servers",
    )
    parser.add_argument(
        "--endurance", type=Path, metavar="DAILY_CSV", help="AT-080 and daily carryover evidence"
    )
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    for destination in (args.report, args.endurance):
        if destination:
            destination.parent.mkdir(parents=True, exist_ok=True)
    m = Master()
    cases = {
        row["test_id"]: dict(
            row, actual="", evidence="", seed="", model="", build="", master_rev=m.version
        )
        for row in m.tables["tests"]
    }
    build = hashlib.sha256()
    for path in sorted(
        [Path("main.py"), Path("uv.lock"), *Path("virfab").glob("*.*"), *Path("tests").glob("*.py")]
    ):
        build.update(path.read_bytes())
    failures = []
    groups = [
        master_tests,
        catalog_tests,
        clock_tests,
        operation_tests,
        batch_tests,
        transfer_tests,
        transport_tests,
        issuance_tests,
        sorting_tests,
        pvd_tests,
        correction_tests,
        flow_tests,
        replay_tests,
    ]
    if args.browser:
        from .browser import browser_tests

        groups.append(browser_tests)
    if args.reference:
        groups.append(reference_tests)
    if args.install:
        from .installation import installation

        groups.append(installation)
    if args.endurance:
        from .endurance import endurance

        def full_fab(check):
            endurance(check, args.endurance)

        groups.append(full_fab)

    def check(number, actual, expected):
        row = cases[f"AT-{number:03}"]
        status = "PASS" if actual == expected else "FAIL"
        row.update(
            status=status,
            actual=json.dumps(actual, ensure_ascii=False, default=str),
            evidence=group.__module__ + "." + group.__name__,
            build=build.hexdigest()[:16],
            model="F07-UID@1"
            if number == 71
            else "F08.1"
            if number in (53, 55)
            else MODEL
            if row["mode"] == "D"
            else "REF",
            seed="81220" if number in (47, 53, 55) else "101" if row["mode"] == "D" else "",
        )
        print(row["test_id"], status, row["actual"] if status == "FAIL" else "", flush=True)

    for group in groups:
        try:
            group(check)
        except Exception:  # noqa: BLE001 - report other groups even if a driver crashes
            traceback.print_exc()
            failures.append(group.__name__)
    if args.report:
        with args.report.open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(
                f, fieldnames=next(iter(cases.values())).keys(), lineterminator="\n"
            )
            writer.writeheader()
            writer.writerows(cases.values())
    counts = Counter(row["status"] for row in cases.values())
    print(counts, failures)
    return int(bool(failures or counts["FAIL"]))


if __name__ == "__main__":
    sys.exit(run())
