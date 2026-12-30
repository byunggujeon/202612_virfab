"""Common revision library, command journal and run-local exact bindings."""

import json
import secrets
from copy import copy
from datetime import UTC, datetime
from functools import lru_cache

from . import catalog
from . import parameters as p
from .commands import Error, digest, identifier, integer, nonempty, require
from .data import encode

SCHEMA = """
CREATE TABLE IF NOT EXISTS research_profiles(actor TEXT PRIMARY KEY, scope TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS recipe_assets(scope TEXT,id TEXT, family TEXT, step TEXT, condition_hash TEXT,
 status TEXT, body TEXT,PRIMARY KEY(scope,id));
CREATE UNIQUE INDEX IF NOT EXISTS unique_released ON recipe_assets(scope,condition_hash)
 WHERE status='RELEASED';
CREATE INDEX IF NOT EXISTS asset_step ON recipe_assets(scope,step,status);
CREATE TABLE IF NOT EXISTS recipe_events(seq INTEGER PRIMARY KEY,scope TEXT,id TEXT,actor TEXT,op TEXT,
 stamp TEXT,reason TEXT,body TEXT);
CREATE INDEX IF NOT EXISTS asset_events ON recipe_events(scope,id);
CREATE TABLE IF NOT EXISTS recipe_commands(scope TEXT,actor TEXT,id TEXT,hash TEXT,status INTEGER,
 reply TEXT,PRIMARY KEY(scope,actor,id));
"""
OPS = {
    "SUBMIT_RECIPE_REVIEW",
    "CREATE_RECIPE_DRAFT",
    "UPDATE_RECIPE_DRAFT",
    "VALIDATE_RECIPE_DRAFT",
    "RELEASE_RECIPE",
    "RETIRE_RECIPE",
    "DELETE_RECIPE",
}
EQ_OPS = {"RETIRE_RECIPE", "RELEASE_RECIPE", "DELETE_RECIPE"}
STANDARDS = lru_cache(maxsize=8)(p.standards)


@lru_cache(maxsize=8)
def legacy_links(master):
    return p.legacy_links(master, *STANDARDS(master))


@lru_cache(maxsize=8)
def aliases(master):
    # Display metadata only. Keep legacy IDs out of signed contents and research responses.
    index = {}
    for key, target in legacy_links(master).items():
        if target is None:
            continue
        group = index.setdefault(target, {"legacy_ids": [], "alternative": False})
        group["legacy_ids"].append(key)
        v = master.variants.get(key)
        if v and p.classify(v) in ("DERIVED_TARGET", "EFFECT_PRESET"):
            group["alternative"] = True
    return index


@lru_cache(maxsize=16)
def baseline(master, extended=True):
    library = STANDARDS(master)[1] if extended else p.standards(master, extended=False)[1]
    return digest([r["content_hash"] for r in library.values()])


def policy(scope):
    return "EQ_REVIEW" if scope.startswith("REVIEW_") else "EXPERIMENTAL_AUTO"


def library_rev(db, scope):
    return db.execute(
        "SELECT COUNT(*) FROM recipe_events WHERE scope=? AND op IN ('RELEASE_RECIPE','RETIRE_RECIPE','DELETE_RECIPE') AND instr(id,'@')>0",
        (scope,),
    ).fetchone()[0]


def profile(db, actor):
    row = db.execute("SELECT scope FROM research_profiles WHERE actor=?", (actor,)).fetchone()
    return row[0] if row else None


def scope_for(db, actor, roles, selected=None):
    fixed = profile(db, actor)
    scope = selected if selected is not None else fixed or "SHARED"
    require(
        identifier(scope)
        and scope != "STANDARD"
        and (scope == fixed if fixed else scope == "SHARED" or "ADMIN" in roles),
        "FORBIDDEN",
        403,
    )
    return scope


def load(db, scope, key):
    require(identifier(key))
    row = db.execute(
        "SELECT body FROM recipe_assets WHERE scope=? AND id=?", (scope, key)
    ).fetchone()
    require(row, "NOT_FOUND", 404)
    return json.loads(row[0])


