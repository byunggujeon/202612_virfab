"""Experiment rights, approval evidence and changes to unstarted instructions."""

from . import transport
from .commands import digest, integer, nonempty, require
from .scheduling import schedule


def read_reference(s, exp, samples):
    require(
        isinstance(samples, list) and samples and len(set(samples)) == len(samples),
        "INVALID_TARGET",
    )
    pool = {p["id"]: p for p in s["publications"] if p["published_ms"] <= s["ms"]}
    require(
        all(k in pool and s["lots"][pool[k]["lot"]]["plan_rev"] == exp["scope"] for k in samples),
        "INVALID_TARGET",
    )
    exp.update(
        status="REFERENCED", linked_ms=s["ms"], lots=sorted({pool[k]["lot"] for k in samples})
    )


def valid_recipe(master, step, recipe):
    if hasattr(master,"enabled"):
        return (recipe in master.enabled and recipe not in master.retired
                and master.enabled[recipe]["step_id"] == step and master.schemas[step]["dynamic_recipe_enabled"])
    return (
        recipe == master.steps[step]["recipe"]
        or master.variants.get(recipe, {}).get("step") == step
    )


def bind(s, exp, partners):
    require(isinstance(partners, list) and len(set(partners)) == len(partners), "INVALID_SPLIT")
    rows = {r["lot"]: r for r in exp["rows"]}
    joint = {}
    tools = {k: list(r["tools"]) for k, r in rows.items()}
    for name in partners:
        other = s["experiments"].get(name)
        require(
            other
            and not other.get("lot_scope")
            and other is not exp
            and other["status"] == "SUBMITTED"
            and other["scope"] == exp["scope"]
            and other["patch"] == exp["patch"]
            and other.get("flow") == exp.get("flow")
            and other.get("stops") == exp.get("stops")
            and not any("destination" in r for r in (*exp["rows"], *other["rows"]))
            and set(other["lots"]) <= rows.keys(),
            "WIP_CONFLICT",
            409,
        )
        for row in other["rows"]:
            key = row["lot"]
            first = rows[key]
            require(
                row["target"] == first["target"]
                and row["step"] == first["step"]
                and row.get("recipe") == first.get("recipe")
                and row.get("conditions") == first.get("conditions")
                and (
                    not s["lots"][key]["snapshot"]
                    or not s["lots"][key]["snapshot"].get("prior")
                    or row["group_id"] == first["group_id"]
                ),
                "WIP_CONFLICT",
                409,
            )
            tools[key] = [t for t in tools[key] if t in row["tools"]]
            require(tools[key], "WIP_CONFLICT", 409)
        other.update(status="JOINED", lead=exp["id"], rev=other["rev"] + 1)
        joint[name] = {
            k: other[k]
            for k in ("pi", "rev", "objective", "rows", "criteria", "plan_rev", "split_rev")
        }
    if partners:
        exp.update(joint=joint, common_tools=tools, co_approvals={})


def unbind(s, exp):
    for key in exp.pop("joint", {}):
        other = s["experiments"][key]
        other.pop("lead")
        other.update(status="SUBMITTED", rev=other["rev"] + 1)
    for field in ("common_tools", "co_approvals", "approval", "hash"):
        exp.pop(field, None)


def co_approve(s, exp, args, actor):
    name = args["participant"]
    info = exp.get("joint", {}).get(name)
    require(exp["status"] == "APPROVED" and info and info["pi"] == actor, "MISSING_OWNER", 403)
    require(args["content_hash"] == exp["hash"] and name not in exp["co_approvals"], "CHANGED", 409)
    exp["co_approvals"][name] = {
        "id": digest([exp["hash"], name, actor]),
        "actor": actor,
        "ms": s["ms"],
        "hash": exp["hash"],
    }


def check_joint(s, exp, ids):
    approvals = exp.get("co_approvals", {})
    missing = sorted(exp.get("joint", {}).keys() - approvals.keys())
    require(not missing, "APPROVAL_MISSING", missing=missing)
    expected = [exp["approval"]["id"]]
    for key, info in exp.get("joint", {}).items():
        other = s["experiments"][key]
        require(
            other["status"] == "JOINED"
            and other["lead"] == exp["id"]
            and all(other[k] == v for k, v in info.items())
            and approvals[key]["hash"] == exp["hash"]
            and approvals[key]["actor"] == other["pi"],
            "CHANGED",
            409,
        )
        expected.append(approvals[key]["id"])
    require(isinstance(ids, list) and sorted(ids) == sorted(expected), "APPROVAL_MISSING")


def issue_joint(s, exp, actor):
    for key in exp.get("joint", {}):
        other = s["experiments"][key]
        other.update(
            status="ISSUED",
            rev=other["rev"] + 1,
            issued_ms=s["ms"],
            issuer=actor,
            approval=exp["co_approvals"][key],
            hash=exp["hash"],
        )


