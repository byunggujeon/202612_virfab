"""Optional local sensitivity study around the F08 POR. No new acceptance thresholds."""

import math

import numpy as np

from .physics import DomainError, equivalent

VERSION = "LINKED@1"
STRIP_VERSION = "LINKED@2"
# Strip step followed by the first wet clean. Input is consumed only after stripping.
STRIPS = {
    "M03.10": "M03.09",
    "M07.08": "M07.07",
    "M08.08": "M08.07",
    "M09.07": "M09.06",
    "M13.08": "M13.06",
    "M15.07": "M15.06",
    "M17.07": "M17.06",
}
LEVELS = {
    "focus_um": (0, -1, -0.5, 0.5, 1),
    "energy_pct": (100, 95, 98, 102, 105),
    "oxidation_C": (900, 890, 895, 905, 910),
    "oxidation_s": (1800, 1740, 1770, 1830, 1860),
    "pressure_pct": (100, 96, 98, 102, 104),
}
PHOTO = {"M03": 3, "M07": 1, "M08": 2, "M09": 1, "M13": 1, "M15": 1, "M17": 1}
CLEAN = {
    "M03.10",
    "M03.18",
    "M04.01",
    "M05.01",
    "M07.08",
    "M08.08",
    "M09.07",
    "M13.08",
    "M15.07",
    "M17.07",
}
STI = {
    "M03.01",
    "M03.02",
    "M03.07",
    "M03.12",
    "M03.13",
    "M03.14",
    "M03.15",
    "M03.16",
    "M03.17",
}
BOUND = (
    STI
    | CLEAN
    | {"M13.05"}
    | {f"{mod}.{i:02}" for mod, start in PHOTO.items() for i in range(start, start + 3)}
)


def bound(step, version):
    return bool(version) and (
        step in BOUND or (version == STRIP_VERSION and step in STRIPS.values())
    )


def inputs(step, params, version=VERSION):
    if not bound(step, version):
        return {}
    return {
        step + "_" + k: float(v)
        for k, v in params.items()
        if k.endswith(("extra_s", "extra_ms"))
    }