def compatible(sc, r):
    require(
        all(
            sc[k] == r[k]
            for k in (
                "master_rev",
                "model",
                "step_id",
                "device_id",
                "recipe_schema_version",
                "schema_hash",
                "supported_tools",
                "capability_ref",
            )
        )
        and sc["supported_tools"] != [""],
        "RECIPE_INCOMPATIBLE",
    )
    values = p.normalize(sc, p.nominal(sc), r["effective_parameters"])
    require(
        p.record(sc, values, r["id"], r["category"])["condition_hash"] == r["condition_hash"],
        "RECIPE_INCOMPATIBLE",
    )
    require(
        digest(
            {
                k: v
                for k, v in r.items()
                if k not in ("status", "rev", "content_hash", "retired_by", "retired_at")
            }
        )
        == r["content_hash"],
        "DRAFT_CHANGED",
        409,
    )


def setup(m, s, scope):
    s["rms"] = dict(
        model=p.MODEL,
        schema=p.VERSION,
        scope=scope,
        rev=1,
        baseline=baseline(m),
        bindings={},
    )


def resolve(db, base, s):
    m = catalog.resolve(db, base, s["master_rev"])
    if "rms" not in s:
        return m
    b = s["rms"]
    schemas, library = STANDARDS(m)
    require(
        b["schema"] == p.VERSION
        and b["model"] == p.MODEL
        # The original catalog is an immutable subset of the extended one.
        and (b["baseline"] == baseline(m) or b["baseline"] == baseline(m, False)),
        "VERSION",
        409,
    )
    out = copy(m)
    out.steps = {k: dict(t, recipe=schemas[k]["por_recipe_id"]) for k, t in m.steps.items()}
    out.schemas = schemas
    out.enabled = dict(library)
    out.retired = set()
    for key, binding in b["bindings"].items():
        row = load(db, b["scope"], key)
        r = binding["snapshot"]
        require(
            row["content_hash"] == r["content_hash"]
            and r["id"] == key
            and row["status"] in ("RELEASED", "RETIRED", "DELETED"),
            "RECIPE_INCOMPATIBLE",
        )
        compatible(schemas[r["step_id"]], r)
        out.enabled[key] = r
        if row["status"] != "RELEASED":
            out.retired.add(key)
    out.variants = {}
    for key, r in out.enabled.items():
        if r["category"] == "POR" or key in out.retired:
            continue
        label = ", ".join(f"{k}={v}" for k, v in r["diff"].items())
        out.variants[key] = dict(
            id=key,
            step=r["step_id"],
            base=r["por_recipe_id"],
            label=r["name"],
            override=label,
            unit="",
            profile=r["name"],
            nominal="POR",
            options=[],
            effect="제어 설정",
            condition_hash=r["condition_hash"],
            effective_parameters=r["effective_parameters"],
        )
    return out


def enable(db, m, s, cmd, actor):
    require("rms" in s, "RECIPE_INCOMPATIBLE")
    b = s["rms"]
    key = cmd["args"]["recipe"]
    require(cmd["target"] == s["id"] and cmd["expected_rev"] == b["rev"], "STALE", 409)
    r = load(db, b["scope"], key)
    require(r["status"] not in ("RETIRED", "DELETED"), "RECIPE_RETIRED", 409)
    require(r["status"] == "RELEASED", "RECIPE_NOT_RELEASED", 409)
    require(key not in m.enabled, "EXISTS", 409)
    compatible(m.schemas[r["step_id"]], r)
    b["rev"] += 1
    b["bindings"][key] = dict(snapshot=r, actor=actor, ms=s["ms"], catalog_rev=b["rev"])
    event(
        db,
        b["scope"],
        key,
        actor,
        cmd,
        dict(run=s["id"], ms=s["ms"], rev=b["rev"], content_hash=r["content_hash"]),
    )
    return b


def snapshot(m, s):
    if "rms" not in s:
        return
    for group in ("jobs", "eps"):
        for item in s[group].values():
            if "recipe" not in item:
                continue
            r = m.enabled[item["recipe"]]
            require(
                item.get("params") == r["effective_parameters"]
                and item.get("step", r["step_id"]) == r["step_id"],
                "RECIPE_INCOMPATIBLE",
            )
            item.update(
                condition_hash=r["condition_hash"],
                content_hash=r["content_hash"],
                por_recipe_id=r["por_recipe_id"],
            )