def check_tools(s, tools):
    require(
        any(
            s["equipment"][t]["status"] not in ("DOWN", "QUALIFY", "OFFLINE")
            and not s["equipment"][t].get("unavailable")
            for t in tools
        ),
        "QUAL_FAIL",
    )


def check_jobs(s, exp, keys, locked=False):
    require(isinstance(keys, list) and keys and len(keys) == len(set(keys)), "INVALID_TARGET")
    jobs = []
    for key in keys:
        j = s["jobs"].get(key)
        require(j and exp["id"] in j.get("owners", [j["experiment"]]), "INVALID_TARGET")
        require(j["state"] == "PLANNED" and j["start_ms"] is None, "STARTED", 409, job=key)
        require(j.get("lock") == (exp["id"] if locked else None), "LOCKED", 409, job=key)
        require(s["eps"][j["eps"]]["slot_map"] == s["lots"][j["lot"]]["slot_map"], "CHANGED", 409)
        jobs.append(j)
    return jobs


def proposal(engine, j, diff):
    master = engine.master
    require(isinstance(diff, dict) and diff and diff.keys() <= {"recipe", "tools"}, "INVALID_FLOW")
    step = j["step"]
    recipe = diff.get("recipe", j["recipe"])
    tools = diff.get("tools", j["tools"])
    require(
        valid_recipe(master, step, recipe)
        and isinstance(tools, list)
        and tools
        and len(set(tools)) == len(tools)
        and set(tools) <= set(master.steps[step]["choices"].split("|")),
        "INVALID_FLOW",
    )
    require(recipe != j["recipe"] or set(tools) != set(j["tools"]), "NO_CHANGE")
    require(len(j.get("owners", [j["experiment"]])) == 1, "SHARED_RIGHT", 409)
    require(not j.get("arm") or recipe == j["recipe"], "INVALID_SPLIT")
    return {
        "recipe": recipe,
        "params": master.recipe(step, {step: recipe}, engine.s.get("settings"))[1],
        "tools": tools,
    }


def change_hash(c):
    return digest(
        {
            k: c[k]
            for k in (
                "plan",
                "version",
                "kind",
                "affected",
                "before",
                "after",
                "reason",
                "job_revs",
                "slots",
                "actor",
                "allocator",
            )
        }
    )


def lock(s, c, jobs):
    for j in jobs:
        j.update(lock=c["plan"], rev=j["rev"] + 1)
    c.update(
        job_revs={j["id"]: j["rev"] for j in jobs},
        slots={j["lot"]: s["lots"][j["lot"]]["slot_rev"] for j in jobs},
    )


def request(engine, exp, op, a, actor, reason):
    s = engine.s
    require(exp["status"] == "ISSUED" and not exp.get("change"), "PHASE")
    require(exp["pi"] == actor, "FORBIDDEN", 403)
    revise = op == "REVISE"
    keys = a["affected"] if revise else a["jobs"]
    jobs = check_jobs(s, exp, keys)
    c = {
        "plan": exp["id"],
        "version": exp["plan_rev"] + 1,
        "kind": op,
        "affected": keys,
        "actor": actor,
        "ms": s["ms"],
        "reason": a["reason"] if revise else reason,
        "before": {
            j["id"]: {"eps": j["eps"], "recipe": j["recipe"], "tools": j["tools"], "rev": j["rev"]}
            for j in jobs
        },
    }
    if revise:
        require(
            nonempty(a["reason"])
            and isinstance(a["patch"], dict)
            and a["patch"].keys() == set(keys),
            "FIELD",
        )
        c.update(
            status="DRAFT", after={j["id"]: proposal(engine, j, a["patch"][j["id"]]) for j in jobs}
        )
    else:
        impact = {}
        for j in jobs:
            shared = len(j.get("owners", [j["experiment"]])) > 1
            impact[j["id"]] = "DETACH" if shared else "CANCEL"
            if not shared:
                chain = s["lots"][j["lot"]]["jobs"]
                require(
                    all(
                        k in keys and len(s["jobs"][k].get("owners", [exp["id"]])) == 1
                        for k in chain[chain.index(j["id"]) :]
                    ),
                    "DEPENDENCY",
                    409,
                )
        require(a["impact"] == impact, "CHANGED", 409, impact=impact)
        c.update(status="REVIEW", after=impact, allocator=actor)
        lock(s, c, jobs)
        c["hash"] = change_hash(c)
    exp["change"] = c


def replace(s, exp, c, j):
    key = j["id"]
    old = s["eps"][j["eps"]]
    revision = old.get("version", 1) + 1
    eps = f"{exp['id']}/{key}@{revision}"
    require(eps not in s["eps"], "CHANGED", 409)
    values = c["after"][key]
    s["eps"][eps] = dict(
        old,
        **values,
        id=eps,
        issue=exp["id"],
        version=revision,
        previous=j["eps"],
        issued_ms=s["ms"],
        hash=c["hash"],
        owners=[exp["id"]],
    )
    j.update(values, eps=eps, experiment=exp["id"])
    lot = s["lots"][j["lot"]]
    m = s["moves"].get(lot.get("move"))
    if (
        m
        and m["job"] == key
        and not m["manual"]
        and m["dest"] not in j["tools"]
        and m["state"] == "RESERVED"
    ):
        transport.cancel(s, m, c["actor"], c["reason"])


