import hashlib
import json
import secrets
import sqlite3
import time
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from . import (
    analysis,
    catalog,
    checkpoints,
    doe,
    electrical,
    fab,
    history,
    improvement,
    inline,
    intake,
    lineage,
    maintenance,
    monitoring,
    notebook,
    p2,
    planning,
    quality,
    rms,
    research,
    parameters,
    response,
    study,
    tracking,
    transport,
    utilization,
)
from .commands import (
    CLOCK,
    EXTENSIONS,
    INTAKE,
    SUPPORTED,
    Error,
    apply,
    canonical_roles,
    digest,
    identifier,
    integer,
    permitted,
    require,
    validate,
)
from .data import curve, encode, summary
from .engine import Engine, initial, restore_auto_pm, restore_deadlines
from .master import Master
from .physics import DIE_LIMITS, MODEL, MODELS, Model
from .scheduling import LIMIT, POLICIES, dispatch_report

ROLES = {"VIEW", "OP", "ENGR", "ECO", "EQ", "QA", "ADMIN"}
SCHEMA = (
    """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS accounts(actor TEXT PRIMARY KEY, roles TEXT, token TEXT UNIQUE, enabled INTEGER);
CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY, state TEXT);
CREATE TABLE IF NOT EXISTS catalog(id TEXT PRIMARY KEY, version TEXT UNIQUE, changes TEXT,
                                   author TEXT, published INTEGER, approver TEXT);
CREATE TABLE IF NOT EXISTS commands(run TEXT, actor TEXT, id TEXT, hash TEXT, status INTEGER, reply TEXT,
                                    PRIMARY KEY(run,actor,id));
CREATE TABLE IF NOT EXISTS events(run TEXT, position INTEGER, ms INTEGER, phase INTEGER, seq INTEGER,
                                  op TEXT, target TEXT, detail TEXT, PRIMARY KEY(run,position), UNIQUE(run,seq));
CREATE TABLE IF NOT EXISTS physical(run TEXT, uid TEXT, step TEXT, fields BLOB, PRIMARY KEY(run,uid,step));
CREATE TABLE IF NOT EXISTS samples(run TEXT, id TEXT, uid TEXT, step TEXT, meta TEXT, data TEXT, curves BLOB,
                                   n INTEGER, published INTEGER, PRIMARY KEY(run,id));
CREATE INDEX IF NOT EXISTS by_uid ON samples(run,uid,published);
CREATE TABLE IF NOT EXISTS audit(position INTEGER PRIMARY KEY, utc TEXT, run TEXT, ms INTEGER, actor TEXT,
                                 roles TEXT, command_id TEXT, op TEXT, target TEXT, reason TEXT, code TEXT);
CREATE TABLE IF NOT EXISTS checkpoints(run TEXT,id TEXT,ms INTEGER,watermark INTEGER,actor TEXT,reason TEXT,
                                         state TEXT,physical_keys TEXT,digest TEXT,PRIMARY KEY(run,id));
CREATE TABLE IF NOT EXISTS analyses(run TEXT,id TEXT,rev INTEGER,ms INTEGER,actor TEXT,report TEXT,
                                   PRIMARY KEY(run,id,rev));
PRAGMA user_version=1;
"""
    + notebook.SCHEMA
    + rms.SCHEMA
)


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def audit(db, run, ms, actor, roles, cmd, code):
    fields = [str(cmd.get(k, ""))[:120] for k in ("id", "op", "target")]
    reason = cmd.get("reason", "") if code == "OK" else ""
    db.execute(
        "INSERT INTO audit VALUES(NULL,?,?,?,?,?,?,?,?,?,?)",
        (
            datetime.now(UTC).isoformat(),
            run,
            ms,
            actor,
            ",".join(sorted(roles)),
            *fields,
            reason,
            code,
        ),
    )