def event(db, scope, key, actor, cmd, r):
    db.execute(
        "INSERT INTO recipe_events VALUES(NULL,?,?,?,?,?,?,?)",
        (scope, key, actor, cmd["op"], datetime.now(UTC).isoformat(), cmd["reason"], encode(r)),
    )


def save(db, actor, cmd, r):
    db.execute(
        "INSERT INTO recipe_assets VALUES(?,?,?,?,?,?,?) ON CONFLICT(scope,id) DO UPDATE SET status=excluded.status,condition_hash=excluded.condition_hash,body=excluded.body",
        (
            r["scope"],
            r["id"],
            r["family"],
            r["step_id"],
            r["condition_hash"],
            r["status"],
            encode(r),
        ),
    )
    event(db, r["scope"], r["id"], actor, cmd, r)
    return r


def context(db, base, scope, q):
    if "run" in q:
        require(identifier(q["run"]), "FIELD")
        row = db.execute("SELECT state FROM runs WHERE id=?", (q["run"],)).fetchone()
        require(row, "NOT_FOUND", 404)
        s = json.loads(row[0])
        require("rms" in s and s["rms"]["scope"] == scope, "NOT_FOUND", 404)
        version = s["master_rev"]
    else:
        s = None
        version = q.get("master_rev", base.version)
        require(isinstance(version, str), "FIELD")
    require(
        q.get("master_rev", version) == version
        and q.get("device_id", p.DEVICE) == p.DEVICE
        and q.get("model", p.MODEL) == p.MODEL
        and q.get("recipe_schema_version", p.VERSION) == p.VERSION,
        "RECIPE_INCOMPATIBLE",
    )
    m = catalog.resolve(db, base, version)
    return m, s


def preview(db, m, scope, q):
    schemas, lib = STANDARDS(m)
    require(
        set(q)
        <= {
            "run",
            "scope",
            "master_rev",
            "device_id",
            "model",
            "recipe_schema_version",
            "base",
            "step",
            "overrides",
            "name",
            "revise",
        }
        and identifier(q.get("base")),
        "FIELD",
    )
    base = lib.get(q["base"]) or load(db, scope, q["base"])
    require(base["status"] == "RELEASED", "RECIPE_NOT_RELEASED", 409)
    sc = schemas.get(q.get("step", base["step_id"]))
    require(
        sc and base["step_id"] == sc["step_id"] and base["master_rev"] == m.version,
        "RECIPE_INCOMPATIBLE",
    )
    values = p.normalize(sc, base["effective_parameters"], q.get("overrides", {}))
    result = p.record(sc, values, "preview@1", "EXPERIMENTAL", base["id"])
    found = next(
        (r["id"] for r in lib.values() if r["condition_hash"] == result["condition_hash"]), None
    )
    row = db.execute(
        "SELECT id FROM recipe_assets WHERE scope=? AND status='RELEASED' AND condition_hash=?",
        (scope, result["condition_hash"]),
    ).fetchone()
    return result | {"match": found or (row[0] if row else None)}, base


def can_delete(doc, actor, roles):
    if doc["category"] != "EXPERIMENTAL":
        return False
    owner = "ENGR" in roles and doc["author"] == actor
    if doc["status"] in ("DRAFT", "VALIDATED", "IN_REVIEW"):
        return owner
    return doc["status"] in ("RELEASED", "RETIRED") and (owner or "EQ" in roles)


