"""Immutable master revisions for newly created runs."""

import copy
import json
from functools import lru_cache

from . import design
from .commands import digest, identifier, require


def extend(base, changes):
    require(isinstance(changes, list) and changes, "INVALID_MASTER")
    master = copy.deepcopy(base)
    for row in changes:
        require(isinstance(row, dict) and identifier(row.get("id")), "INVALID_MASTER")
        key = row["id"]
        if row.get("kind") == "CELL":
            require(
                set(row) == {"kind", "id", "template", "analyzer", "card", "qualified"}
                and type(row["qualified"]) is bool,
                "INVALID_MASTER",
            )
            template = row["template"]
            resources = [key, row["analyzer"], row["card"]]
            require(
                template in master.cells
                and master.tools[template]["group"] == "ETEST"
                and all(identifier(k) for k in resources)
                and len(set(resources)) == 3
                and not design.reserved(master).intersection(resources),
                "INVALID_MASTER",
            )
            master.tools[key] = dict(master.tools[template], id=key)
            master.cells[key] = resources
            master.coordinates[key] = master.coordinates[template]
            master.links[key] = list(master.links[template])
            for node, distance, policy in master.links[key]:
                master.links[node].append((key, distance, policy))
            if row["qualified"]:
                for visit in master.steps.values():
                    if visit["group"] == "ETEST":
                        visit["choices"] = "|".join(filter(None, (visit["choices"], key)))
            else:
                master.tools[key]["exclusion"] = "UNQUALIFIED"
        elif row.get("kind") == "RECIPE":
            design.recipe(master, row)
        elif row.get("kind") == "FLOW":
            design.flow(master, row)
        else:
            require("kind" in row, "INVALID_MASTER")
            design.place(master, base, row)
    design.check_network(master)
    master.paths.clear()
    master.version = digest([base.version, changes])
    return master


@lru_cache(maxsize=8)
def _published(base, changes):
    # Only route memoization is mutable. Keep the publication lookup and hash check in resolve.
    return extend(base, json.loads(changes))


def resolve(db, base, revision):
    if revision == base.version:
        return base
    row = db.execute(
        "SELECT changes FROM catalog WHERE version=? AND published=1", (revision,)
    ).fetchone()
    require(row, "INVALID_MASTER")
    result = _published(base, row[0])
    require(result.version == revision, "VERSION", 409)
    return result


def edit(engine, base, cmd, actor):
    db = engine.db
    name, args = cmd["target"], cmd["args"]
    existing = db.execute("SELECT * FROM catalog WHERE id=?", (name,)).fetchone()
    if cmd["op"] == "EDIT_MASTER":
        require(not existing and cmd["expected_rev"] == 0, "STALE", 409)
        require(args["base_rev"] == engine.master.version, "VERSION", 409)
        parent = db.execute(
            "SELECT changes FROM catalog WHERE version=?", (args["base_rev"],)
        ).fetchone()
        require(isinstance(args["change_set"], list) and args["change_set"], "INVALID_MASTER")
        changes = (json.loads(parent[0]) if parent else []) + args["change_set"]
        version = extend(base, changes).version
        require(
            not db.execute("SELECT 1 FROM catalog WHERE version=?", (version,)).fetchone(),
            "EXISTS",
            409,
        )
        db.execute(
            "INSERT INTO catalog VALUES(?,?,?,?,0,NULL)",
            (name, version, json.dumps(changes), actor),
        )
        return {"rev": 1, "master_rev": version}
    require(existing and not existing["published"] and cmd["expected_rev"] == 1, "STALE", 409)
    require(
        args["review_ids"] == [existing["version"]] and args["effective_ms"] == 0, "INVALID_MASTER"
    )
    db.execute("UPDATE catalog SET published=1,approver=? WHERE id=?", (actor, name))
    return {"rev": 2, "master_rev": existing["version"]}
