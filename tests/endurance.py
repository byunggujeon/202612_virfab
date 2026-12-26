"""AT-080. Run real FULL dispatch, persist day 15 and compare both continuations."""

import csv
import hashlib
from collections import Counter
from pathlib import Path

from virfab import lineage
from virfab.commands import apply, validate
from virfab.data import encode
from virfab.engine import Engine
from virfab.store import ROLES, Store, audit, restore

from .scenario import Scenario

MINUTE = 60000
DAY = 1440 * MINUTE


class Monitored(Engine):
    production = False

    def step(self):
        s = self.s
        n = len(s["publications"])
        super().step()
        for p in s["publications"][n:]:
            assert p["measured_ms"] <= p["published_ms"] == s["ms"]
            assert s["jobs"][p["job"]]["completed"][p["uid"]] == p["measured_ms"]
        ports = set()
        units = set()
        cars = set()

        def occupy(loc, slot):
            assert slot and 1 <= slot <= s["stations"][loc]["capacity"]
            assert (loc, slot) not in ports, (s["ms"], loc, slot)
            ports.add((loc, slot))

        for l in s["lots"].values():
            if l.get("port"):
                occupy(l["location"], l["port"])
            if l["state"] in ("RUNNING", "INTERRUPTED"):
                job = s["jobs"][l["jobs"][l["cursor"]]]
                assert (
                    job["state"] == l["state"] and s["equipment"][job["tool"]]["job"] == job["id"]
                )
                assert not units.intersection(job["resources"])
                units.update(job["resources"])
            if l.get("move"):
                m = s["moves"][l["move"]]
                occupy(m["dest"], m["port"])
                assert m["vehicle"] not in cars and m["carrier"] == l["carrier"]
                cars.add(m["vehicle"])
                assert s["vehicles"][m["vehicle"]]["active"] == m["id"]
                assert l["location"] == (m["vehicle"] if m["state"] == "MOVING" else m["source"])
            if not l.get("port") and l["state"] not in ("MOVING", "DONE"):
                assert not l["cursor"] and l["location"] == "IN-01"

    def send(self, op, target, args, rev):
        s = self.s
        cmd = {
            "id": f"check-{s['rev']}",
            "op": op,
            "target": target,
            "reason": "AT-080",
            "expected_rev": rev,
            "args": args,
        }
        if op == "ADVANCE":
            cmd["epoch"] = s["epoch"]
        validate(self.master, ROLES, cmd)
        result = apply(self, cmd, "engineer")
        audit(self.db, s["id"], s["ms"], "engineer", ROLES, cmd, "OK")
        return result

    def until(self, ms):
        self.send("ADVANCE", self.s["id"], {"until": ms}, self.s["rev"])

    def admit(self, i):
        name = f"L{i:02}"
        slots = {f"{name}W{n:02}": n for n in range(1, 26)}
        l = self.send(
            "CREATE_LOT",
            name,
            {
                "qty": 25,
                "product": "NMOS_01",
                "plan_rev": "FULL",
                "carrier": "F" + name,
                "slot_map": slots,
            },
            0,
        )
        return self.send(
            "RELEASE_LOT",
            name,
            {"plan_rev": "FULL", "ready_ms": self.s["ms"], "auto_split": self.production},
            l["rev"],
        )

    def fault(self, noon):
        s = self.s
        asset = s["equipment"]["IN-01"]
        self.until(noon + MINUTE)
        while asset["status"] != "RUN":
            assert s["queue"] and s["queue"][0][0] < noon + DAY // 2 - 50 * MINUTE
            self.until(s["queue"][0][0])
        job = s["jobs"][asset["job"]]
        start = s["ms"]
        done = dict(job["completed"])
        self.send(
            "FAIL",
            asset["id"],
            {"scope": "TOOL", "cause": "drive", "affected": [job["id"]]},
            asset["rev"],
        )
        self.until(start + 40 * MINUTE)
        self.send("REPAIR", asset["id"], {"repair_record": "drive checked"}, asset["rev"])
        self.until(start + 50 * MINUTE)
        self.send("QUALIFY", asset["id"], {"scope": "TOOL", "test_result": "PASS"}, asset["rev"])
        assert job["state"] == "INTERRUPTED" and job["completed"] == done
        key = job["interruptions"][-1]["hold"]
        self.send("RELEASE", key, {"hold_id": key, "evidence": "QA resume remaining work"}, 1)
        assert job["state"] == "RUNNING"
        return f"{asset['id']} {job['id']} FAIL {start} REPAIR {start + 40 * MINUTE} QUALIFY+QA {start + 50 * MINUTE}"

    def daily(self, d):
        s = self.s
        noon = (d - 1) * DAY + DAY // 2
        self.until(noon)
        lot = self.admit(19 + d)
        action = ""
        if d == 5:
            action = f"MET-01 PM {noon}..{noon + 45 * MINUTE}"
            assert s["equipment"]["MET-01"]["status"] == "PM"
        if d == 10:
            action = self.fault(noon)
        if d == 20:
            key = self.send(
                "HOLD", lot["id"], {"scope": "LOT", "reason_code": "CHECK"}, lot["rev"]
            )["holds"][-1]
            self.until(noon + 120 * MINUTE)
            assert not lot["cursor"] and lot["state"] == "READY"
            self.send("RELEASE", key, {"hold_id": key, "evidence": "checked"}, 1)
            action = f"{lot['id']} HOLD {noon} RELEASE {s['ms']}"
        self.until(d * DAY)
        if d == 15:
            action = f"BACKUP {s['ms']}"
        inventory = lineage.inventory(s)
        assert inventory["balanced"] and inventory["total"] == 25 * (20 + d)
        lots = list(s["lots"].values())
        waiting = sum(
            l["cursor"] == 0 and not l.get("port") and l["state"] == "READY" for l in lots
        )
        completed = sum(l["lifecycle"] == "CLOSED" for l in lots)
        transferred = sum(l["lifecycle"] == "TRANSFERRED" for l in lots)
        reasons = Counter(l["wait"] or l["state"] for l in lots if l["state"] != "DONE")
        total, future = self.db.execute(
            "SELECT COUNT(*),COUNT(*) FILTER(WHERE published IS NULL OR published>?) FROM samples WHERE run=?",
            (s["ms"], s["id"]),
        ).fetchone()
        assert not future and total == len(s["publications"])
        return {
            "day": d,
            "arrival_ms": noon,
            "arrived": lot["id"],
            "opening": 19 + d,
            "added": 1,
            "ingress": waiting,
            "wip": len(lots) - waiting - completed - transferred,
            "closed": completed,
            "wafers": inventory["total"],
            "events": s["watermark"],
            "samples": total,
            "moves": len(s["moves"]),
            "reasons": encode(reasons),
            "action": action,
            "all_auto_pm": sum(
                len(a.get("automatic_services", [])) for a in s["equipment"].values()
            ),
            "port_relief": sum(
                m.get("reason") == "PORT_RELIEF" and m["state"] == "DONE"
                for m in s["moves"].values()
            ),
            **(
                {
                    "split": transferred,
                    "closed_wafers": inventory["counts"].get("CLOSED", 0),
                    "closed_roots": sum(
                        bool(l.get("children"))
                        and all(s["lots"][k]["lifecycle"] == "CLOSED" for k in l["children"])
                        for l in lots
                    ),
                    "auto_pm": len(s["equipment"]["MET-01"].get("automatic_services", [])),
                    "overdue": sum(len(l.get("overdue", {})) for l in lots),
                }
                if self.production
                else {}
            ),
        }