def authenticate(db, token):
    account = db.execute(
        "SELECT actor,roles FROM accounts WHERE token=? AND enabled=1",
        (token_hash(token),),
    ).fetchone()
    require(account, "UNAUTHENTICATED", 401)
    return account[0], canonical_roles(account[1].split(",")) | {"VIEW"}


def auto(engine):
    s = engine.s
    if s["status"] != "AUTO":
        return
    until = s["until"] if s["until"] is not None else LIMIT
    elapsed = (time.monotonic_ns() - s["anchor_ns"]) * s["rate"] // 1000000
    goal = min(until, s["anchor_ms"] + elapsed) if s["rate"] else until
    if s["queue"] and not s["rate"]:
        goal = min(goal, s["queue"][0][0])
    if s["queue"] or s["until"] is not None:
        engine.advance(goal)
    if s["ms"] == until or (not s["queue"] and s["until"] is None):
        s.update(
            status="PAUSED",
            epoch=s["epoch"] + 1,
            until=None,
            stop_reason="TARGET" if s["ms"] == until else "IDLE",
        )


def visible(s, db, base):
    master = catalog.resolve(db, base, s["master_rev"]) if s.get("policy") == "SPT" else None
    fields = {
        k: v
        for k, v in s.items()
        if k not in ("queue", "suspended", "free", "anchor_ms", "anchor_ns")
    }
    if "rms" in s:
        fields["library_rev"] = rms.library_rev(db, s["rms"]["scope"])
    return dict(
        fields,
        die_spec=s.get("die_spec", 1),
        intake=intake.view(s),
        next_ms=s["queue"][0][0] if s["queue"] else None,
        results=summary(s["publications"]),
        inventory=lineage.inventory(s),
        flow=transport.congestion(s),
        dispatch=dispatch_report(master, s),
        stations=transport.view(s),
    )


