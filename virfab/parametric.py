"""Private, local POR-normalized response laws. Dimensionless residuals persist by stage.

Only executed visits contribute. Never called by the public catalog or the DOE planner.
Uncalibrated coefficients describe a synthetic device, not equipment prescriptions.
"""

import math

import numpy as np

from . import data, realism
from .physics import DomainError


def plasma(v):
    return (
        (v["rf_W"] / 300) ** 0.6
        * (40 / v["pressure_mTorr"]) ** 0.32
        * (v.get("bias_V", 100) / 100) ** 0.35
    )


def polish(v):
    return (
        (v["load_kPa"] / 25) ** 0.72
        * (v["speed_rpm"] / 80) ** 0.6
        * (v["slurry_ml_min"] / 180) ** 0.12
    )


def film(v, t):
    return (
        (v["flow_sccm"] / 100) ** 0.27
        * math.exp(0.0014 * (v["temp_C"] - t))
        * v["pressure_Torr"] ** 0.11
    )


def wash(v):
    return (
        (1 + v["contact_extra_s"] / 60)
        * math.exp(0.013 * (v["temp_C"] - 65))
        * (1 + v["rinse_extra_s"] / 180)
    )


def pattern(s, module):
    return float(s.get(module + "_develop", 0))


def factor(s, k):
    return float(s.get("control_" + k, 0))


def prepare(s, k, v, tool=1):
    """Consume upstream features once, before the F08 module calculation."""
    m = k[:3]
    extra = v.get("extra_s", 0)
    a = dict(v)

    def save(x):
        if not math.isfinite(x):
            raise DomainError("MODEL_DOMAIN")
        s["control_" + k] = x

    if "bake_C" in v:
        s[m + "_coat"] = (3000 / v["rpm"]) ** 0.5 * math.exp(
            -v["spin_extra_s"] * 0.01 + 0.004 * (v["bake_C"] - 100) + 0.003 * v["bake_extra_s"]
        ) * tool - 1
    elif "focus_um" in v:
        exposure = v["dose_mJ_cm2"] / 100 * (1 + v["extra_ms"] / 5000) * tool
        s[m + "_latent"] = (
            0.9 * float(s.get(m + "_coat", 0))
            - 1.6 * math.log(exposure)
            + 0.13 * v["focus_um"] ** 2
        )
    elif "develop_extra_s" in v:
        strength = (1 + v["develop_extra_s"] / 60) * math.exp(0.035 * (v["temp_C"] - 23)) * tool
        s[m + "_develop"] = (
            float(s.get(m + "_latent", 0)) * strength**-0.4
            - 0.44 * (strength - 1)
            + 0.0002 * v["rinse_extra_s"]
        )
    elif "contact_extra_s" in v:
        exposure = wash(v) * tool
        ash = float(s.get(m + "_resist", 0))
        residue = math.exp(-1.35 * (exposure - 1) + ash) - 1
        save(residue)
        if k in ("M02.01", "M20.01"):
            if exposure != 1:
                a["removal_pct"] = 100 * (1 - 0.10027256795444209**exposure)
        elif k == "M03.18":
            geometry = (
                450
                + factor(s, "M03.08")
                + factor(s, "M03.12")
                + factor(s, "M03.13")
                + factor(s, "M03.14")
                - factor(s, "M03.15")
                - factor(s, "M03.16")
                - factor(s, "M03.17")
            )
            s["trench_nm"] = geometry + 2 * residue + factor(s, "M03.10")
    elif k in ("M03.01", "M03.12", "M05.02", "M08.01"):
        hold = v.get("oxidation_s", v.get("screen_s", 900 + extra))
        ratio = (
            (hold / {"M05.02": 1800, "M08.01": 480}.get(k, 900))
            * math.exp(0.009 * (v["temp_C"] - (850 if k == "M08.01" else 900)))
            * (v["oxygen_pct"] / 90) ** 0.65
            * tool
        )
        growth = math.sqrt(0.25 + 0.75 * ratio) - 1
        if k == "M05.02":
            a["tox_nm"] = 80 * (1 + growth + 0.016 * factor(s, "M05.01"))
            a["thermal_budget"] = ratio
        elif k == "M08.01":
            s["screen_s"] = 480 * ratio
        else:
            save((50 if k == "M03.01" else 35) * growth)
    elif k in ("M03.02", "M03.13", "M06.01", "M11.01"):
        temp = {"M03.02": 760, "M06.01": 620}.get(k, 400)
        q = film(v, temp) * tool
        if k == "M06.01":
            a["poly_nm"] = 350 * q * v["deposition_s"] / 1200
        elif k == "M11.01":
            a["ild_nm"] = 900 * q * v["deposition_s"] / 120
        else:
            save(90 * (q * (1 + extra / (1200 if k == "M03.02" else 120)) - 1))
    elif k in ("M03.07", "M03.08", "M07.06", "M13.05", "M15.05", "M17.05"):
        rate = plasma(v) * tool
        edge = pattern(s, m)
        removal = (1 + extra / 100) * rate
        if k == "M03.07":
            save(12 * (removal - 1) - 0.08 * factor(s, "M03.02"))
        elif k == "M03.08":
            save(
                450 * (removal - 1)
                + factor(s, "M03.07")
                - 0.12 * factor(s, "M03.01")
                - 12 * edge * rate
            )
        elif k == "M07.06":
            a["Lg_um"] = 10 + edge - 0.48 * (removal - 1) - 0.25 * edge * (removal - 1)
        elif k == "M13.05":
            save(0.35 * edge - 0.22 * (removal - 1))
        elif k == "M15.05":
            a["etch_factor"] = 1 + 0.13 * (rate - 1) - 0.03 * edge
            a["underlayer"] = rate**0.65
        else:
            a["pad_gain"] = rate
            a["damage_gain"] = (
                rate**1.65 * (v["nitride_s"] + v["oxide_s"]) / 265 * (1 + 0.08 * edge)
            )
    elif k in ("M03.16", "M03.17"):
        save(
            20
            * (
                (1 + extra / 90)
                * math.exp(0.018 * (v["temp_C"] - 65))
                * (v["flow_sccm"] / 100) ** 0.08
                * tool
                - 1
            )
        )
    elif "rf_W" in v and k != "M16.01":
        s[m + "_resist"] = 0.2 * pattern(s, m) - 0.7 * ((1 + extra / 75) * plasma(v) * tool - 1)
    elif "energy_keV" in v:
        projection = (
            (v["energy_keV"] / 50) ** 0.32
            * math.cos(math.radians(v["tilt_deg"]))
            / math.cos(math.radians(7))
        )
        a["dose_pct"] = (
            v["dose_pct"]
            * projection
            * (1 - 0.06 * pattern(s, m) - 0.03 * factor(s, "M04.01") * (m == "M04"))
        )
    elif k == "M03.14":
        save(
            8
            * math.tanh(
                (v["temp_C"] - 900) / 25 + extra / 30 + (v["flow_sccm"] - 100) / 500 + tool - 1
            )
        )
    elif k == "M10.01":
        a["thermal_shift"] = v["temp_C"] - 1000 + 0.003 * (v["flow_sccm"] - 100)
    elif "slurry_ml_min" in v:
        if k == "M12.01":
            a["remove_nm"] = 550 * polish(v) * v["polish_s"] / 90
        else:
            save(160 * ((1 + extra / 80) * polish(v) * tool - 1))
    elif k == "M14.01":
        gain = (v["power_W"] / 500) ** 0.23 * (5 / v["pressure_mTorr"]) ** 0.07
        a.update(
            Ti_nm=25 * gain * v["ti_s"] / 65,
            TiN_nm=80 * gain * v["tin_s"] / 100,
            AlCu_nm=1000 * gain * v["alcu_s"] / 240,
        )
    elif k == "M16.01":
        gain = plasma(v) ** 0.15 * math.exp(0.001 * (v["temp_C"] - 350))
        a.update(oxide_nm=300 * gain * v["ox_s"] / 60, nitride_nm=630 * gain * v["nit_s"] / 120)
        a["interface"] = 0.66 * plasma(v) ** 1.15 * ((v["ox_s"] + v["nit_s"]) / 180) ** 0.5
    return a