def change(db, base, scope, cmd, actor, roles):
    op = cmd["op"]
    key = cmd["target"]
    a = cmd["args"]
    rev = cmd["expected_rev"]
    now = datetime.now(UTC).isoformat()
    if op == "CREATE_RECIPE_DRAFT":
        require(
            rev == 0
            and identifier(key)
            and "@" not in key
            and len(key) <= 72
            and not key.startswith(("P-", "S-", "X-")),
            "FIELD",
        )
        require(
            not db.execute(
                "SELECT 1 FROM recipe_assets WHERE scope=? AND id=?", (scope, key)
            ).fetchone(),
            "EXISTS",
            409,
        )
        m, _ = context(db, base, scope, a)
        doc, parent = preview(db, m, scope, a)
        require(type(a.get("revise", False)) is bool)
        family = "X-" + secrets.token_hex(10)
        previous = None
        if a.get("revise"):
            require(parent["category"] == "EXPERIMENTAL", "FORBIDDEN", 403)
            family = parent["family"]
            previous = parent["id"]
        name = a.get("name", key)
        require(nonempty(name) and len(name) <= 80)
        doc.update(
            id=key,
            scope=scope,
            policy=policy(scope),
            author=actor,
            family=family,
            revision=parent["revision"] + 1 if previous else 1,
            supersedes=previous,
            created_at=now,
            name=name,
        )
    else:
        require(
            set(a)
            <= (
                {"overrides", "scope", "name"}
                if op == "UPDATE_RECIPE_DRAFT"
                else {"scope", "content_hash"}
            ),
            "FIELD",
        )
        if op == "DELETE_RECIPE":
            require(set(a) <= {"scope"}, "FIELD")
            require(not key.startswith(("P-", "S-")), "FORBIDDEN", 403)
        doc = load(db, scope, key)
        require(doc["rev"] == rev, "STALE", 409)
        if op == "DELETE_RECIPE":
            require(can_delete(doc, actor, roles), "FORBIDDEN", 403)
            # Runs and checkpoints still reference the immutable published snapshot.
            doc.update(status="DELETED", rev=rev + 1, deleted_by=actor, deleted_at=now)
            return save(db, actor, cmd, doc)
        if op == "RETIRE_RECIPE":
            require(
                doc["status"] == "RELEASED" and (doc["author"] == actor or "EQ" in roles),
                "FORBIDDEN",
                403,
            )
            doc.update(rev=rev + 1, status="RETIRED", retired_by=actor, retired_at=now)
            return save(db, actor, cmd, doc)
        review = doc["policy"] == "EQ_REVIEW"
        reviewing = op == "RELEASE_RECIPE" and review
        if reviewing:
            require("EQ" in roles and actor != doc["author"], "FORBIDDEN", 403)
        else:
            require(
                "ENGR" in roles
                and doc["status"] in ("DRAFT", "VALIDATED", "IN_REVIEW")
                and doc["author"] == actor,
                "FORBIDDEN",
                403,
            )
        m = catalog.resolve(db, base, doc["master_rev"])
        q = dict(base=doc["base"], overrides=doc["effective_parameters"])
        if op == "UPDATE_RECIPE_DRAFT":
            require(isinstance(a.get("overrides", {}), dict))
            q["overrides"] = q["overrides"] | a.get("overrides", {})
            if "name" in a:
                require(nonempty(a["name"]) and len(a["name"]) <= 80)
                doc["name"] = a["name"]
        result, parent = preview(db, m, scope, q)
        for k in ("effective_parameters", "condition_hash", "diff", "match"):
            doc[k] = result[k]
        require(result["schema_hash"] == doc["schema_hash"], "SCHEMA_CHANGED", 409)
        if op in ("RELEASE_RECIPE", "SUBMIT_RECIPE_REVIEW"):
            require(
                doc["status"] == ("IN_REVIEW" if reviewing else "VALIDATED")
                and a.get("content_hash") == doc["content_hash"],
                "DRAFT_CHANGED",
                409,
            )
            if op == "SUBMIT_RECIPE_REVIEW":
                require(review, "FIELD")
                doc.update(status="IN_REVIEW", rev=rev + 1)
                return save(db, actor, cmd, doc)
            require(not doc["match"], "DUPLICATE_CONDITION", 409, existing=doc["match"])
            ident = f"{doc['family']}@{doc['revision']}"
            require(
                not db.execute(
                    "SELECT 1 FROM recipe_assets WHERE scope=? AND id=?", (scope, ident)
                ).fetchone(),
                "STALE",
                409,
            )
            release = {
                k: v for k, v in doc.items() if k not in ("status", "match", "rev", "content_hash")
            }
            release.update(
                id=ident,
                draft=key,
                validated_hash=doc["content_hash"],
                released_by=actor,
                released_at=now,
                review_reason=cmd["reason"] if review else None,
            )
            release.update(rev=1, status="RELEASED", content_hash=digest(release))
            doc.update(status="ARCHIVED", rev=rev + 1, released_id=ident)
            save(db, actor, cmd, doc)
            return save(db, actor, cmd, release)
    doc.pop("validated_at", None)
    doc.update(rev=rev + 1, status="DRAFT", reason=cmd["reason"], updated_at=now)
    doc["content_hash"] = digest(
        {
            k: v
            for k, v in doc.items()
            if k not in ("match", "content_hash", "status", "rev", "updated_at", "reason")
        }
    )
    if op == "VALIDATE_RECIPE_DRAFT":
        doc.update(status="VALIDATED", validated_at=now)
    return save(db, actor, cmd, doc)


