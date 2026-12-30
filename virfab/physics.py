"""F08 response model. All arrays follow the master die_grid order."""

import hashlib
import math
from statistics import NormalDist

import numpy as np

K = 8.617333262e-5
Q = 1.602176634e-19
LEGACY_MODEL = "F08-UID@1"
MODEL = "F08-UID@2"
MODELS = (LEGACY_MODEL, MODEL)
NITRIDE_NM = 630

# M23 product limits are independent of the process model. Endpoints are inclusive.
DIE_SPEC = 2
DIE_LIMITS = {
    1: {
        "vth_V": (2.1, 2.7),
        "ss_mVdec": (None, 130),
        "ion_uA": (90, None),
        "ioff_pA": (None, 100),
        "ig_pA": (None, 10),
    },
    2: {
        "vth_V": (2.25, 2.45),
        "ss_mVdec": (None, 130),
        "ion_uA": (110, None),
        "ioff_pA": (None, 20),
        "ig_pA": (None, 10),
    },
}


class DomainError(ValueError):
    pass


def clean_threshold(params):
    # F08's default is a normal score. Target removal specifies the corresponding quantile.
    return (
        NormalDist().inv_cdf(float(params["removal_pct"]) / 100)
        if "removal_pct" in params
        else 1.28
    )


def equivalent(t, temp, activation, reference):
    return t * np.exp(-activation / K * (1 / (temp + 273.15) - 1 / (reference + 273.15)))


def etch(al, tin, ti, rate, select, main_s=100, finish_s=122):
    left = al - 500 * main_s * rate / 60
    if select not in (1, 0.95) or np.any(left <= 0) or np.any(rate <= 0):
        raise DomainError("MODEL_DOMAIN")
    clear = (left / 5 + tin / 2 + ti / 2.5) / rate
    return clear, np.maximum(0, finish_s - clear) * 0.4 * rate * select


def bin_device(vth, ss, ion, ioff, ig, *, die_spec=DIE_SPEC):
    if any(x is None or not math.isfinite(x) for x in (vth, ss, ion, ioff, ig)):
        return "HOLD", ["EXTRACTION"]
    limits = DIE_LIMITS[die_spec]
    reasons = [
        name
        for name, failed in (
            ("IG", abs(ig) > limits["ig_pA"][1]),
            ("IOFF", ioff > limits["ioff_pA"][1]),
            ("VTH", not limits["vth_V"][0] <= vth <= limits["vth_V"][1]),
            ("SS", ss > limits["ss_mVdec"][1]),
            ("ION", ion < limits["ion_uA"][0]),
        )
        if failed
    ]
    return ("FAIL" if reasons else "PASS"), reasons


def leakage(values):
    if not values:
        return None
    count = values.count("LT_0.50")
    mean = sum(v for v in values if v != "LT_0.50") / len(values)
    return [mean, mean + 0.5 * count / len(values)] if count else mean