def finish(s, exp, c, jobs, actor, status):
    for j in jobs:
        if j.get("lock") == exp["id"]:
            j.pop("lock")
            j["rev"] += 1
            schedule(s, s["ms"] + 1, 50, "DISPATCH", j["lot"])
    c.update(status=status, closed_ms=s["ms"], closed_by=actor)
    exp.setdefault("history", []).append(exp.pop("change"))


def review(engine, exp, op, a, actor):
    s = engine.s
    c = exp["change"]
    phase = c["status"]
    if op not in ("ALLOCATE", "ISSUE", "RETURN", "CONFIRM_CANCEL"):
        require(actor == exp["pi"], "FORBIDDEN", 403)
    if op in ("CANCEL", "RETURN"):
        require(a.get("scope") == "ALL" if op == "CANCEL" else nonempty(a["feedback"]))
        c["feedback"] = a.get("feedback")
        finish(
            s,
            exp,
            c,
            [] if phase == "DRAFT" else [s["jobs"][k] for k in c["affected"]],
            actor,
            "CANCELLED" if op == "CANCEL" else "RETURNED",
        )
        return
    jobs = check_jobs(s, exp, c["affected"], phase != "DRAFT")
    if phase != "DRAFT":
        require(
            c["job_revs"] == {j["id"]: j["rev"] for j in jobs}
            and all(s["lots"][k]["slot_rev"] == rev for k, rev in c["slots"].items()),
            "CHANGED",
            409,
        )
    if op == "SUBMIT":
        require(
            phase == "DRAFT"
            and a["plan_rev"] == c["version"]
            and a["split_rev"] == exp["split_rev"]
            and all(j["rev"] == c["before"][j["id"]]["rev"] for j in jobs),
            "CHANGED",
            409,
        )
        lock(s, c, jobs)
        c.update(status="SUBMITTED", submitted_ms=s["ms"])
    elif op == "ALLOCATE":
        require(
            phase == "SUBMITTED"
            and a["reservation_rev"] == exp["rev"]
            and a["assignments"] == c["after"],
            "CHANGED",
            409,
        )
        c.update(status="ALLOCATED", allocator=actor)
        c["hash"] = change_hash(c)
    elif op == "APPROVE":
        require(
            phase == "ALLOCATED" and a["decision"] == "APPROVE" and a["content_hash"] == c["hash"],
            "CHANGED",
            409,
        )
        expiry = a.get("valid_until", {})
        require(
            isinstance(expiry, dict)
            and expiry.keys() <= set(c["affected"])
            and all(integer(t, s["ms"] + 1) for t in expiry.values())
        )
        c.update(
            status="APPROVED",
            approval={"id": c["hash"], "actor": actor, "ms": s["ms"], "valid_until": expiry},
        )
    elif op == "ISSUE":
        require(phase == "APPROVED" and a["approval_ids"] == [c["hash"]], "APPROVAL_MISSING")
        require(a["expected_revs"] == c["job_revs"] and change_hash(c) == c["hash"], "CHANGED", 409)
        expired = [k for k, t in c["approval"]["valid_until"].items() if t <= s["ms"]]
        require(not expired, "EXPIRED", 409, jobs=expired)
        for j in jobs:
            require(not s["lots"][j["lot"]]["holds"], "PREREQUISITE")
            check_tools(s, c["after"][j["id"]]["tools"])
        for j in jobs:
            replace(s, exp, c, j)
        exp["plan_rev"] = c["version"]
        finish(s, exp, c, jobs, actor, "ISSUED")
    elif op == "CONFIRM_CANCEL":
        require(
            phase == "REVIEW"
            and a["approvals"] == [c["hash"]]
            and a["job_revs"] == c["job_revs"]
            and change_hash(c) == c["hash"],
            "CHANGED",
            409,
        )
        for j in jobs:
            owners = j.get("owners", [j["experiment"]])
            remaining = [name for name in owners if name != exp["id"]]
            require(
                c["after"][j["id"]] == ("DETACH" if remaining else "CANCEL"), "SHARED_RIGHT", 409
            )
            j["owners"] = remaining
            if remaining:
                j["experiment"] = remaining[0]
            else:
                j.update(state="CANCELLED", reason=c["reason"])
                lot = s["lots"][j["lot"]]
                m = s["moves"].get(lot.get("move"))
                if m and m["job"] == j["id"] and not m["manual"] and m["state"] == "RESERVED":
                    transport.cancel(s, m, actor, c["reason"])
        exp.update(execution="PARTIAL_END", plan_rev=c["version"])
        finish(s, exp, c, jobs, actor, "CONFIRMED")
    else:
        require(False, "PHASE")