def command(db, base, actor, roles, cmd):
    require(
        "ENGR" in roles or ("EQ" in roles and cmd.get("op") in EQ_OPS),
        "FORBIDDEN",
        403,
    )
    require(
        set(cmd) == {"id", "op", "target", "expected_rev", "args", "reason"}
        and all(identifier(cmd[k]) for k in ("id", "op", "target"))
        and cmd["op"] in OPS
        and integer(cmd["expected_rev"])
        and isinstance(cmd["args"], dict)
        and nonempty(cmd["reason"])
        and len(cmd["reason"]) <= 500
    )
    scope = scope_for(db, actor, roles, cmd["args"].get("scope"))
    fingerprint = digest(cmd)
    prior = db.execute(
        "SELECT hash,status,reply FROM recipe_commands WHERE scope=? AND actor=? AND id=?",
        (scope, actor, cmd["id"]),
    ).fetchone()
    if prior:
        require(prior[0] == fingerprint, "KEY_CONFLICT", 409)
        return prior[1], json.loads(prior[2])
    db.execute("SAVEPOINT recipe")
    try:
        r = change(db, base, scope, cmd, actor, roles)
        status, reply = (
            200,
            dict(
                ok=True,
                code="OK",
                command_id=cmd["id"],
                new_rev=r["rev"],
                library_rev=library_rev(db, scope),
                recipe=r,
            ),
        )
    except Error as err:
        db.execute("ROLLBACK TO recipe")
        status, reply = err.status, err.body
    db.execute(
        "INSERT INTO recipe_commands VALUES(?,?,?,?,?,?)",
        (scope, actor, cmd["id"], fingerprint, status, encode(reply)),
    )
    return status, reply