class Model:
    def __init__(self, grid, version=MODEL):
        if version not in MODELS:
            raise DomainError("VERSION")
        self.version = version
        self.grid = grid
        self.x, self.y = np.array(grid).T / 14.7
        self.r = self.x**2 + self.y**2
        self.f = self.r - self.r.mean()
        self.e = self.r**5 - (self.r**5).mean()
        self.center = grid.index((0, 0))

    def apply(self, state, module, seed, uid, params, *, root_slot=None, hit=None):
        # Reference streams intentionally share the first W/D draw for equal k.
        def rng(k, kind):
            key = [seed, module, root_slot, k]
            if root_slot is None:
                identity = int.from_bytes(hashlib.sha256(uid.encode()).digest()[:16], "big")
                key = [seed, module, identity, k, kind, 1]
            return np.random.default_rng(key)

        def w(k):
            return rng(k, 0).standard_normal()

        def d(k):
            return rng(k, 1).standard_normal(len(self.grid))

        x, y, r, f, e = self.x, self.y, self.r, self.f, self.e
        # The archived F08 reference uses root slots and its original coefficients.
        legacy = root_slot is not None or self.version == LEGACY_MODEL
        s = state
        with np.errstate(over="raise", invalid="raise", divide="raise"):
            match module:
                case 1:
                    s.update(
                        Na15=3.5 * (1 + 0.02 * w(1) + 0.01 * f + 0.004 * d(2)), dust=d(3) > 2.35
                    )
                case 2:
                    s.update(clean_dust=s["dust"] & (d(1) > clean_threshold(params)))
                case 3:
                    s.update(
                        STI=float(s.get("trench_nm", 450)) + 4 * w(1) + 6 * f + 2 * d(2),
                        buried=s["clean_dust"],
                    )
                case 4:
                    s.update(
                        channel=0.25 * s["Na15"] / 3.5
                        + 0.75
                        * (
                            float(params.get("dose_pct", 100)) / 100
                            + 0.024 * w(1)
                            + 0.02 * x
                            + 0.012 * d(2)
                        )
                    )
                case 5:
                    tox = float(params.get("tox_nm", 80)) * (
                        1 + 0.009 * w(1) + 0.014 * f + 0.005 * d(2)
                    )
                    s.update(
                        tox=tox,
                        cox=3.9 * 8.8541878128e-14 / (tox * 1e-7),
                        B5=equivalent(1800, 900 + w(3), 3.5, 1000),
                    )
                case 6:
                    s.update(
                        poly=float(params.get("poly_nm", 350)) + 3 * w(1) + 7 * f + d(2),
                        B6=s["B5"] + equivalent(1200, 620, 3.5, 1000),
                    )
                case 7:
                    pattern = np.zeros(len(r), dtype=int)
                    if hit is not None:
                        pattern[hit] = 1
                    s.update(
                        Lg=float(params.get("Lg_um", 10))
                        + 0.07 * w(1)
                        + 0.12 * f
                        + 0.004 * (s["poly"] - 350)
                        + 0.058 * d(2)
                        + 3.5 * pattern,
                        pattern_hit=pattern,
                    )
                case 8:
                    s.update(
                        nplus=float(params.get("dose_pct", 100)) / 100 + 0.025 * w(1) + 0.01 * d(2),
                        B8=s["B6"] + equivalent(float(s.get("screen_s", 480)), 850, 3.5, 1000),
                    )
                case 9:
                    s.update(
                        pplus=float(params.get("dose_pct", 100)) / 100 + 0.025 * w(1) + 0.01 * d(2)
                    )
                case 10:
                    temp = 1000 + w(1) + 2 * f + params.get("thermal_shift", 0)
                    t = float(params.get("soak_s", 30))
                    h = equivalent(t, temp, 3.5, 1000)
                    active = 1 - np.exp(-equivalent(t, temp, 2.1, 1000) / 13)
                    s.update(
                        Bch=s["B8"] + h,
                        active=active,
                        Leff=s["Lg"] - 0.32 * np.sqrt(h / 30),
                        Rsheet=35 / (active * s["nplus"]),
                        body=1 / (active * s["pplus"]),
                    )
                case 11:
                    s.update(ILD=float(params.get("ild_nm", 900)) + 6 * w(1) + 7 * f + 4 * d(2))
                case 12:
                    s.update(
                        cap=s["ILD"]
                        - float(params.get("remove_nm", 550))
                        - 5 * w(1)
                        + 8 * f
                        - 3 * d(2)
                    )
                case 13:
                    s.update(
                        Rc=19 * (1 + 0.001 * (s["cap"] - 350) + 0.03 * d(1)) * np.sqrt(s["body"])
                    )
                case 14:
                    s.update(
                        Al=float(params.get("AlCu_nm", 1000))
                        + 3 * w(1)
                        + 20 * f
                        + 7 * x
                        + 9 * e
                        + 2.2 * d(2),
                        TiN=float(params.get("TiN_nm", 80)) + 0.7 * w(3) + 4 * f + 0.7 * d(4),
                        Ti=float(params.get("Ti_nm", 25)) + 0.3 * w(5) + 1.4 * f + 0.28 * d(6),
                    )
                case 15:
                    age = params["age"]
                    if not 0 <= age < 127:
                        raise DomainError("PM_REQUIRED")
                    g = 0.00060 * (age - 88) - 0.007 * np.exp(-age / 4)
                    rate = 1 + 0.002 * w(1) - 0.017 * f - 0.006 * y - 0.012 * e + 0.002 * d(2) + g
                    if "etch_factor" in params:
                        rate *= params["etch_factor"]
                        residual = s["Al"] - 500 * params["main_s"] * rate / 60
                        # The endpoint may be reached in the main stage. Carry surplus time forward.
                        clear = (np.maximum(residual, 0) / 5 + s["TiN"] / 2 + s["Ti"] / 2.5) / rate
                        clear += np.minimum(residual, 0) * 60 / (500 * rate)
                        loss = (
                            np.maximum(0, params["finish_s"] - clear)
                            * 0.4
                            * rate
                            * params["underlayer"]
                        )
                    else:
                        clear, loss = etch(
                            s["Al"],
                            s["TiN"],
                            s["Ti"],
                            rate,
                            float(params.get("select", 1)),
                            int(params.get("main_s", 100)),
                            int(params.get("finish_s", 122)),
                        )
                    if int(params.get("finish_s", 122)) != 122:
                        s["finish_s"] = int(params["finish_s"])
                    s.update(
                        clear=clear,
                        loss=loss,
                        margin=s["cap"] - loss,
                        metal=4000 / s["Al"],
                        loss_obs=loss + 0.12 + 0.045 * w(3) + 0.18 * d(4),
                    )
                case 16:
                    a = int(params.get("condition", "POR") == "POR")
                    s.update(
                        por16=a,
                        D16=0.3 + 0.6 * a if legacy else 0.52 + 0.14 * a,
                        ox=float(params.get("oxide_nm", 300)) + 3 * w(1) + 4 * f + d(2),
                        nit=float(params.get("nitride_nm", NITRIDE_NM)) + 4 * w(3) + 6 * f + d(4),
                    )
                case 17:
                    b = int(params.get("condition", "POR") == "POR")
                    oxide = s["ox"] - (int(params.get("nitride_s", 144)) - s["nit"] / 5)
                    pad = (
                        float(params.get("oxide_s", 121)) * params.get("pad_gain", 1) - oxide / 3
                    ) * 0.2
                    # Residual interface traps, including a deposition/etch interaction.
                    etch_load, interaction, common = (
                        (0.4, 0.2, 0.035) if legacy else (0.12, 0.02, 0.015)
                    )
                    damage = (s["D16"] + etch_load * b + interaction * s["por16"] * b) * (
                        1 + common * w(1) + 0.05 * f + 0.04 * d(2)
                    )
                    s.update(
                        Damage=damage,
                        pad=pad,
                        Rs=s["Rsheet"] + s["Rc"] + s["metal"] + 2 * pad / 5.4,
                    )
                case 18:
                    c = 1000 * np.log(10) * K * 298.15 * Q * 1e11 / s["cox"]
                    ch = s["channel"] * (s["Bch"] / 90) ** (-0.08)
                    common, local, fixed = (0.75, 0.6, 0.5) if legacy else (0.30, 2.05, 0.417)
                    base = 108 + common * w(1) + 0.85 * r + local * d(2)
                    charge = 1.5e10 * s["Damage"] * Q / s["cox"]
                    vt = (
                        2.4
                        + 0.55 * np.sqrt(0.72) * (np.sqrt(ch) * s["tox"] / 80 - 1)
                        + 0.012 * w(3)
                        + 0.018 * d(4)
                        - charge
                    )
                    s.update(
                        charge=charge,
                        coef=c,
                        sspre=base + c * (fixed + s["Damage"]),
                        vtpre=vt,
                        # Empirical trap-assisted leakage (pA) before passivation.
                        igpre=0.18
                        + (0.88 * s["Damage"] if legacy else 7.4 * (s["Damage"] / 0.8) ** 3),
                    )
                case 19:
                    surface = d(1) > 2.8
                    s.update(inspection=s["pattern_hit"] + surface, surface19=surface)
                case 20:
                    s.update(surface20=s["surface19"] & (d(1) > clean_threshold(params)))
                case 21:
                    temp = float(params.get("temp_C", 400)) - 1.2 * r + 0.2 * x
                    h = equivalent(int(params.get("soak_min", 30)), temp, 0.55, 400)

                    def recovery(a, b):
                        return 1 - np.exp(-h * (a if params.get("gas", "N2") == "FGA" else b))

                    # Finite hydrogen supply: more residual traps reduce FGA effectiveness.
                    fga_rate = (
                        0.05
                        if legacy
                        else 0.01 + 0.005 * (0.8 / np.maximum(s["Damage"], 0.45)) ** 3
                    )
                    factor = recovery(fga_rate, 0.01)
                    traps = 0.88 * s["Damage"] if legacy else s["igpre"] - 0.18
                    ig = 0.18 + traps * (1 - recovery(0.018, 0.005))
                    s.update(
                        recovery=factor,
                        Bpass=h,
                        sspost=s["sspre"] - s["coef"] * s["Damage"] * factor,
                        vtpost=s["vtpre"] + s["charge"] * recovery(0.021, 0.012),
                        igpost=ig * np.exp(0.4 * d(1) - 0.03 * (s["tox"] - 80) + 3.5 * s["buried"]),
                    )
                case 23:
                    mob = (1 - 0.001 * (s["STI"] - 450) + 0.022 * w(1) + 0.035 * d(2)) / (
                        1 + 0.025 * s["Damage"] * (1 - s["recovery"])
                    )
                    s.update(
                        beta=445 * mob * s["cox"] * 15 / s["Leff"],
                        off=8 * np.exp(0.75 * d(3) + 2 * s["surface20"]),
                    )
                case _:
                    raise DomainError("UNKNOWN_MODULE")
        for field, values in s.items():
            if not np.isfinite(values).all() or (
                field
                in ("Leff", "tox", "STI", "cap", "Al", "Ti", "TiN", "ox", "nit", "poly", "ILD")
                and np.any(values <= 0)
            ):
                raise DomainError("MODEL_DOMAIN: " + field)


