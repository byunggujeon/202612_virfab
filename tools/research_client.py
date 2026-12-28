"""Small HTTP-only example for a provisioned Virtual Fab research workspace."""

import json
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from uuid import uuid4


class Client:
    def __init__(self, url, run, token):
        self.url, self.run, self.token = url.rstrip("/"), run, token

    def call(self, path, body=None):
        request = Request(
            self.url + "/api/" + path,
            headers={"Authorization": "Bearer " + self.token, "Content-Type": "application/json"},
            data=json.dumps(body).encode() if body is not None else None,
        )
        try:
            with urlopen(request, timeout=120) as r:
                return (
                    json.load(r) if r.headers.get_content_type() == "application/json" else r.read()
                )
        except HTTPError as e:
            raise RuntimeError(e.code, json.load(e)) from e

    def get(self, endpoint="", **q):
        return self.call("runs/" + self.run + "/" + endpoint + ("?" + urlencode(q) if q else ""))

    def send(self, op, target, rev, args, **meta):
        path = (
            "recipe-commands"
            if op == "SUBMIT_RECIPE_REVIEW"
            or (op.endswith(("_DRAFT", "_RECIPE")) and op != "ENABLE_RECIPE")
            else "runs/" + self.run + "/commands"
        )
        return self.call(
            path,
            dict(
                id=uuid4().hex,
                op=op,
                target=target,
                expected_rev=rev,
                reason="등록 공정 비교",
                args=args,
                **meta,
            ),
        )

    def library(self, step, **filters):
        """Iterate authorized matches, including compatible releases not yet enabled."""
        q = dict(run=self.run, step=step, **filters)
        while True:
            page = self.call("recipes?" + urlencode(q))
            yield from page["items"]
            if page["next_cursor"] is None:
                return
            q["after"] = page["next_cursor"]

    def condition(self, step, changes, base=None, revise=False):
        schema = self.get("parameter-catalog", step=step)
        args = dict(
            run=self.run, step=step, base=base or schema["por_recipe_id"], overrides=changes
        )
        check = self.call("recipes/validate", args)
        key = check["match"]
        if not key:
            draft = "D-" + uuid4().hex
            result = self.send("CREATE_RECIPE_DRAFT", draft, 0, dict(args, revise=revise))
            v = self.send("VALIDATE_RECIPE_DRAFT", draft, result["new_rev"], {})["recipe"]
            if v["policy"] == "EQ_REVIEW":
                self.send(
                    "SUBMIT_RECIPE_REVIEW", draft, v["rev"], dict(content_hash=v["content_hash"])
                )
                raise RuntimeError("EQ_REVIEW", draft)
            key = self.send(
                "RELEASE_RECIPE", draft, v["rev"], dict(content_hash=v["content_hash"])
            )["recipe"]["id"]
        doc = self.call("recipes/" + key + "?run=" + self.run)
        if not doc["enabled"]:
            self.send(
                "ENABLE_RECIPE",
                self.run,
                self.get("recipes", step=step)["catalog_rev"],
                dict(recipe=key),
            )
        return self.get("recipes/" + key)

    def experiment(self, lot, exp, factors, eco, operator):
        from math import prod

        qty = prod(map(len, factors.values()))
        cfg = dict(
            lot=dict(profile="FULL", qty=qty, prior=False),
            seed=101,
            start=1,
            repeats=1,
            shuffle=True,
            factors=factors,
        )
        plan = self.call("runs/" + self.run + "/doe", cfg)
        rows = [
            dict(row, target=[lot + "-" + uid for uid in row["target"]]) for row in plan["rows"]
        ]
        self.send(
            "APPLY_LOT",
            exp,
            0,
            dict(
                lot=lot,
                slot_rev=0,
                title=exp,
                objective="조건 대조",
                rows=rows,
                create=dict(qty=qty, plan_rev="FULL", carrier="C-" + lot),
            ),
        )
        e = self.get()["experiments"][exp]
        approval = self.send(
            "APPROVE", exp, e["rev"], dict(content_hash=e["hash"], decision="APPROVE")
        )
        eco.send(
            "ISSUE",
            exp,
            approval["new_rev"],
            dict(approval_ids=[e["hash"]], expected_revs=e["lot_revs"]),
        )
        s = operator.get()
        operator.send(
            "RELEASE_LOT", lot, s["lots"][lot]["rev"], dict(plan_rev="FULL", ready_ms=s["ms"])
        )
        s = operator.get()
        operator.send(
            "ADVANCE", self.run, s["rev"], dict(until=s["ms"] + 400000000), epoch=s["epoch"]
        )
        return self.get("m23-summary", lot=lot)


def example(url, run, tokens, lot):
    engineer, eco, operator = [Client(url, run, t) for t in tokens]
    step = "M15.05"
    assert step in engineer.get("masters")["flows"]["FULL"]
    standards = list(engineer.library(step, status="RELEASED"))
    assert any(r["category"] == "POR" for r in standards)
    records = [
        engineer.condition(step, dict(main_s=x, finish_s=y)) for x in (100, 99) for y in (122, 125)
    ]
    result = engineer.experiment(
        lot, lot + "-trial", {step: [r["id"] for r in records]}, eco, operator
    )
    return dict(
        summary=result,
        history=engineer.get("trace", lot=lot, step=step),
        inline=engineer.get("inline", step="M15.08", metric="loss_obs"),
    )


def follow_up(url, run, tokens, lot, original_id, changes):
    """Call after observing the first lot. Use a new lot ID and operator-selected changes."""
    engineer, eco, operator = [Client(url, run, t) for t in tokens]
    previous = engineer.get("recipes/" + original_id)
    if previous["category"] != "EXPERIMENTAL" or not previous["available"]:
        raise ValueError("Select an available experimental revision")
    step = previous["step_id"]
    record = engineer.condition(step, changes, original_id, revise=True)
    if record["id"] == original_id:
        raise ValueError("Both levels are identical")
    return engineer.experiment(
        lot, lot + "-trial", {step: [original_id, record["id"]]}, eco, operator
    )


if __name__ == "__main__":
    import os
    import sys

    print(
        json.dumps(
            example(
                sys.argv[1],
                sys.argv[2],
                [os.environ["FAB_" + k] for k in ("ENGR", "ECO", "OP")],
                sys.argv[3],
            ),
            ensure_ascii=False,
        )
    )