def listing(db, base, actor, roles, path, q):
    scope = scope_for(db, actor, roles, q.get("scope"))
    if q.get("model") in ("F08", "LINKED@1", "LINKED@2"):
        require(
            not profile(db, actor) and path[0] == "recipes" and not q.get("run"), "FORBIDDEN", 403
        )
        master = catalog.resolve(db, base, q.get("master_rev", base.version))
        links = legacy_links(master)
        rows = []
        for key, v in list(master.recipes.items()) + list(master.variants.items()):
            step = v.get("step")
            if step not in master.steps:
                step = next((k for k, t in master.steps.items() if t["recipe"] == key), None)
            if not step:
                continue
            if len(path) == 1 and q.get("step", step) != step:
                continue
            rows.append(
                dict(
                    id=key,
                    step_id=step,
                    category="LEGACY",
                    classification=p.classify(v) if key in master.variants else "POR",
                    parametric_id=links[key],
                    model=q["model"],
                    status="RELEASED",
                    family=key.split("@")[0],
                    effective_parameters=master.recipe(step, {step: key})[1],
                    setting=v,
                    master_rev=master.version,
                )
            )
        if len(path) == 2:
            r = next((x for x in rows if x["id"] == path[1]), None)
            require(r, "NOT_FOUND", 404)
            return r
        return page(rows, q)
    m, s = context(db, base, scope, q)
    schemas, lib = STANDARDS(m)
    if path[0] in ("recipe-schemas", "parameter-catalog"):
        if "step" in q:
            require(q["step"] in schemas, "UNKNOWN_STEP")
            return schemas[q["step"]]
        return dict(items=list(schemas.values()), model=p.MODEL)
    if path == ["recipes", "validate"]:
        result, _ = preview(db, m, scope, q)
        return {
            k: result[k]
            for k in (
                "effective_parameters",
                "condition_hash",
                "schema_hash",
                "diff",
                "match",
                "step_id",
                "base",
            )
        } | {"valid": True}
    bound = path[0] == "bindings"
    bindings = s["rms"]["bindings"] if s else {}
    names = {} if profile(db, actor) else aliases(m)

    def readable(r):
        return (
            r["status"] in ("RELEASED", "RETIRED")
            or (r["status"] == "DELETED" and "draft" in r)
            or r["author"] == actor
            or ("EQ" in roles and r["status"] == "IN_REVIEW")
        )

    def decorate(r):
        enabled = r["id"] in lib or r["id"] in bindings
        require(not bound or enabled, "RECIPE_NOT_ENABLED", 409)
        require(readable(r), "NOT_FOUND", 404)
        return (
            r
            | names.get(r["id"], {})
            | dict(
                enabled=enabled if s else None,
                available=enabled and r["status"] == "RELEASED",
                process_type=schemas[r["step_id"]]["process_type"],
            )
        )

    if len(path) == 2:
        key = path[1]
        r = lib.get(key) or load(db, scope, key)
        require(r["master_rev"] == m.version, "RECIPE_INCOMPATIBLE")
        details = decorate(r)
        details["can_delete"] = can_delete(r, actor, roles)
        if key in bindings:
            details["binding"] = bindings[key]
        details["history"] = [
            dict(row)
            for row in db.execute(
                "SELECT actor,stamp,op,reason FROM recipe_events WHERE scope=? AND id IN (?,?) ORDER BY seq DESC LIMIT 100",
                (scope, key, r.get("draft", key)),
            )
        ]
        if s:
            details["usage"] = [
                dict(job=j["id"], lot=j["lot"], step=j["step"], state=j["state"])
                for j in s["jobs"].values()
                if j["recipe"] == key
            ][:100]
        return details
    if len(path) == 3:
        require(path[2] == "revisions", "NOT_FOUND", 404)
        q = dict(q, family=path[1])

    def candidates():
        for r in lib.values():
            yield decorate(r)
        sql = "SELECT body FROM recipe_assets WHERE scope=? AND json_extract(body,'$.master_rev')=?"
        params = [scope, m.version]
        if "step" in q:
            sql += " AND step=?"
            params.append(q["step"])
        for row in db.execute(sql + " ORDER BY id", params):
            r = json.loads(row[0])
            if r["status"] in ("ARCHIVED", "DELETED") and "status" not in q:
                continue
            if not readable(r):
                continue
            if not bound or r["id"] in bindings:
                yield decorate(r)

    return page(candidates(), q) | dict(
        library_rev=library_rev(db, scope),
        policy=policy(scope),
        catalog_rev=s["rms"]["rev"] if s else None,
    )


def page(rows, q):
    start = int(q.get("after", q.get("cursor", 0)))
    limit = int(q.get("limit", 50))
    require(start >= 0 and 1 <= limit <= 200)
    items = []
    n = 0
    for r in rows:
        if any(
            str(r.get(k)) != str(q[k])
            for k in ("category", "status", "family", "process_type", "condition_hash", "revision")
            if k in q
        ):
            continue
        if q.get("step", r["step_id"]) != r["step_id"]:
            continue
        search = [r["id"], r.get("name", ""), *r.get("legacy_ids", ())]
        if r["category"] == "LEGACY":
            v = r["setting"]
            search.extend([v.get("label", "POR"), v.get("override", ""), r["parametric_id"] or ""])
        if q.get("q", "").lower() not in " ".join(search).lower():
            continue
        if n >= start:
            items.append(r)
        n += 1
        if len(items) > limit:
            break
    return dict(items=items[:limit], next_cursor=start + limit if len(items) > limit else None)