VG = np.arange(201) * 0.025


def current(s, vg, vd, vsb=0, index=slice(None)):
    def column(key):
        return s[key][index, None]

    rs = column("Rs")
    scale = 2 * (column("sspost") - 2.4) / (1000 * np.log(10))
    v0 = column("vtpost") - 0.127
    lam = 0.12 / column("Leff")
    beta = column("beta")
    off = column("off")
    previous = 0
    for _ in range(7):
        u = np.maximum(0, vd - previous * 2.08 * rs)
        g = (
            vg
            - previous * rs
            - v0
            - 0.55 * (np.sqrt(0.72 + vsb + previous * rs) - np.sqrt(0.72))
            + 0.002 * (u - 0.05)
        )
        high = scale * np.logaddexp(0, g / scale)
        low = scale * np.logaddexp(0, (g - u) / scale)
        value = 0.5 * beta * (high**2 - low**2) * (1 + lam * u) + off * 1e-12 * u / 5
        error = np.abs(value - previous)
        previous = value
    return np.where(error < 1e-10, value, np.nan)


def extract(curve):
    cross = np.flatnonzero(curve >= 150e-9)
    if not len(cross) or not cross[0] or not np.isfinite(curve).all():
        return None, None
    i = cross[0]
    vt = np.interp(150e-9, curve[i - 1 : i + 1], VG[i - 1 : i + 1])
    signal = (curve - curve[0]) / 1.5
    mask = (signal >= 10e-12) & (signal <= 300e-12)
    x = np.log10(signal[mask])
    if len(x) < 6 or np.ptp(x) < 1:
        return vt, None
    x -= x.mean()
    y = VG[mask] - VG[mask].mean()
    if (x @ y) ** 2 < 0.995 * (x @ x) * (y @ y):
        return vt, None
    return vt, 1000 * (x @ y) / (x @ x)


