"""Exact revision contracts and Fab integration, isolated installations only."""

import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

from virfab import data, rms
from virfab import parameters as p
from virfab.commands import Error
from virfab.store import Store, restore

from .scenario import Scenario
from .test_lot_trials import issue, request
from .test_realism import advance, configure
from .test_research import change, publish


def provision(a, name="A", **options):
    a.run = name
    a.send(
        "CREATE_RUN",
        args=dict(
            master_rev=a.store.master.version, mode="DYNAMIC", seed=101, response=p.MODEL, **options
        ),
        rev=0,
    )


def envelope(op, key, rev=0, **args):
    return dict(
        id=uuid4().hex, op=op, target=key, expected_rev=rev, args=args, reason="integration"
    )


class RecipeTests(unittest.TestCase):
    def setUp(self):
        self.a = a = Scenario("Legacy")
        self.addCleanup(a.tmp.cleanup)
        provision(a)

    def send(self, op, key, rev=0, **args):
        status, r = self.a.store.recipe_command(self.a.token, envelope(op, key, rev, **args))
        self.assertEqual(status, 200, r)
        return r["recipe"]

    def draft(self, k="M15.05", **settings):
        name = "D" + uuid4().hex
        return self.send("CREATE_RECIPE_DRAFT", name, base="P-" + k + "@1", overrides=settings)

    def release(self, r):
        v = self.send("VALIDATE_RECIPE_DRAFT", r["id"], r["rev"])
        return self.send("RELEASE_RECIPE", v["id"], v["rev"], content_hash=v["content_hash"])

    def enable(self, r, expect="OK"):
        a = self.a
        return a.send(
            "ENABLE_RECIPE", args=dict(recipe=r["id"]), rev=a.get()["rms"]["rev"], expect=expect
        )

    def test_catalog_and_classification(self):
        a = self.a
        master = a.store.master
        self.assertEqual((len(master.steps), len(master.variants)), (108, 505))
        sc, assets = rms.STANDARDS(master)
        self.assertEqual(len(sc), 108)
        self.assertEqual(sum(x["dynamic_recipe_enabled"] for x in sc.values()), 101)
        self.assertEqual(len({r["condition_hash"] for r in assets.values()}), len(assets))
        for v in master.variants.values():
            values = p.mapping(sc[v["step"]], v)
            self.assertEqual(bool(values), p.classify(v) not in ("DERIVED_TARGET", "EFFECT_PRESET"))
        for step, s in sc.items():
            self.assertEqual(assets[s["por_recipe_id"]]["effective_parameters"], p.nominal(s))
            for d in s["parameter_defs"].values():
                self.assertTrue(d["domain"])
        for version in ("F08", "LINKED@1", "LINKED@2"):
            q = dict(model=version, limit=200)
            rows = []
            while True:
                page = a.store.query(a.token, ["recipes"], q)
                rows.extend(page["items"])
                q["after"] = page["next_cursor"]
                if q["after"] is None:
                    break
            self.assertEqual(len(rows), 613)
            self.assertEqual(
                {r["id"] for r in rows}, master.variants.keys() | master.recipes.keys()
            )
            for r in rows:
                k = r["step_id"]
                v = master.variants.get(r["id"])
                expected = p.mapping(sc[k], v) if v else p.nominal(sc[k])
                self.assertEqual(r["classification"], p.classify(v) if v else "POR")
                dest = assets[r["parametric_id"]]
                self.assertEqual(dest["step_id"], k)
                self.assertIn(r["id"], rms.aliases(master)[dest["id"]]["legacy_ids"])
                if expected is not None:
                    self.assertEqual(dest["effective_parameters"], expected)
                else:
                    self.assertTrue(rms.aliases(master)[dest["id"]]["alternative"])
                    self.assertTrue(dest["diff"] or r["id"] == "GOX80@1")
                    rms.compatible(sc[k], dest)
        self.assertEqual(len(assets), 622)
        original = p.standards(master, extended=False)[1]
        self.assertEqual(len(original), 581)
        self.assertTrue(all(assets[key] == r for key, r in original.items()))
        with a.store.connect() as db:
            s = a.get()
            s["rms"]["baseline"] = (
                "95eb7add904db1122e1df9f706140e05440a0d6e33048dc3c0f762de7eec7d89"
            )
            self.assertEqual(len(rms.resolve(db, master, s).enabled), len(assets))
            s["rms"]["baseline"] = "changed"
            with self.assertRaisesRegex(Error, "VERSION"):
                rms.resolve(db, master, s)
        self.assertFalse(master.variants.keys() & a.get("masters")["variants"].keys())

    def test_legacy_lookup_and_model_boundaries(self):
        a = self.a
        restricted = a.store.account("research", ["ENGR"], "SHARED")
        chosen = {}
        for step, key, diff in (
            ("M16.01", "M16.LOW@1", {"rf_W": 280}),
            ("M17.05", "M17.LOW@1", {"bias_V": 92}),
        ):
            for term in (key.lower(), "condition=LOW", "플라즈마"):
                q = {"model": "F08", "step": step, "q": term}
                rows = a.store.query(a.token, ["recipes"], q)["items"]
                self.assertEqual([r["id"] for r in rows], [key])
                self.assertEqual(rows[0]["classification"], "EFFECT_PRESET")
                self.assertEqual(rows[0]["parametric_id"], "S-" + step + "-C1@1")
                with self.assertRaisesRegex(Error, "FORBIDDEN"):
                    a.store.query(restricted, ["recipes"], q)
            [r] = a.get("recipes", step=step, q=key)["items"]
            self.assertTrue(r["available"])
            self.assertEqual(r["diff"], diff)
            chosen[step] = r
            self.assertNotIn("condition", r["effective_parameters"])
            self.assertFalse(
                a.store.query(restricted, ["recipes"], {"run": "A", "q": key})["items"]
            )
            self.assertNotIn(
                "legacy_ids", a.store.query(restricted, ["recipes", r["id"]], {"run": "A"})
            )
            self.assertNotIn(
                "legacy_ids",
                a.store.query(restricted, ["runs", "A", "masters"], {})["variants"][r["id"]],
            )
            request(a, "Bad", step, key, [1], "FULL", expect="INVALID_FLOW")
        q = {"model": "LINKED@2", "step": "M21.01", "q": "S-M21.01-1@1"}
        self.assertEqual(a.store.query(a.token, ["recipes"], q)["items"][0]["id"], "M21.FGA@1")
        a.lot("L", 2, "FULL")
        for step, r in chosen.items():
            request(a, step, step, r["id"], [1, 2])
            issue(a, step)
        a.release("L")
        done = a.finish()
        self.assertEqual(done["results"]["valid"], 1242)
        for step, r in chosen.items():
            job = done["jobs"]["L/" + step]
            self.assertEqual(job["recipe"], r["id"])
            self.assertEqual(job["params"], r["effective_parameters"])
            self.assertEqual(job["condition_hash"], r["condition_hash"])
        a.run = "Legacy"
        request(a, "Dep", "M16.01", "M16.LOW@1", [1], "FULL")
        request(a, "Pad", "M17.05", "M17.LOW@1", [1])
        issue(a, "Dep")
        issue(a, "Pad")

    def test_delete_draft_access_and_replay(self):
        a = self.a
        other = a.store.account("other", ["ENGR"])
        eq = a.store.account("equipment", ["EQ"])
        for key in ("P-M15.05@1", "S-M15.05-1@1"):
            cmd = envelope("DELETE_RECIPE", key, 1)
            self.assertEqual(a.store.recipe_command(a.token, cmd)[0], 403)
        for validated in (False, True):
            d = self.draft(main_s=99)
            if validated:
                d = self.send("VALIDATE_RECIPE_DRAFT", d["id"], 1)
            key = d["id"]
            cmd = envelope("DELETE_RECIPE", key, d["rev"])
            for token in (other, eq):
                self.assertEqual(a.store.recipe_command(token, cmd)[0], 403)
            stale = envelope("DELETE_RECIPE", key, 0)
            self.assertEqual(a.store.recipe_command(a.token, stale)[1]["code"], "STALE")
            result = a.store.recipe_command(a.token, cmd)
            self.assertEqual(result[0], 200)
            self.assertEqual(a.store.recipe_command(a.token, cmd), result)
            self.assertEqual(result[1]["recipe"]["status"], "DELETED")
            self.assertFalse(a.store.query(a.token, ["recipes"], {"q": key})["items"])
            self.assertFalse(a.store.query(other, ["recipes"], {"status": "DELETED"})["items"])
            with self.assertRaisesRegex(Error, "NOT_FOUND"):
                a.store.query(eq, ["recipes", key], {})
            self.assertEqual(
                a.store.recipe_command(
                    a.token, envelope("UPDATE_RECIPE_DRAFT", key, d["rev"] + 1, name="restored")
                )[0],
                403,
            )

    def test_delete_bound_revision_keeps_issued_jobs(self):
        a = self.a
        r = self.release(self.draft("M21.01", temp_C=402))
        key = r["id"]
        self.enable(r)
        request(a, "E", "M21.01", key, [1, 2], "M20")
        issue(a, "E")
        eps = a.get()["eps"]
        provision(a, "Second")
        self.enable(r)
        prior = a.get()["library_rev"]
        other = a.store.account("someone", ["ENGR"])
        cmd = envelope("DELETE_RECIPE", key, r["rev"])
        self.assertEqual(a.store.recipe_command(other, cmd)[0], 403)
        eq = a.store.account("equipment", ["EQ"])
        self.assertEqual(a.store.recipe_command(eq, cmd)[0], 200)
        for a.run in ("Second", "A"):
            self.assertEqual(a.get()["library_rev"], prior + 1)
            self.assertNotIn(key, a.get("masters")["variants"])
            self.assertFalse(a.get("recipes", q=key)["items"])
            [row] = a.get("recipes", status="DELETED", q=key)["items"]
            self.assertFalse(row["available"])
            detail = a.store.query(a.token, ["runs", a.run, "recipes", key], {})
            self.assertEqual(detail["binding"]["snapshot"], r)
            self.assertEqual(detail["history"][0]["op"], "DELETE_RECIPE")
            self.assertEqual(detail["content_hash"], r["content_hash"])
            self.enable(r, "RECIPE_RETIRED")
        request(a, "Other", "M21.01", key, [3], expect="INVALID_FLOW")
        a.release("L")
        final = a.finish()
        self.assertEqual(final["eps"], eps)
        self.assertEqual(final["results"]["valid"], 2484)
        self.assertTrue(a.get("trace", recipe=key)["items"])
        new = self.release(self.draft("M21.01", temp_C=402))
        self.assertNotEqual(new["id"], key)
        self.assertEqual(new["condition_hash"], r["condition_hash"])

    def test_validation(self):
        a = self.a

        def preview(changes, **extra):
            return a.store.query(
                a.token,
                ["recipes", "validate"],
                dict(base="P-M15.05@1", overrides=changes, **extra),
            )

        before = a.get()
        for changes, code in [
            (dict(main_s=True), "TYPE"),
            (dict(main_s="100"), "TYPE"),
            (dict(main_s={"value": 99, "unit": "min"}), "UNIT"),
            (dict(main_s=105), "PARAMETER_RANGE"),
            (dict(main_s=98.5), "PARAMETER_RESOLUTION"),
            (dict(rf_W=360, pressure_mTorr=32), "PARAMETER_COMBINATION"),
        ]:
            with self.assertRaisesRegex(Error, code):
                preview(changes)
        for bad in (
            "tox_nm",
            "select",
            "condition",
            "removal_pct",
            "trench_nm",
            "Lg_um",
            "yield_pct",
        ):
            with self.assertRaisesRegex(Error, "UNKNOWN_PARAMETER"):
                preview({bad: 1})
        for key, x in (
            ("model", "F08"),
            ("master_rev", "other"),
            ("device_id", "test"),
            ("recipe_schema_version", "bad"),
            ("step", "M12.01"),
        ):
            with self.assertRaises(Error):
                preview({}, **{key: x})
        with self.assertRaisesRegex(Error, "ENUM"):
            a.store.query(
                a.token, ["recipes", "validate"], dict(base="P-M21.01@1", overrides={"gas": "LOW"})
            )
        self.assertEqual(
            preview(dict(main_s=99.0, finish_s=123))["condition_hash"],
            preview(dict(finish_s=123, main_s={"value": 99, "unit": "s"}))["condition_hash"],
        )
        self.assertEqual(before, a.get())
        self.assertEqual(a.get("recipes", step="M15.05")["catalog_rev"], 1)
        self.assertTrue(preview(dict(main_s=98))["match"].startswith("S-"))

    def test_incompatible_bindings(self):
        record = self.release(self.draft(main_s=99))
        sc = p.schema(self.a.store.master, "M15.05")
        for field in (
            "device_id",
            "step_id",
            "model",
            "master_rev",
            "schema_hash",
            "recipe_schema_version",
            "supported_tools",
            "capability_ref",
        ):
            with self.subTest(field=field), self.assertRaisesRegex(Error, "RECIPE_INCOMPATIBLE"):
                rms.compatible(sc, record | {field: "incompatible"})

    def test_draft_concurrency(self):
        a = self.a
        args = envelope("CREATE_RECIPE_DRAFT", "Draft", base="P-M15.05@1", overrides={"main_s": 99})
        call = lambda q: a.store.recipe_command(a.token, q)
        reply = call(args)
        self.assertEqual(reply, call(args))
        with self.assertRaisesRegex(Error, "KEY_CONFLICT"):
            call(args | {"reason": "different"})
        self.enable(reply[1]["recipe"], "RECIPE_NOT_RELEASED")
        request(a, "No", "M15.05", "Draft", [1], "FULL", expect="INVALID_FLOW")
        self.assertFalse(a.get()["lots"])
        v = self.send("VALIDATE_RECIPE_DRAFT", "Draft", 1)
        u = self.send("UPDATE_RECIPE_DRAFT", "Draft", 2, overrides=dict(finish_s=125))
        self.assertEqual(u["status"], "DRAFT")
        self.assertEqual(u["diff"], dict(main_s=99, finish_s=125))
        self.assertEqual(
            call(envelope("RELEASE_RECIPE", "Draft", 3, content_hash=v["content_hash"]))[1]["code"],
            "DRAFT_CHANGED",
        )
        self.assertEqual(
            call(envelope("UPDATE_RECIPE_DRAFT", "Draft", 1, overrides={}))[1]["code"], "STALE"
        )
        second = self.draft(main_s=99, finish_s=125)
        validated = [
            self.send("VALIDATE_RECIPE_DRAFT", doc["id"], doc["rev"]) for doc in (u, second)
        ]
        with ThreadPoolExecutor(2) as pool:
            results = list(
                pool.map(
                    call,
                    [
                        envelope(
                            "RELEASE_RECIPE", r["id"], r["rev"], content_hash=r["content_hash"]
                        )
                        for r in validated
                    ],
                )
            )
        self.assertEqual(sorted(r[1]["code"] for r in results), ["DUPLICATE_CONDITION", "OK"])
        doc = next(r[1]["recipe"] for r in results if r[0] == 200)
        copy = self.send("CREATE_RECIPE_DRAFT", "Copy", base=doc["id"], overrides={"rf_W": 302})
        self.assertEqual(copy["diff"], dict(main_s=99, finish_s=125, rf_W=302))
        with self.assertRaisesRegex(Error, "FORBIDDEN"):
            a.store.recipe_command(a.store.account("view", ["VIEW"]), args)
        self.assertEqual(
            call(envelope("CREATE_RECIPE_DRAFT", "Por", base="P-M15.05@1", revise=True))[0], 403
        )
        self.assertEqual(call(envelope("UPDATE_RECIPE_DRAFT", doc["id"], 1, overrides={}))[0], 403)

    def test_boundaries_and_doe(self):
        a = self.a
        r = self.release(self.draft(main_s=99, finish_s=124))
        request(a, "Unbound", "M15.05", r["id"], [1], "FULL", expect="INVALID_FLOW")
        a.send("ENABLE_RECIPE", args=dict(recipe=r["id"]), rev=0, expect="STALE")
        self.enable(r)
        bad = dict(r, supported_tools=["UNKNOWN"])
        with self.assertRaises(Error):
            rms.compatible(a.get("parameter-catalog", step="M15.05"), bad)
        levels = {"M15.05": [r["por_recipe_id"], r["id"]], "M17.05": ["P-M17.05@1", "S-M17.05-1@1"]}
        cfg = dict(
            lot={"qty": 4, "profile": "FULL", "prior": False},
            factors=levels,
            repeats=1,
            seed=42,
            shuffle=True,
            start=1,
        )
        prior = a.get()
        with self.assertRaisesRegex(Error, "DOE_CAPACITY") as err:
            a.get("doe", **(cfg | {"repeats": 2}))
        self.assertEqual((err.exception.body["need"], err.exception.body["available"]), (8, 4))
        plan = a.get("doe", **cfg)
        self.assertEqual(len(plan["assignments"]), 4)
        self.assertEqual(a.get(), prior)
        a.lot("L", 4, "FULL")
        for recipe in ("M15.SELECT@1", "P-M21.01@1", "M16.LOW@1"):
            request(a, "Invalid", "M15.05", recipe, [1], expect="INVALID_FLOW")
        row = dict(step="M15.05", recipe=r["id"], target=["L-W01"], params=dict(select=1))
        a.send(
            "APPLY_LOT",
            "Bad",
            dict(lot="L", slot_rev=1, title="x", objective="x", rows=[row]),
            expect="INVALID_SPLIT",
        )
        request(a, "E", "M15.05", r["id"], [1, 2])
        request(a, "Other", "M15.05", "P-M15.05@1", [1], expect="CONDITION_CONFLICT")
        issue(a, "E")
        eps = a.get()["eps"]
        self.send("RETIRE_RECIPE", r["id"], 1)
        request(a, "Fail", "M15.05", r["id"], [4], expect="INVALID_FLOW")
        a.release("L")
        final = a.finish()
        self.assertEqual(final["eps"], eps)
        self.assertEqual(final["results"]["valid"], 2484)
        for item in a.get("trace", recipe=r["id"])["items"]:
            self.assertEqual(item["params"], r["effective_parameters"])
        a.run = "Legacy"
        self.enable_legacy(a, r)

    def enable_legacy(self, a, r):
        a.send("ENABLE_RECIPE", args=dict(recipe=r["id"]), rev=1, expect="RECIPE_INCOMPATIBLE")

    def test_fork_restore(self):
        a = self.a
        r = self.release(self.draft("M21.01", gas="FGA", temp_C=401))
        self.enable(r)
        draft = self.draft(finish_s=127)
        request(a, "E", "M21.01", r["id"], [1, 2], "M20")
        issue(a, "E")
        a.send("CHECKPOINT", args={"checkpoint_id": "C"}, rev=a.get()["rev"])
        backup = Path(a.tmp.name) / "backup"
        a.store.backup(backup)
        restore(backup, backup.with_suffix(".db"))
        a.store = Store(backup.with_suffix(".db"))
        self.assertEqual(a.store.query(a.token, ["recipes", draft["id"]], {})["status"], "DRAFT")
        r2 = self.release(draft)
        self.enable(r2)
        a.send("FORK", args=dict(checkpoint_id="C", new_id="Child"), rev=a.get()["rev"])
        outputs = []
        for name in ("A", "Child"):
            a.run = name
            self.assertEqual(r2["id"] in a.get()["rms"]["bindings"], name == "A")
            a.release("L")
            outputs.append(a.finish()["results"])
            self.assertEqual(
                a.get("trace", recipe=r["id"])["items"][0]["condition_hash"], r["condition_hash"]
            )
        self.assertEqual(outputs[0], outputs[1])

    def test_wip_revision(self):
        a = self.a
        a.lot("L", 2, "FULL")
        a.release("L")
        a.send("STEP")
        r = self.release(self.draft("M05.02", temp_C=902, oxidation_s=1805))
        self.enable(r)
        request(a, "E", "M05.02", r["id"], [1])
        issue(a, "E")
        eps = a.get()["eps"]
        r2 = self.release(self.draft("M05.02", temp_C=904))
        self.enable(r2)
        change(a, "M05.02", {1: r2["id"]})
        publish(a)
        request(a, "F", "M07.06", "S-M07.06-1@1", [1])
        issue(a, "F")
        self.assertTrue(eps.items() <= a.get()["eps"].items())
        self.assertEqual(a.finish()["results"]["valid"], 1242)
        self.assertEqual(a.get("trace", recipe=r2["id"])["items"][0]["uid"], "L-W01")
        self.assertTrue(
            {"F", "E"}
            <= set(a.get("results", step="M23.01", uid="L-W01")["items"][0]["experiments"])
        )
        change(a, "M05.02", {1: r["id"]}, expect="LOCKED")

    def test_measurement_and_exception(self):
        a = self.a
        configure(a, "MON-01", event="MEASUREMENT", chance_pct=100)
        r = self.release(self.draft("M21.01", gas="FGA", temp_C=401))
        self.enable(r)
        a.lot("L", 2, "M20")
        request(a, "E", "M21.01", r["id"], [1, 2])
        issue(a, "E")
        request(a, "S", "M21.02", "S-M21.02-2@1", [1, 2])
        issue(a, "S")
        a.release("L")
        s = advance(a, 25000000)
        self.assertEqual(s["lots"]["L"]["location"], "MON-01")

        def physical():
            with a.store.connect() as db:
                return data.read_state(db, "A", "L-W01")["sspost"].tobytes()

        before = physical()
        a.send("RETRY_INLINE", "L", dict(uids=s["lots"]["L"]["uids"], evidence="repeat"))
        advance(a, 26000000)
        self.assertEqual(before, physical())
        self.assertEqual(a.get("inline", step="M21.02", metric="sspost")["summary"]["n"], 2)
        a.send("ACCEPT_INLINE", "L", dict(evidence="ok"))
        self.assertEqual(a.finish()["results"]["valid"], 1242)

    def test_full_process_controls_and_timing(self):
        a = self.a
        # The same equipment history and no change to sample counts on a POR run.
        runs = {}
        for run in ("Legacy", "A", "Changed"):
            a.run = run
            if run == "Changed":
                provision(a, run)
            a.lot("L", 2, "FULL")
            if run == "Changed":
                changes = {
                    "M02.01": dict(temp_C=75),
                    "M03.08": dict(rf_W=309),
                    "M04.02": dict(dose_pct=99.5),
                    "M05.02": dict(oxidation_s=1842, temp_C=903),
                    "M06.01": dict(deposition_s=1211),
                    "M07.01": dict(rpm=3050),
                    "M07.02": dict(dose_mJ_cm2=104.5, focus_um=0.35),
                    "M07.03": dict(temp_C=23.2),
                    "M07.06": dict(bias_V=103),
                    "M07.07": dict(rf_W=312),
                    "M10.01": dict(temp_C=1005),
                    "M11.01": dict(flow_sccm=112),
                    "M12.01": dict(polish_s=92),
                    "M14.01": dict(alcu_s=242),
                    "M15.05": dict(main_s=99, finish_s=125),
                    "M16.01": dict(rf_W=280),
                    "M17.05": dict(bias_V=92),
                    "M21.01": dict(gas="FGA", soak_min=29),
                    "M21.02": dict(sites=13),
                }
                rows = []
                for k, delta in changes.items():
                    existing = a.store.query(
                        a.token,
                        ["recipes", "validate"],
                        dict(base="P-" + k + "@1", overrides=delta),
                    )["match"]
                    if not existing:
                        r = self.release(self.draft(k, **delta))
                        self.enable(r)
                        existing = r["id"]
                    rows.append(dict(step=k, recipe=existing, target=["L-W01", "L-W02"]))
                a.send(
                    "APPLY_LOT",
                    "Levels",
                    dict(lot="L", slot_rev=1, title="mix", objective="pair", rows=rows),
                )
                issue(a, "Levels")
            a.release("L")
            s = a.finish()
            self.assertEqual(s["results"]["valid"], 1242)
            runs[run] = s, a.get("observations", step="M05.03")["items"]
        (first, readings), (por, nominal), (changed, actual) = runs.values()
        self.assertEqual(first["results"], por["results"])
        self.assertEqual([v["value"] for v in readings], [v["value"] for v in nominal])
        self.assertNotEqual([v["value"] for v in readings], [v["value"] for v in actual])

        def elapsed(s, k):
            j = s["jobs"]["L/" + k]
            return max(j["completed"].values()) - j["start_ms"]

        for k, diff in (("M05.02", 42000), ("M14.01", 4000), ("M21.01", -60000)):
            self.assertEqual(elapsed(changed, k) - elapsed(por, k), diff)
        self.assertEqual(a.get("observations", step="M21.02")["counts"], 2 * 13 * 3)
        self.assertNotEqual(first["results"], changed["results"])

    def test_approved_rewash(self):
        a = self.a
        r = self.release(self.draft("M20.01", temp_C=66))
        self.enable(r)
        a.lot("L", 2, "M20")
        request(a, "Wash", "M20.01", r["id"], [1, 2])
        issue(a, "Wash")
        a.release("L")
        advance(a, 170000)
        a.send("FAIL", "CLN-01", dict(scope="TOOL", cause="pump", affected=["L/M20.01"]))
        a.send("REPAIR", "CLN-01", dict(repair_record="fixed"))
        a.send("QUALIFY", "CLN-01", dict(scope="TOOL", test_result="PASS"))
        advance(a, 7400000)
        a.send("RELEASE", "H1", dict(hold_id="H1", evidence="resume"))
        advance(a, 8000000)
        for uid in ("L-W01", "L-W02"):
            a.send(
                "REVIEW_REWASH",
                "L",
                dict(uid=uid, lower_nm=940, loss_nm=0.9, evidence="measurement"),
            )
        a.send("APPROVE_REWASH", "L", dict(evidence="approved"))
        s = a.finish()
        self.assertEqual(s["lots"]["L"]["state"], "DONE")
        self.assertEqual(s["jobs"]["L/M20.01~wash"]["condition_hash"], r["condition_hash"])

    def test_review_policy(self):
        a = self.a
        author = a.store.account("writer", ["ENGR"], "REVIEW_LAB")
        reviewer = a.store.account("reviewer", ["EQ"], "REVIEW_LAB")

        def send(token, op, rev, **kw):
            return a.store.recipe_command(token, envelope(op, "Paired", rev, **kw))

        send(author, "CREATE_RECIPE_DRAFT", 0, base="P-M15.05@1", overrides=dict(main_s=99))
        h = send(author, "VALIDATE_RECIPE_DRAFT", 1)[1]["recipe"]["content_hash"]
        self.assertEqual(send(author, "RELEASE_RECIPE", 2, content_hash=h)[0], 403)
        self.assertEqual(
            send(author, "SUBMIT_RECIPE_REVIEW", 2, content_hash=h)[1]["recipe"]["status"],
            "IN_REVIEW",
        )
        self.assertEqual(send(reviewer, "RELEASE_RECIPE", 3, content_hash="bad")[0], 409)
        r = send(reviewer, "RELEASE_RECIPE", 3, content_hash=h)[1]["recipe"]
        self.assertEqual(
            (r["author"], r["released_by"], r["policy"]), ("writer", "reviewer", "EQ_REVIEW")
        )
        self.enable(r, "NOT_FOUND")
