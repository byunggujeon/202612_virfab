import tempfile
from pathlib import Path
from uuid import uuid4

from virfab.commands import CLOCK
from virfab.physics import MODEL
from virfab.store import ROLES, Store


class Scenario:
    def __init__(self, run="FAB", seed=101):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tmp.name) / "fab.db")
        self.token = self.store.account("engineer", ROLES)
        self.run = run
        self.create(seed)

    def create(self, seed):
        self.send(
            "CREATE_RUN",
            self.run,
            {"master_rev": self.store.master.version, "mode": "DYNAMIC", "seed": seed},
            rev=0,
        )

    def get(self, endpoint="", **query):
        return self.store.query(self.token, ["runs", self.run, endpoint], query)

    def send(self, op, target=None, args=None, rev=None, expect="OK", token=None, **extra):
        target = target or self.run
        cmd = {
            "id": str(uuid4()),
            "op": op,
            "target": target,
            "args": args or {},
            "reason": "integration",
        }
        if rev is None:
            s = self.get()
            if op in CLOCK:
                rev = s["rev"]
                cmd["epoch"] = s["epoch"]
            else:
                rev = next(
                    (
                        s[key][target]["rev"]
                        for key in ("lots", "experiments", "holds", "equipment")
                        if target in s[key]
                    ),
                    0,
                )
        cmd.update(expected_rev=rev, **extra)
        _, reply = self.store.command(token or self.token, self.run, cmd, op == "CREATE_RUN")
        assert reply["code"] == expect, (op, reply)
        return reply

    def lot(self, name, qty=1, profile="M23", snapshot=True):
        slots = {f"{name}-W{i:02}": i for i in range(1, qty + 1)}
        self.send(
            "CREATE_LOT",
            name,
            {
                "product": "NMOS_01",
                "qty": qty,
                "carrier": "F-" + name,
                "slot_map": slots,
                "plan_rev": profile,
            },
        )
        if snapshot and profile != "FULL":
            self.send(
                "IMPORT_STATE",
                name,
                {"source": "SIM_INPUT", "model_rev": MODEL, "uid_map": slots, "units": "F08"},
            )

    def experiment(self, name, lots, patch=None, tools=None, stop="ISSUED", arms=None):
        pool = self.get()["lots"]
        profile = pool[lots[0]]["plan_rev"]
        self.send("CREATE_EXP", name, {"title": name, "scope": profile, "objective": "comparison"})
        self.send("EDIT_PLAN", name, {"base_rev": 1, "scope": profile, "patch": patch or {}})
        rows = []
        for key in lots:
            lot = pool[key]
            step = lot["steps"][-1]
            rows.append(
                {
                    "lot": key,
                    "group_id": arms[key] if arms else "REF",
                    "target": lot["uids"],
                    "step": step,
                    "tools": tools or self.store.master.steps[step]["choices"].split("|"),
                }
            )
        self.send("EDIT_SPLIT", name, {"rows": rows, "criteria": "all"})
        args = {"plan_rev": 2, "split_rev": 1}
        if stop in ("SUBMITTED", "RESERVED"):
            args["allocation"] = "manual"
        self.send("SUBMIT", name, args)
        if stop == "RESERVED":
            self.reserve(name, lots)
        if stop in ("SUBMITTED", "RESERVED"):
            return
        exp = self.get()["experiments"][name]
        self.send("APPROVE", name, {"content_hash": exp["hash"], "decision": "APPROVE"})
        self.send("ISSUE", name, {"approval_ids": [exp["hash"]], "expected_revs": exp["lot_revs"]})

    def reserve(self, name, lots, expect="OK"):
        pool = self.get()["lots"]
        self.send(
            "RESERVE",
            name,
            {
                "uids": [u for k in lots for u in pool[k]["uids"]],
                "ttl": 1800000,
                "slot_revs": {k: 1 for k in lots},
                "windows": {k: [0, len(pool[k]["steps"])] for k in lots},
            },
            expect=expect,
        )

    def release(self, name, **extra):
        lot = self.get()["lots"][name]
        self.send(
            "RELEASE_LOT",
            name,
            {"plan_rev": lot["plan_rev"], "ready_ms": self.get()["ms"]},
            **extra,
        )

    def finish(self):
        self.send("ADVANCE", args={"until": 400000000})
        return self.get()