def segment(store, start, end, production=False):
    with store.connect(True) as db:
        s = store.load(db, "FAB")
        e = Monitored(store.master, store.model, s, db)
        e.production = production
        if start == 1:
            for i in range(20):
                e.admit(i)
            pm = 4 * DAY + DAY // 2
            e.send(
                "SET_PM", "MET-01", {"scope": "TOOL", "start_ms": pm, "end_ms": pm + 45 * MINUTE}, 1
            )
            if production:
                e.send("SET_AUTO_PM", "MET-01", {"enabled": True}, 2)
        rows = []
        for day in range(start, end + 1):
            rows.append(e.daily(day))
            print(
                "FULL",
                day,
                rows[-1]["events"],
                rows[-1]["reasons"],
                rows[-1].get("closed_wafers", ""),
                flush=True,
            )
        store.save(db, s)
        return rows


def fingerprint(store):
    h = hashlib.sha256()
    with store.connect() as db:
        # Match the primary keys so SQLite streams large physical/curve blobs
        # in index order instead of sorting copies of the full payloads.
        for sql in (
            "SELECT state FROM runs ORDER BY id",
            "SELECT * FROM events ORDER BY run,position",
            "SELECT * FROM samples ORDER BY run,id",
            "SELECT * FROM physical ORDER BY run,uid,step",
        ):
            for row in db.execute(sql):
                for item in row:
                    raw = item if isinstance(item, bytes) else encode(item).encode()
                    h.update(len(raw).to_bytes(8, "big"))
                    h.update(raw)
    return h.hexdigest()


def verify_routes(s):
    free = {}
    for m in sorted(s["moves"].values(), key=lambda v: v["start_ms"]):
        assert m["start_ms"] >= free.get(m["vehicle"], 0)
        free[m["vehicle"]] = m["return_ms"]
        assert m["start_ms"] < m["pickup_ms"] < m["drop_ms"] < m["return_ms"]
        for nodes, a, b in m["guards"]:
            for node in nodes:
                assert a >= free.get(node, (0, None))[0] or free[node][1] == m["id"]
                free[node] = (b, m["id"])


def endurance(check, report=None):
    a = Scenario()
    try:
        rows = segment(a.store, 1, 15)
        backup = Path(a.tmp.name) / "mid.db"
        a.store.backup(backup)
        continuous = segment(a.store, 16, 30)
        digest = fingerprint(a.store)
        target = backup.with_name("resumed.db")
        restore(backup, target)
        resumed = Store(target)
        resumed.restart()
        replay = segment(resumed, 16, 30)
        restored_digest = fingerprint(resumed)
        assert replay == continuous and digest == restored_digest
        rows += continuous
        with resumed.connect() as db:
            s = resumed.load(db, a.run)
            verify_routes(s)
            assert s["equipment"]["IN-01"]["service"][-1]["op"] == "QUALIFY"
            assert any(
                j.get("interruptions") and len(j["completed"]) == 25 for j in s["jobs"].values()
            )
            [review] = [r for r in s["holds"].values() if r["code"] == "CHECK"]
            assert review["released_ms"] - review["placed_ms"] == 120 * MINUTE
        for i, r in enumerate(rows):
            assert (
                r["opening"] + r["added"]
                == r["ingress"] + r["wip"] + r["closed"]
                == r["wafers"] // 25
            )
            if i:
                assert r["opening"] == rows[i - 1]["wafers"] // 25
        if report:
            with Path(report).open("w", encoding="utf-8", newline="") as f:
                writer = csv.DictWriter(f, fieldnames=list(rows[0]) + ["final_sha256"])
                writer.writeheader()
                writer.writerows(
                    dict(r, final_sha256=digest if r["day"] == 30 else "") for r in rows
                )
        check(
            80,
            (len(rows), len(s["lots"]), rows[-1]["wafers"], len(replay), digest == restored_digest),
            (30, 50, 1250, 15, True),
        )
    finally:
        a.tmp.cleanup()
