"""Developer-only fixture. Fixed Seed 101, L-W01. Do not distribute to research clients."""

import unittest
from itertools import product
from statistics import NormalDist

import numpy as np

from virfab import data, parametric, rms
from virfab import parameters as p
from virfab.master import Master
from virfab.physics import DomainError, Model

# At nominal settings the controls have unit gain. Nominal arrays must agree to
# FP roundoff; die bin counts must be exact. Require resolvable effects (>1e-8).
ATOL = 1e-10
SIGNAL = 1e-8


class ModelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = Master()
        cls.model = Model(cls.m.grid)
        cls.sc, cls.lib = rms.STANDARDS(cls.m)
        cls.values = {k: p.nominal(sc) for k, sc in cls.sc.items()}

    def process(self, changes=None, uid="L-W01", seed=101, label="Run1", oven=None):
        fields = {}
        for k, t in self.m.steps.items():
            v = self.values[k]
            if changes and k in changes:
                v = p.normalize(self.sc[k], v, changes[k])
            parametric.apply(
                self.model,
                dict(seed=seed, id=label),
                dict(step=k, params=v, recipe=label, tool_effect=oven if k == "M05.02" else None),
                uid,
                50,
                fields,
            )
        return fields

    def test_por_and_identity(self):
        nominal = self.process()
        prior = {}
        for module in data.EFFECT.values():
            self.model.apply(prior, module, 101, "L-W01", dict(age=50))
        for name, value in prior.items():
            np.testing.assert_allclose(nominal[name], value, rtol=0, atol=ATOL, err_msg=name)
        self.assertEqual(
            data.measure(self.model, "M23.01", prior)[0],
            data.measure(self.model, "M23.01", nominal)[0],
        )
        self.assertEqual(
            data.measure(self.model, "M05.03", prior), data.measure(self.model, "M05.03", nominal)
        )
        same = self.process({"M05.02": {"temp_C": 903}}, label="another")
        other = self.process({"M05.02": {"temp_C": 903}}, label="X-abc@2")
        for k in same:
            np.testing.assert_array_equal(same[k], other[k])
        for uid in ("L-W02", "Other-W01"):
            self.assertFalse(np.array_equal(nominal["tox"], self.process(uid=uid)["tox"]))
        self.assertFalse(np.array_equal(nominal["tox"], self.process(seed=81220)["tox"]))

    def test_tool_dispersion(self):
        def run(bias):
            tool = dict(bias_pct=bias, drift_pct=0.0, limit=100, event="NONE")
            return self.process(oven=tool)["tox"]

        low, high = run(-0.5), run(0.5)
        self.assertGreater(np.mean(high) - np.mean(low), SIGNAL)
        np.testing.assert_array_equal(high, run(0.5))

    def test_physical_chain(self):
        s = self.process()
        for k, field in [
            ("M03.01", "STI"),
            ("M03.02", "STI"),
            ("M03.08", "STI"),
            ("M03.16", "STI"),
            ("M04.02", "channel"),
            ("M05.02", "tox"),
            ("M06.01", "poly"),
            ("M07.01", "Lg"),
            ("M07.02", "Lg"),
            ("M07.03", "Lg"),
            ("M07.06", "Lg"),
            ("M07.07", "Damage"),
            ("M07.08", "Damage"),
            ("M08.06", "Rsheet"),
            ("M09.05", "body"),
            ("M10.01", "Leff"),
            ("M11.01", "cap"),
            ("M12.01", "cap"),
            ("M13.05", "Rc"),
            ("M14.01", "Ti"),
            ("M15.05", "loss_obs"),
            ("M16.01", "Damage"),
            ("M17.05", "Rs"),
            ("M21.01", "sspost"),
        ]:
            key = next(iter(self.values[k]))
            alt = self.sc[k]["parameter_defs"][key]["domain"]["max"]
            with self.subTest(step=k, metric=field):
                v = self.process({k: {key: alt}})
                self.assertGreater(np.max(np.abs(s[field] - v[field])), SIGNAL)
        # Verify every editable manufacturing input reaches downstream state.
        for k, sc in self.sc.items():
            if sc["category"] != "MATERIAL_PROCESS":
                continue
            for key, d in sc["parameter_defs"].items():
                with self.subTest(step=k, key=key):
                    x = d["domain"].get("max", "FGA")
                    if k in ("M02.01", "M20.01"):
                        a = parametric.prepare({}, k, self.values[k] | {key: x})
                        self.assertGreater(a["removal_pct"], NormalDist().cdf(1.28) * 100)
                        continue
                    v = self.process({k: {key: x}})
                    self.assertTrue(
                        any(
                            np.max(abs(v[f] - s[f])) > SIGNAL
                            for f in (
                                "sspost",
                                "vtpost",
                                "Rsheet",
                                "Rs",
                                "beta",
                                "cap",
                                "loss",
                                "Damage",
                                "Lg",
                                "STI",
                                "Ti",
                                "ox",
                                "nit",
                                "body",
                                "Leff",
                                "Bch",
                                "tox",
                                "poly",
                                "pad",
                                "igpost",
                                "Rc",
                            )
                        ),
                        (k, key),
                    )

    def test_boundaries_and_interactions(self):
        for side in ("min", "max"):
            changes = {
                k: {
                    key: d["domain"][side]
                    for key, d in sc["parameter_defs"].items()
                    if d["kind"] != "ENUM"
                }
                for k, sc in self.sc.items()
                if sc["dynamic_recipe_enabled"]
            }
            s = self.process(changes)
            self.assertTrue(np.isfinite(s["beta"]).all())
            self.assertGreater(s["cap"].min(), 0)
        with self.assertRaises(DomainError):
            self.model.apply({}, 5, 101, "L-W01", {"tox_nm": float("nan")})

        def mean(c, k):
            return float(np.mean(self.process(c)[k]))

        vals = [mean({"M05.02": {"temp_C": t}}, "tox") for t in (895, 900, 905)]
        self.assertTrue(vals[0] < vals[1] < vals[2])
        self.assertGreater(abs(vals[0] + vals[2] - 2 * vals[1]), SIGNAL)
        for field, grid in [
            (
                "tox",
                [
                    {"M05.02": {"temp_C": t, "oxidation_s": v}}
                    for t, v in product((895, 905), (1750, 1850))
                ],
            ),
            (
                "sspost",
                [
                    {"M16.01": {"rf_W": w}, "M21.01": {"gas": g}}
                    for w, g in product((250, 350), ("N2", "FGA"))
                ],
            ),
        ]:
            a, b, c, d = [mean(row, field) for row in grid]
            self.assertGreater(abs(a - b - c + d), SIGNAL)
        self.assertLess(
            abs(mean({"M10.01": {"flow_sccm": 105}}, "Leff") - mean({}, "Leff")),
            abs(mean({"M10.01": {"temp_C": 1005}}, "Leff") - mean({}, "Leff")),
        )
        # Oxidation time increases thickness, reducing both gate leakage and drive.
        a, b = [
            data.measure(self.model, "M23.01", self.process({"M05.02": {"oxidation_s": t}}))[0]
            for t in (1750, 1850)
        ]
        for f in ("ig_pA", "ion_uA"):

            def avg(rows):
                return np.mean([r[f] if type(r[f]) in (float, int) else 0.5 for r in rows])

            self.assertGreater(avg(a), avg(b))