def devices(s, grid, *, reference=False, failed=(), die_spec=DIE_SPEC):
    curves = current(s, VG, 0.05)
    high = current(s, np.array([5.0, 0.0]), 5)
    records = []
    for i, point in enumerate(grid):
        vt, ss = extract(curves[i])
        raw = (vt, ss, high[i, 0] * 1e6, high[i, 1] * 1e12, s["igpost"][i])
        values = [
            round(float(v), n) if v is not None and np.isfinite(v) else None
            for v, n in zip(raw, (6, 4, 5, 5, 5))
        ]
        status, reasons = bin_device(*(values if reference else raw), die_spec=die_spec)
        if point in failed:
            status, reasons, values = "HOLD", ["CONTACT"], [None] * 5
        record = dict(zip(("vth_V", "ss_mVdec", "ion_uA", "ioff_pA", "ig_pA"), values))
        for key in ("ioff_pA", "ig_pA"):
            if record[key] is not None and abs(record[key]) < 0.5:
                record[key] = "LT_0.50"
        records.append(dict(record, die_x=point[0], die_y=point[1], bin=status, reasons=reasons))
    return records, curves


def particle_scan(seed, kind):
    """Return simulation causes and independent inspection records separately."""
    rng = np.random.default_rng(seed)

    def position(distribution):
        while True:
            if distribution == "PATCH":
                x, y = rng.normal((68, 57), (15, 13))
            elif distribution == "LINE":
                x = rng.uniform(-112, 112)
                y = 0.52 * x - 32 + rng.normal(0, 2.2)
            elif distribution in ("UNIFORM", "EDGE"):
                lo, hi = (121, 146) if distribution == "EDGE" else (0, 147)
                radius = math.sqrt(rng.uniform(lo**2, hi**2))
                angle = rng.uniform(0, 2 * math.pi)
                x, y = radius * math.cos(angle), radius * math.sin(angle)
            else:
                raise DomainError("DISTRIBUTION")
            if math.hypot(x, y) <= 147:
                return x, y

    causes, observations = [], []
    for i in range(140):
        x, y = position("UNIFORM" if i < 40 else kind)
        diameter = rng.lognormal(math.log(0.8), 0.42)
        hit = rng.random() < 0.95 / (1 + math.exp(-9 * (diameter - 0.6)))
        causes.append({"x_mm": x, "y_mm": y, "d_um": diameter, "detected": hit})
        if hit:
            observations.append(
                {"x_mm": x + rng.normal(0, 0.16), "y_mm": y + rng.normal(0, 0.16), "source": i}
            )
    for _ in range(rng.poisson(3)):
        x, y = position("UNIFORM")
        observations.append({"x_mm": x, "y_mm": y, "source": None})
    return causes, observations