class Store:
    def __init__(self, path):
        self.path = Path(path)
        self.master = Master()
        self.models = {v: Model(self.master.grid, v) for v in MODELS}
        self.model = self.models[MODEL]
        with self.connect() as db:
            require(db.execute("PRAGMA user_version").fetchone()[0] in (0, 1), "VERSION")
            db.executescript(SCHEMA)

    @contextmanager
    def connect(self, write=False):
        db = sqlite3.connect(self.path, timeout=30)
        db.row_factory = sqlite3.Row
        try:
            with db:
                db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
                yield db
        finally:
            db.close()

    def account(self, actor, roles, research_scope=None):
        require(identifier(actor) and set(roles) <= ROLES, "ROLE")
        token = secrets.token_urlsafe(32)
        with self.connect(True) as db:
            db.execute(
                "INSERT OR REPLACE INTO accounts VALUES(?,?,?,?)",
                (actor, ",".join(sorted(roles)), token_hash(token), int(bool(roles))),
            )
            db.execute("DELETE FROM research_profiles WHERE actor=?", (actor,))
            if research_scope is not None:
                require(
                    identifier(research_scope)
                    and research_scope != "STANDARD"
                    and "ADMIN" not in roles,
                    "ROLE",
                )
                db.execute("INSERT INTO research_profiles VALUES(?,?)", (actor, research_scope))
            audit(db, None, 0, "LOCAL", roles, {"op": "ACCOUNT", "target": actor}, "OK")
        return token

    def load(self, db, run):
        row = db.execute("SELECT state FROM runs WHERE id=?", (run,)).fetchone()
        require(row, "NOT_FOUND", 404)
        s = json.loads(row[0])
        require(s["model"] in MODELS, "VERSION", 409)
        restore_deadlines(s)
        if any("limit_wafers" not in a.get("auto_pm", {}) for a in s["equipment"].values()):
            restore_auto_pm(s, rms.resolve(db, self.master, s))
        if "stations" not in s:
            transport.setup(s, rms.resolve(db, self.master, s))
        return s

    def save(self, db, s):
        db.execute("UPDATE runs SET state=? WHERE id=?", (encode(s), s["id"]))

    def restart(self):
        with self.connect(True) as db:
            for row in db.execute("SELECT id FROM runs").fetchall():
                s = self.load(db, row[0])
                rms.resolve(db, self.master, s)
                if s["status"] == "AUTO":
                    s.update(
                        status="PAUSED",
                        epoch=s["epoch"] + 1,
                        until=None,
                        stop_reason="RESTART",
                    )
                    self.save(db, s)

    def tick(self):
        with self.connect() as db:
            names = [
                r[0]
                for r in db.execute(
                    "SELECT id FROM runs WHERE json_extract(state,'$.status')='AUTO'"
                )
            ]
        for name in names:
            with self.connect(True) as db:
                # Another writer can pause and remove a Run after the AUTO scan.
                if not db.execute("SELECT 1 FROM runs WHERE id=?", (name,)).fetchone():
                    continue
                s = self.load(db, name)
                engine = Engine(rms.resolve(db, self.master, s), self.models[s["model"]], s, db)
                auto(engine)
                # Amortize JSON writes for a large MAX run. Stop between timestamps.
                if s["rate"] == 0 and len(s["jobs"]) >= 100:
                    deadline = time.monotonic() + 0.060
                    for _ in range(255):
                        if s["status"] != "AUTO" or time.monotonic() >= deadline:
                            break
                        auto(engine)
                rms.snapshot(engine.master, s)
                self.save(db, s)
        return bool(names)

    def delete_history(self, token, request):
        with self.connect(True) as db:
            actor, roles = authenticate(db, token)
            require("ADMIN" in roles, "FORBIDDEN", 403)
            require(isinstance(request, dict), "FIELD", 400)
            result = history.delete(db, request)
            audit(
                db,
                None,
                0,
                actor,
                roles,
                {
                    "op": "DELETE_HISTORY",
                    "target": result["scope"],
                    "reason": str(result["deleted"]),
                },
                "OK",
            )
            return result

    def save_note(self, token, run, request):
        with self.connect(True) as db:
            actor, roles = authenticate(db, token)
            require("ENGR" in roles and not rms.profile(db, actor), "FORBIDDEN", 403)
            try:
                return notebook.update(db, self.load(db, run), actor, request)
            except (KeyError, TypeError, ValueError) as exc:
                raise Error("FIELD", 400) from exc

    def recipe_command(self, token, cmd):
        with self.connect(True) as db:
            actor, roles = authenticate(db, token)
            return rms.command(db, self.master, actor, roles, cmd)

    def command(self, token, run, cmd, create=False):
        require(isinstance(cmd, dict) and identifier(run), "FIELD", 400)
        with self.connect(True) as db:
            actor, roles = authenticate(db, token)
            scope = rms.profile(db, actor)
            if scope:
                require(cmd.get("op") in research.OPS, "FORBIDDEN", 403)
                research.check(db, scope, run)
            request_id = cmd.get("id")
            ms = 0
            db.execute("SAVEPOINT command")
            store = False
            try:
                validate(self.master, roles, cmd)
                require(create == (cmd["op"] == "CREATE_RUN"), "FIELD", 400)
                fingerprint = digest(cmd)
                prior = db.execute(
                    "SELECT hash,status,reply FROM commands WHERE run=? AND actor=? AND id=?",
                    (run, actor, request_id),
                ).fetchone()
                if prior:
                    require(prior[0] == fingerprint, "KEY_CONFLICT", 409)
                    return prior[1], json.loads(prior[2])
                store = True
                if create:
                    args = cmd["args"]
                    require(
                        cmd["target"] == run
                        and cmd["expected_rev"] == 0
                        and args["mode"] == "DYNAMIC"
                        and integer(args["seed"]),
                        "INVALID_MASTER",
                    )
                    require(
                        not db.execute("SELECT 1 FROM runs WHERE id=?", (run,)).fetchone(),
                        "EXISTS",
                        409,
                    )
                    s = initial(
                        catalog.resolve(db, self.master, args["master_rev"]),
                        run,
                        args["seed"],
                    )
                    if "policy" in args:
                        require(args["policy"] in POLICIES, "INVALID_POLICY")
                        s["policy"] = args["policy"]
                    if args.get("response") == parameters.MODEL:
                        require("settings" not in args, "INVALID_MASTER")
                        rms.setup(
                            catalog.resolve(db, self.master, s["master_rev"]),
                            s,
                            rms.scope_for(db, actor, roles, args.get("scope")),
                        )
                    elif "scope" in args:
                        raise Error("FIELD")
                    elif "response" in args or "settings" in args:
                        inputs = args.get("settings", {})
                        require(
                            args.get("response") in (response.VERSION, response.STRIP_VERSION)
                            and isinstance(inputs, dict)
                            and all(
                                k in response.LEVELS
                                and type(v) in (float, int)
                                and v in response.LEVELS[k]
                                for k, v in inputs.items()
                            ),
                            "INVALID_MASTER",
                        )
                        s["response"] = args["response"]
                        s["settings"] = {k: inputs.get(k, v[0]) for k, v in response.LEVELS.items()}
                    db.execute("INSERT INTO runs VALUES(?,?)", (run, encode(s)))
                    obj, start = s, 0
                else:
                    s = self.load(db, run)
                    ms, start = s["ms"], s["watermark"]
                    engine = Engine(
                        rms.resolve(db, self.master, s),
                        self.models[s["model"]],
                        s,
                        db,
                    )
                    if s["status"] == "AUTO" and s["rate"] and cmd["op"] in ("PAUSE", "RATE"):
                        auto(engine)
                    if "rms" in s:
                        rms.scope_for(db, actor, roles, s["rms"]["scope"])
                    if cmd["op"] == "ENABLE_RECIPE":
                        obj = rms.enable(db, engine.master, s, cmd, actor)
                    elif cmd["op"] in ("CHECKPOINT", "FORK"):
                        obj = checkpoints.command(db, s, cmd, actor)
                    elif cmd["op"] == "SAVE_ANALYSIS":
                        obj = monitoring.save(db, s, cmd, actor, engine.master)
                    elif cmd["op"] in ("EDIT_MASTER", "PUBLISH_MASTER"):
                        obj = catalog.edit(engine, self.master, cmd, actor)
                    else:
                        obj = apply(engine, cmd, actor)
                        if "intake" in s and cmd["op"] not in CLOCK | INTAKE:
                            intake.changed(s)
                    rms.snapshot(engine.master, s)
                    if cmd["op"] in ("PLAY", "RATE"):
                        s.update(anchor_ns=time.monotonic_ns(), anchor_ms=s["ms"])
                    self.save(db, s)
                ms = s["ms"]
                status = 200
                reply = {
                    "ok": True,
                    "code": "OK",
                    "command_id": request_id,
                    "applied_ms": ms,
                    "new_rev": obj["rev"],
                    "affected_ids": [cmd["target"]],
                    "epoch": s["epoch"],
                    "event_refs": list(range(start + 1, s["watermark"] + 1)),
                }
                if cmd["op"] == "APPLY_LOT":
                    args = cmd["args"]
                    reply["affected_ids"].extend(item["id"] for item in args.get("copies", []))
                    if "draft" in args:
                        note = args["draft"]
                        cfg = args.get("create")
                        key = (
                            notebook.new_key(cfg["plan_rev"], cfg["qty"], cfg.get("prior"))
                            if cfg
                            else "lot/" + args["lot"]
                        )
                        require(isinstance(note, dict) and note["id"] == key, "FIELD")
                        notebook.discard(db, run, actor, note["id"], note["rev"])
                if "master_rev" in obj:
                    reply["master_rev"] = obj["master_rev"]
                if cmd["op"] == "FORK":
                    reply["affected_ids"].append(cmd["args"]["new_id"])
                if cmd["op"] == "MOVE":
                    reply["move_id"] = obj["move"]
                # A rejected physical receipt is itself a durable quarantine record.
                if cmd["op"] == "RECEIVE" and obj["status"] == "QUARANTINE":
                    status = 409
                    reply.update(ok=False, code="SCAN_MISMATCH", diff=obj["attempts"][-1]["diff"])
                if cmd["op"] in ("SPLIT", "MERGE", "SCAN_SORT", "REQUEST_DISPOSITION"):
                    reply["record_id"] = obj["id"]
                    reply["affected_ids"] = obj.get("sources", [cmd["target"]]) + [
                        d["id"] for d in obj.get("destinations", [])
                    ]
                if cmd["op"] == "SCAN_SORT" and obj["status"] == "MISMATCH":
                    status = 409
                    reply.update(ok=False, code="SCAN_MISMATCH", diff=obj["scans"][-1]["diff"])
            except (Error, TypeError, ValueError, KeyError, OverflowError) as exc:
                db.execute("ROLLBACK TO command")
                error = exc if isinstance(exc, Error) else Error("FIELD", 400)
                status, reply = error.status, error.body
            if store:
                db.execute(
                    "INSERT INTO commands VALUES(?,?,?,?,?,?)",
                    (run, actor, request_id, fingerprint, status, encode(reply)),
                )
            audit(db, run, ms, actor, roles, cmd, reply["code"])
            return status, reply

    def query(self, token, path, query):
        with self.connect() as db:
            actor, roles = authenticate(db, token)
            scope = rms.profile(db, actor)
            if path and path[0] in ("recipe-schemas", "recipes"):
                require(len(path) <= 3, "NOT_FOUND", 404)
                return rms.listing(db, self.master, actor, roles, path, query)
            if scope:
                if path == ["runs"]:
                    return {
                        "items": [
                            dict(r)
                            for r in db.execute(
                                "SELECT id,json_extract(state,'$.status') AS status,json_extract(state,'$.ms') AS ms FROM runs WHERE json_extract(state,'$.rms.scope')=? ORDER BY id",
                                (scope,),
                            )
                        ]
                    }
                if path != ["me"]:
                    require(len(path) >= 2 and path[0] == "runs", "FORBIDDEN", 403)
                    research.check(db, scope, path[1])
                    require(len(path) == 2 or path[2] in research.READ, "FORBIDDEN", 403)
            if len(path) >= 3 and path[0] == "runs" and path[2] in ("recipes", "parameter-catalog"):
                require(len(path) <= 4, "NOT_FOUND", 404)
                state = self.load(db, path[1])
                require("rms" in state, "RECIPE_INCOMPATIBLE")
                return rms.listing(
                    db,
                    self.master,
                    actor,
                    roles,
                    ["bindings" if path[2] == "recipes" else path[2], *path[3:]],
                    dict(query, run=path[1], scope=state["rms"]["scope"]),
                )
            require(len(path) <= 3, "NOT_FOUND", 404)
            result = self._query(db, actor, roles, path, query, scope)
            if scope and path != ["me"]:
                endpoint = path[2] if len(path) > 2 else ""
                if endpoint in ("trace", "journey", "wafer"):
                    return result
                return research.project(endpoint, result, result)
            return result

    def _query(self, db, actor, roles, path, query, scope):
        require(len(path) <= 3, "NOT_FOUND", 404)
        if path == ["compare"]:
            return quality.compare(self, db, query)
        if path == ["history"]:
            require("ADMIN" in roles, "FORBIDDEN", 403)
            return history.preview(db)
        if path == ["masters"]:
            return {
                "versions": [
                    dict(r)
                    for r in db.execute(
                        "SELECT id,version FROM catalog WHERE published=1 ORDER BY id"
                    )
                ]
            }
        if path == ["me"]:
            ops = [
                k
                for k, r in (self.master.actions | EXTENSIONS).items()
                if k in SUPPORTED and permitted(r, roles)
            ]
            return {
                "actor": actor,
                "roles": sorted(roles),
                "ops": sorted(
                    (set(ops) & research.OPS if scope else set(ops))
                    | (
                        rms.OPS
                        if "ENGR" in roles
                        else (rms.EQ_OPS if "EQ" in roles else set())
                    )
                ),
                "research_scope": scope,
                "recipe_schema_version": parameters.VERSION,
                "master_rev": self.master.version,
                "model": parameters.MODEL if scope else MODEL,
                "p2_model": p2.MODEL,
            }
        require(path and path[0] == "runs", "NOT_FOUND", 404)
        if len(path) == 1:
            return {
                "items": [
                    dict(r)
                    for r in db.execute(
                        "SELECT id,json_extract(state,'$.status') AS status,json_extract(state,'$.ms') AS ms FROM runs ORDER BY id"
                    )
                ]
            }
        run = path[1]
        s = self.load(db, run)
        endpoint = path[2] if len(path) > 2 else ""
        if "rms" in s:
            rms.scope_for(db, actor, roles, s["rms"]["scope"])
            require(
                endpoint not in ("yield-screen", "yield-plan", "yield-experiment.xlsx"),
                "FORBIDDEN",
                403,
            )
        ms = int(query.get("as_of", s["ms"]))
        require(0 <= ms <= s["ms"], "FUTURE_DATA")
        require(
            ms == s["ms"]
            or endpoint
            in (
                "results",
                "m23-summary",
                "yield-insights",
                "yield",
                "observations",
                "trace",
                "curves",
                "events",
                "audit",
                "p2",
                "coverage",
                "statistics",
                "study",
                "inline",
            ),
            "NO_HISTORY",
        )
        if endpoint == "trace" or (scope and endpoint in ("journey", "wafer")):
            return research.trace(s, query, ms)
        if not endpoint or endpoint == "clock":
            return visible(s, db, self.master)
        if endpoint == "checkpoints":
            require("ADMIN" in roles, "FORBIDDEN", 403)
            if "id" in query:
                snap, _ = checkpoints.read(db, run, query["id"])
                return visible(snap, db, self.master)
            return {
                "items": [
                    dict(r)
                    for r in db.execute(
                        "SELECT id,ms,watermark,actor,reason FROM checkpoints WHERE run=? ORDER BY ms DESC,rowid DESC",
                        (run,),
                    )
                ]
            }
        if endpoint == "notebook":
            require("ENGR" in roles, "FORBIDDEN", 403)
            return notebook.items(db, run, actor)
        if endpoint in ("journey", "wafer"):
            master = rms.resolve(db, self.master, s)
            if endpoint == "journey":
                return tracking.journey(master, s, query.get("lot"))
            return tracking.wafer(master, db, s, query.get("uid"))
        if endpoint in ("yield-insights", "yield-screen", "yield-plan", "yield-experiment.xlsx"):
            master = rms.resolve(db, self.master, s)
            if endpoint == "yield-screen":
                return improvement.screen(s, master, self.models[s["model"]], query)
            if endpoint == "yield-plan":
                return improvement.plan(s, master, query)
            if endpoint == "yield-experiment.xlsx":
                return improvement.export(db, s, master, self.models[s["model"]], query)
            return improvement.report(db, s, master, query, ms)
        if endpoint == "fab":
            return fab.report(rms.resolve(db, self.master, s), s, query)
        if endpoint == "utilization":
            return utilization.report(rms.resolve(db, self.master, s), s, query)
        if endpoint == "coverage":
            return monitoring.coverage(db, s, query, ms, len(self.master.grid))
        if endpoint == "doe":
            return doe.preview(s, rms.resolve(db, self.master, s), query)
        if endpoint == "inline":
            filters = {k: v for k, v in query.items() if k != "as_of"}
            return inline.report(db, s, rms.resolve(db, self.master, s), filters, ms)
        if endpoint == "study":
            return study.report(db, s, rms.resolve(db, self.master, s), query, ms)
        if endpoint == "statistics":
            return monitoring.statistics(
                db, s, {k: v for k, v in query.items() if k != "as_of"}, ms
            )
        if endpoint == "analyses":
            return monitoring.saved(db, s, query)
        if endpoint == "masters":
            m = rms.resolve(db, self.master, s)
            aliases = (
                rms.aliases(catalog.resolve(db, self.master, s["master_rev"]))
                if "rms" in s and not scope
                else {}
            )
            return {
                "die_spec": s.get("die_spec", 1),
                "spec": DIE_LIMITS[s.get("die_spec", 1)],
                "tools": m.tools,
                "pm_defaults": {
                    k: dict(
                        maintenance.settings(t["group"]),
                        maximum=maintenance.maximum(t["group"]),
                    )
                    for k, t in m.tools.items()
                },
                "inline": inline.CATALOG,
                "templates": self.master.tools,
                "stockers": m.tables["stockers"],
                "flows": m.flows,
                "inspections": sorted(planning.INSPECTIONS),
                "optional": sorted(planning.OPTIONAL | planning.OPTIONAL_SORTS),
                "washes": sorted(planning.WASHES),
                "locked": sorted(planning.LOCKED),
                "rails": catalog.design.RAILS,
                "limits": catalog.design.LIMITS,
                "steps": m.steps,
                "variants": {
                    k: dict(v, effect="물성·시간")
                    if response.bound(v["step"], s.get("response")) and v["effect"] == "시간만"
                    else (v | aliases[k] if k in aliases else v)
                    for k, v in m.variants.items()
                },
                "grid": m.grid,
                "layout": m.layout,
                "cells": m.cells,
                "coordinates": m.coordinates,
                "links": m.links,
                "versions": [dict(r) for r in db.execute("SELECT * FROM catalog")],
            }
        if endpoint == "p2":
            exp = s["experiments"].get(query.get("experiment"))
            require(
                exp
                and exp["status"] == "ISSUED"
                and exp["issued_ms"] <= ms
                and exp["scope"] == "M15"
                and all(s["lots"][key]["snapshot"]["model_rev"] == p2.MODEL for key in exp["lots"]),
                "NOT_FOUND",
                404,
            )
            return p2.compare(db, s, exp, ms)
        if endpoint == "curves":
            result = curve(
                db, run, query["sample"], int(query["index"]), ms, self.models[s["model"]]
            )
            require(result, "NOT_FOUND", 404)
            return result
        offset = int(query.get("after", 0))
        require(offset >= 0)
        limit = int(query.get("limit", 100))
        require(1 <= limit <= 1000)
        if endpoint in ("events", "audit"):
            require(endpoint != "audit" or "ADMIN" in roles, "FORBIDDEN", 403)
            items = [
                dict(r)
                for r in db.execute(
                    f"SELECT * FROM {endpoint} WHERE run=? AND ms<=? AND position>? ORDER BY position LIMIT ?",
                    (run, ms, offset, limit + 1),
                )
            ]
            cursor = items[limit - 1]["position"] if len(items) > limit else None
        else:
            if endpoint in ("observations", "results", "yield", "m23-summary"):
                pubs = [
                    p
                    for p in s["publications"]
                    if p["published_ms"] <= ms
                    and ("experiment" not in query or p2.linked(s, p, query["experiment"], ms))
                    and all(
                        (
                            p[field] == query[field]
                            or (field == "eps" and query[field] in p.get("trial_eps", []))
                        )
                        for field in (
                            "lot",
                            "uid",
                            "step",
                            "tool",
                            "recipe",
                            "eps",
                        )
                        if field in query
                    )
                    and ("sample" not in query or p["id"] == query["sample"])
                ]
                if endpoint == "m23-summary":
                    require(query.keys() <= {"lot", "uid", "experiment", "as_of"})
                    filters = {k: v for k, v in query.items() if k != "as_of"}
                    return electrical.report(db, s, pubs, ms, filters)
                if endpoint == "yield":
                    group = query.get("group_by", "lot")
                    step = query.get("source_step", "M23.01")
                    metric = query.get("metric", "ion_uA")
                    require(
                        group in ("lot", "uid", "tool", "recipe", "eps", "group_id")
                        and step in self.master.steps
                        and metric in analysis.ELECTRICAL
                    )
                    return analysis.yield_report(db, s, pubs, ms, group, step, metric)
                if endpoint == "results":
                    return dict(summary(pubs), items=pubs, as_of_ms=ms)
                items = []
                skip = offset
                for pub in pubs:
                    if skip >= pub["count"]:
                        skip -= pub["count"]
                        continue
                    raw = db.execute(
                        "SELECT data FROM samples WHERE run=? AND id=? AND published<=?",
                        (run, pub["id"], ms),
                    ).fetchone()
                    records = json.loads(raw[0])
                    if pub["model"] == p2.MODEL:
                        records = [p2.revised(s["lots"][pub["lot"]], r, ms) for r in records]
                    items.extend(
                        {**pub, **r} for r in records[skip : skip + limit + 1 - len(items)]
                    )
                    skip = 0
                    if len(items) > limit:
                        break
            elif endpoint in (
                "lots",
                "jobs",
                "experiments",
                "eps",
                "equipment",
                "moves",
                "vehicles",
                "holds",
            ):
                items = list(s[endpoint].values())[offset:]
            else:
                raise Error("NOT_FOUND", 404)
            cursor = offset + limit if len(items) > limit else None
        return {
            "items": items[:limit],
            "counts": min(limit, len(items)),
            "as_of_ms": ms,
            "watermark": s["watermark"],
            "next_cursor": cursor,
        }

    def backup(self, path):
        path = Path(path)
        require(
            not path.exists() and not Path(str(path) + ".sha256").exists(),
            "DEST_EXISTS",
        )
        path.touch(mode=0o600, exist_ok=False)
        with self.connect() as source:
            target = sqlite3.connect(path)
            try:
                source.backup(target)
            finally:
                target.close()
        with path.open("rb") as stream:
            Path(str(path) + ".sha256").write_text(
                hashlib.file_digest(stream, "sha256").hexdigest()
            )


