"""Isolated end to end acceptance, real HTTP and role-specific tokens."""

import json
import tempfile
import threading
from contextlib import contextmanager
from pathlib import Path

from main import Handler, ThreadingHTTPServer
from tools.research_client import Client, example
from virfab.store import Store


@contextmanager
def service():
    with tempfile.TemporaryDirectory() as d:
        store = Store(Path(d) / "accept.db")
        admin = store.account("operator", ["ADMIN", "OP", "ECO", "ENGR"])
        tokens = [store.account(k, [k], "SHARED") for k in ("ENGR", "ECO", "OP")]
        other = store.account("outside", ["ENGR"], "EVALUATION")
        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            server.store = store
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            url = f"http://127.0.0.1:{server.server_port}"
            try:
                for run in ("A", "B", "Private"):
                    cfg = dict(
                        master_rev=store.master.version,
                        mode="DYNAMIC",
                        seed=101,
                        response="PARAMETRIC@1",
                        scope="EVALUATION" if run == "Private" else "SHARED",
                    )
                    Client(url, run, admin).call(
                        "runs",
                        dict(
                            id="create",
                            op="CREATE_RUN",
                            target=run,
                            expected_rev=0,
                            reason="RMS test",
                            args=cfg,
                        ),
                    )
                yield url, tokens, admin, other
            finally:
                server.shutdown()
                thread.join()


def blocked(client, path, body=None):
    try:
        client.call(path, body)
    except RuntimeError as e:
        assert e.args[0] in (403, 404), e
        return
    raise AssertionError(path)


def public(obj):
    blob = json.dumps(obj)
    for k in (
        "seed",
        "settings",
        "offset_pct",
        "queue",
        "physical",
        "diagnosis",
        "candidates",
        "tool_effect",
        "next_ms",
        "realism",
        "wafer_offsets",
        "anchor_ns",
    ):
        assert '"' + k + '":' not in blob, k


def test():
    with service() as (url, tokens, admin, other):
        first = example(url, "A", tokens, "First")
        a, eco, op = [Client(url, "A", t) for t in tokens]
        b, eco2, op2 = [Client(url, "B", t) for t in tokens]
        step = "M15.05"
        assert len(first["summary"]["wafers"]) == 4
        assert len(first["inline"]["rows"]) == 4
        jobs = first["history"]["items"]
        assert len({j["condition_hash"] for j in jobs}) == 4
        for row in first["inline"]["rows"]:
            j = next(j for j in jobs if j["uid"] == row["uid"])
            assert row["source_condition_hash"] == j["condition_hash"]
            assert row["source_effective_parameters"] == j["params"]
        assert len({r["mean"] for r in first["inline"]["rows"]}) > 1
        public(first)
        values = dict(main_s=99, finish_s=125)
        original = a.condition(step, values)
        before = a.get("eps")
        assert before
        public(original)
        public(a.get("parameter-catalog", step=step))
        public(a.call("recipes/validate", dict(run="A", base=original["id"], overrides={})))
        assert not b.call("recipes/" + original["id"] + "?run=B")["enabled"]
        revised = a.condition(step, dict(finish_s=127), original["id"], True)
        assert revised["revision"] == 2 and revised["family"] == original["family"]
        assert before == a.get("eps")
        later = a.experiment("Second", "Next", {step: [original["id"], revised["id"]]}, eco, op)
        assert len(later["wafers"]) == 2
        again = b.condition(step, values)
        assert again["id"] == original["id"] and again["content_hash"] == original["content_hash"]
        repeat = b.experiment(
            "Repeat", "Other", {step: [original["por_recipe_id"], again["id"]]}, eco2, op2
        )
        assert repeat["lots"][0]["valid"] == 1242
        assert any(
            j["condition_hash"] == original["condition_hash"]
            for j in b.get("trace", step=step)["items"]
        )
        assert "First" not in b.get()["lots"]
        for path in (
            "",
            "masters",
            "jobs",
            "eps",
            "experiments",
            "results",
            "observations",
            "inline?step=M15.08&metric=loss_obs",
            "statistics",
            "yield?group_by=recipe&source_step=M15.05",
            "m23-summary",
            "trace",
            "wafer?uid=First-W01",
        ):
            public(a.call("runs/A/" + path))
        for path in ("yield-screen", "yield-plan", "yield-experiment.xlsx"):
            blocked(a, "runs/A/" + path, {})
        for path in (
            "yield-insights",
            "study",
            "checkpoints",
            "analyses",
            "audit",
            "events",
            "yield-insights.xlsx",
            "study.csv",
            "curves",
        ):
            blocked(a, "runs/A/" + path)
        blocked(a, "compare", {})
        blocked(a, "runs/Private")
        outsider = Client(url, "Private", other)
        blocked(outsider, "recipes/" + original["id"])
        blocked(outsider, "runs/A/recipes")
        assert [i["id"] for i in outsider.call("runs")["items"]] == ["Private"]
        pub = next(r for r in a.get()["publications"] if r["step"] == "M23.01")
        assert not a.get("observations", sample=pub["id"], as_of=pub["published_ms"] - 1)["items"]
        assert a.get("observations", sample=pub["id"], as_of=pub["published_ms"])["items"]
        assert b"condition_hash" in a.call("runs/A/export.csv?sample=" + pub["id"])
        csv = a.call("runs/A/inline.csv", dict(step="M15.08", metric="loss_obs"))
        assert b"source_effective_parameters" in csv and b"offset_pct" not in csv
        assert a.call("runs/A/m23-summary.xlsx").startswith(b"PK")
        a.send("RETIRE_RECIPE", original["id"], 1, {})
        assert not b.get("recipes/" + again["id"])["available"]
        assert (
            b.get("recipes/" + again["id"])["binding"]["snapshot"]["effective_parameters"]
            == original["effective_parameters"]
        )
        assert len(a.get("trace", step=step)["items"]) == 6
        print(
            json.dumps(
                dict(
                    first=jobs,
                    second=later["lots"],
                    repeat=repeat["lots"],
                    status="PASS",
                    reused=again["id"],
                    revision=revised["id"],
                    original_eps=list(before),
                    run_b_trace=b.get("trace", step=step)["items"],
                    run_a_trace=a.get("trace", lot="Second", step=step)["items"],
                ),
                ensure_ascii=False,
            )
        )


if __name__ == "__main__":
    test()