def apply(model, state, job, uid, age, s):
    k = job["step"]
    module = data.EFFECT.get(k)
    effect = job.get("tool_effect")
    tool = 1 + realism.offset(effect, age) / 100 if effect and not module else 1
    a = prepare(s, k, job["params"], tool)
    if module is None:
        return a
    a["age"] = age
    thermal = a.get("thermal_shift", 0)
    realism.inputs(job, age, a)
    if thermal and effect and effect["event"] == "TEMPERATURE":
        a["thermal_shift"] += thermal
    model.apply(s, module, state["seed"], uid, a)
    if module == 5:
        s["B5"] *= a["thermal_budget"]
    elif module == 10:
        s["Rsheet"] *= math.exp(0.04 * factor(s, "M08.08"))
        s["body"] *= math.exp(0.04 * factor(s, "M09.07"))
    elif module == 13:
        s["Rc"] *= math.exp(factor(s, "M13.05") + 0.05 * factor(s, k))
    elif module == 15:
        s["metal"] *= math.exp(0.2 * pattern(s, "M15")) * (
            1 + 0.004 * np.maximum(0, s["clear"] - a["finish_s"])
        )
    elif module == 16:
        s["D16"] = a["interface"] * math.exp(0.08 * factor(s, "M15.07"))
    elif module == 17:
        s["Damage"] *= ((s["D16"] + 0.14 * a["damage_gain"]) / (s["D16"] + 0.14)) * math.exp(
            0.07 * factor(s, "M07.08")
        )
    elif module == 18:
        # Last strip and wash happen after pad open, before pre-anneal monitor.
        change = math.exp(0.08 * factor(s, "M17.07")) - 1
        s["sspre"] += s["coef"] * s["Damage"] * change
        s["igpre"] = 0.18 + (s["igpre"] - 0.18) * (1 + change) ** 3
    if not all(np.isfinite(x).all() for x in s.values()):
        raise DomainError("MODEL_DOMAIN")
    return a