def restore(source, destination):
    source = Path(source)
    require(not Path(destination).exists(), "DEST_EXISTS")
    with source.open("rb") as stream:
        require(
            hashlib.file_digest(stream, "sha256").hexdigest()
            == Path(str(source) + ".sha256").read_text(),
            "BAD_CHECKPOINT",
        )
    db = sqlite3.connect(source.resolve().as_uri() + "?immutable=1", uri=True)
    try:
        require(
            db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            and db.execute("PRAGMA user_version").fetchone()[0] == 1,
            "BAD_CHECKPOINT",
        )
        master = Master()
        for name, raw in db.execute("SELECT * FROM runs"):
            s = json.loads(raw)
            rms.resolve(db, master, s)
            require(
                s["model"] in MODELS
                and db.execute("SELECT COUNT(*) FROM events WHERE run=?", (name,)).fetchone()[0]
                == s["watermark"] - s.get("removed_events", 0)
                and not db.execute(
                    "SELECT 1 FROM samples WHERE run=? AND published>?", (name, s["ms"])
                ).fetchone(),
                "BAD_CHECKPOINT",
            )
        if db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='checkpoints'"
        ).fetchone():
            for name, key in db.execute("SELECT run,id FROM checkpoints"):
                saved, _ = checkpoints.read(db, name, key)
                rms.resolve(db, master, saved)
        Path(destination).touch(mode=0o600, exist_ok=False)
        target = sqlite3.connect(destination)
        try:
            db.backup(target)
        finally:
            target.close()
    finally:
        db.close()
    Store(destination).restart()