def apply(model, s, module, seed, uid, params, settings):
    """Perturb only explicit inputs; all noise and the POR come from the reference model."""
    p = dict(params)

    def extra(step, key="extra_s"):
        return float(s.get(step + "_" + key, 0))

    def wash(*steps):
        # Local sensitivity only. Extra strip reduces the residue burden on the following
        # clean by up to two equivalent seconds. It never adds real wet process time.
        result = 0.0
        for k in steps:
            result += extra(k, "contact_extra_s") + 0.4 * extra(k, "rinse_extra_s")
            if k in STRIPS:
                result += 2 * (1 - math.exp(-extra(STRIPS[k]) / 5))
        return result

    def image(mod):
        first = PHOTO[mod]
        coat, expose, develop = [f"{mod}.{n:02}" for n in range(first, first + 3)]
        # Positive resist line width bias (um) around the nominal exposure.
        thickness = 1.2 * math.exp(
            -0.004 * extra(coat, "spin_extra_s") - 0.001 * extra(coat, "bake_extra_s")
        )
        dose = 1 + extra(expose, "extra_ms") / 5000
        bias = (
            (thickness - 1.2)
            - 0.8 * math.log(dose)
            - 0.012 * extra(develop, "develop_extra_s")
            - 0.002 * extra(develop, "rinse_extra_s")
            + 0.035 * settings["focus_um"] ** 2
        )
        s[mod + "_pr_um"] = thickness
        s[mod + "_dose"] = dose
        s[mod + "_cd_bias_um"] = bias
        return bias

    if module == 3:
        bias = image("M03")
        fill = 1.5 * extra("M03.13") - 0.3 * extra("M03.14")
        mask = 0.03 * extra("M03.01") + 0.05 * extra("M03.02") - 0.5 * extra("M03.07")
        liner = 0.04 * extra("M03.12")
        loss = (
            0.15 * extra("M03.16")
            + 0.3 * extra("M03.17")
            + 0.02 * wash("M03.10", "M03.18")
        )
        s["sti_delta"] = fill + mask + liner - loss - 2 * extra("M03.15") - 12 * bias
    if module == 5:
        # Linear-parabolic growth scaled to reproduce the selected 900 C thickness.
        x = float(p.get("tox_nm", 80))
        t = settings["oxidation_C"]
        ratio = float(equivalent(settings["oxidation_s"] / 1800, t, 1.23, 900))
        p["tox_nm"] = (
            x
            if ratio == 1
            else (math.sqrt(160**2 + 4 * ratio * x * (x + 160)) - 160) / 2
        )
        p["tox_nm"] = float(p["tox_nm"]) - 0.015 * wash("M05.01")
    if module == 7:
        p["Lg_um"] = float(p.get("Lg_um", 10)) + image("M07")
    if module in (4, 8, 9):
        energy = settings["energy_pct"] / 100
        mod = f"M{module:02}"
        opening = 1 if module == 4 else 1 - image(mod) / 10
        rp = {4: 65, 8: 80, 9: 55}[module]
        sigma = rp * 0.35 * math.sqrt(energy)
        s[mod + "_Rp_nm"] = rp * energy
        s[mod + "_sigma_nm"] = sigma

        # Gaussian dose in the first 1.5 nominal ranges, normalized at POR.
        def fraction(r, w):
            return math.erf((1.5 * rp - r) / (math.sqrt(2) * w)) + math.erf(
                r / (math.sqrt(2) * w)
            )

        dose = float(p.get("dose_pct", 100))
        p["dose_pct"] = (
            dose * opening * (fraction(rp * energy, sigma) / fraction(rp, rp * 0.35))
        )
        if module == 4:
            p["dose_pct"] *= math.exp(-0.0004 * wash("M04.01"))
    if module == 12:
        p["remove_nm"] = float(p.get("remove_nm", 550)) * settings["pressure_pct"] / 100
    if module == 13:
        opening = 5 - image("M13") + 0.02 * extra("M13.05")
        s["contact_um"] = opening
    if module == 15:
        s["line_um"] = 6 + image("M15")
    if module == 17:
        s["pad_um"] = 50 - image("M17")
    model.apply(s, module, seed, uid, p)
    if module == 3:
        s["STI"] += s["sti_delta"]
    elif module == 5:
        s["B5"] *= float(
            equivalent(
                settings["oxidation_s"] / 1800, settings["oxidation_C"], 3.5, 900
            )
        )
    elif module == 8:
        s["nplus"] *= math.exp(-0.0002 * wash("M07.08"))
    elif module == 10:
        s["Rsheet"] *= math.exp(0.0004 * wash("M08.08"))
        s["body"] *= math.exp(0.0004 * wash("M09.07"))
        for mod in ("M08", "M09"):
            sigma = float(s[mod + "_sigma_nm"])
            s[mod + "_depth_nm"] = s[mod + "_Rp_nm"] + 3 * np.sqrt(
                sigma**2 + 12**2 * (s["Bch"] - s["B8"]) / 30
            )
    elif module == 11:
        s["stress_index"] = float(params.get("ild_nm", 900)) / 900 - 1
    elif module == 12:
        delta = float(p["remove_nm"]) - 550
        s["dish_nm"] = max(0, delta) * 0.08 * model.r
        s["erosion_nm"] = max(0, delta) * 0.03
        s["cap"] -= s["dish_nm"] + s["erosion_nm"]
    elif module == 13:
        s["Rc"] *= (5 / s["contact_um"]) ** 2 * math.exp(-0.003 * wash("M13.08"))
    elif module == 15:
        # Geometry is a conservative screen. Residue alone does not establish an electrical short.
        overetch = int(p.get("main_s", 100)) + int(p.get("finish_s", 122)) - 222
        width = s["line_um"] - 0.002 * overetch
        s["open_risk"] = width <= 0
        s["bridge_risk"] = (s["clear"] > int(params.get("finish_s", 122))) | (
            width >= 6 + 7.28
        )
        s["metal"] *= 6 / np.maximum(width, 0.01)
    elif module == 16:
        s["D16"] *= math.exp(-0.002 * wash("M15.07"))
    elif module == 17:
        s["Rs"] += 2 * s["pad"] / 5.4 * ((50 / s["pad_um"]) ** 2 - 1)
        s["interface_index"] = s["Damage"] * math.exp(-0.002 * wash("M17.07"))
    elif module == 18:
        s["sspre"] += s["coef"] * (s["interface_index"] - s["Damage"])
    elif module == 21:
        s["sspost"] -= s["coef"] * (s["interface_index"] - s["Damage"]) * s["recovery"]
    elif module == 23:
        s["beta"] *= np.exp(-0.02 * np.abs(s["stress_index"]))
    for key in ("STI", "tox", "Lg", "cap", "Rc", "Rs", "metal", "Leff", "Rsheet"):
        if key in s and (np.any(s[key] <= 0) or not np.isfinite(s[key]).all()):
            raise DomainError("MODEL_DOMAIN")
