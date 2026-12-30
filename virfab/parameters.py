"""Public equipment envelopes for a simulated line. No response coefficients."""

from decimal import Decimal

from . import data
from .commands import digest, require

MODEL = "PARAMETRIC@1"
VERSION = "NMOS_01.controls@1"
DEVICE = "NMOS_01"
TYPES = {
    "OX GOX": "OXIDATION",
    "LPC POLY ILD PSV PVD": "DEPOSITION",
    "EXP BEX": "EXPOSURE",
    "DIE SIE GTE CT MET PAD": "ETCH",
    "ASH BAS": "STRIP",
    "FW CLN PC": "CLEAN",
    "IMP": "IMPLANT",
    "RTA FGA": "ANNEAL",
    "CMP": "CMP",
    "ETEST": "ELECTRICAL",
}


def process(k, t):
    if t["mode"] == "H":
        return "LOGISTICS"
    if k in ("M03.16", "M03.17"):
        return "WET_ETCH"
    if t["group"] in ("TRK", "BTK"):
        return "DEVELOP" if "현상" in t["action_ko"] else "COAT_BAKE"
    return next((v for groups, v in TYPES.items() if t["group"] in groups.split()), "METROLOGY")


# (key, unit, nominal, lower, upper, increment). Times with 'extra' are signed deltas.
RF = [("rf_W", "W", 300, 210, 390, 1), ("pressure_mTorr", "mTorr", 40, 30, 55, 1)]
EXTRA = ("extra_s", "s", 0, -5, 12, 1)
TEMP = ("temp_C", "°C", 65, 50, 80, 1)
PRESS = ("pressure_Torr", "Torr", 1, 0.8, 1.2, 0.01)
FLOW = ("flow_sccm", "sccm", 100, 80, 120, 1)
POWER = ("power_W", "W", 500, 425, 575, 1)
OX = ("oxygen_pct", "%", 90, 80, 100, 0.5)
CLEAN = [("contact_extra_s", "s", 0, -5, 10, 1), ("rinse_extra_s", "s", 0, -4, 10, 1), TEMP]
FILM = [("temp_C", "°C", 400, 375, 425, 1), PRESS, FLOW]
CMP = [
    ("load_kPa", "kPa", 25, 22, 28, 0.1),
    ("speed_rpm", "rpm", 80, 74, 86, 1),
    ("slurry_ml_min", "mL/min", 180, 160, 200, 1),
]
COMMON = {
    "OXIDATION": [("extra_s", "s", 0, -60, 120, 1), ("temp_C", "°C", 900, 880, 920, 1), OX],
    "DEPOSITION": [EXTRA, *FILM],
    "COAT_BAKE": [
        ("spin_extra_s", "s", 0, -2, 5, 1),
        ("rpm", "rpm", 3000, 2600, 3400, 10),
        ("bake_extra_s", "s", 0, -5, 10, 1),
        ("bake_C", "°C", 100, 90, 110, 1),
    ],
    "EXPOSURE": [
        ("dose_mJ_cm2", "mJ/cm²", 100, 85, 115, 0.5),
        ("focus_um", "µm", 0, -1, 1, 0.05),
        ("extra_ms", "ms", 0, -250, 600, 10),
    ],
    "DEVELOP": [
        ("develop_extra_s", "s", 0, -4, 8, 1),
        ("rinse_extra_s", "s", 0, -4, 10, 1),
        ("temp_C", "°C", 23, 21, 25, 0.1),
    ],
    "ETCH": [EXTRA, *RF, ("bias_V", "V", 100, 80, 120, 1)],
    "STRIP": [EXTRA, *RF],
    "WET_ETCH": [EXTRA, TEMP, FLOW],
    "CLEAN": CLEAN,
    "IMPLANT": [
        ("dose_pct", "%", 100, 92, 108, 0.1),
        ("energy_keV", "keV", 50, 40, 60, 0.5),
        ("tilt_deg", "°", 7, 3, 11, 0.1),
    ],
    "ANNEAL": [EXTRA, ("temp_C", "°C", 900, 875, 925, 1), FLOW],
    "CMP": [EXTRA, *CMP],
    "METROLOGY": [("extra_ms", "ms", 0, 0, 3000, 10)],
    "ELECTRICAL": [("settle_ms", "ms", 0, 0, 150, 1)],
    "LOGISTICS": [],
}
SPECIAL = {
    "M03.02": [("extra_s", "s", 0, -60, 120, 1), ("temp_C", "°C", 760, 740, 780, 1), PRESS, FLOW],
    "M05.02": [("oxidation_s", "s", 1800, 1620, 1980, 1), ("temp_C", "°C", 900, 890, 910, 1), OX],
    "M06.01": [
        ("deposition_s", "s", 1200, 1120, 1280, 1),
        ("temp_C", "°C", 620, 605, 635, 1),
        PRESS,
        FLOW,
    ],
    "M08.01": [("screen_s", "s", 480, 420, 540, 1), ("temp_C", "°C", 850, 830, 870, 1), OX],
    "M10.01": [("soak_s", "s", 30, 20, 48, 1), ("temp_C", "°C", 1000, 980, 1020, 1), FLOW],
    "M11.01": [("deposition_s", "s", 120, 114, 126, 1), *FILM],
    "M12.01": [("polish_s", "s", 90, 83, 97, 1), *CMP],
    "M14.01": [
        ("ti_s", "s", 65, 62, 68, 1),
        ("tin_s", "s", 100, 96, 104, 1),
        ("alcu_s", "s", 240, 234, 246, 1),
        POWER,
        ("pressure_mTorr", "mTorr", 5, 4, 6, 0.1),
    ],
    "M15.05": [
        ("main_s", "s", 100, 94, 104, 1),
        ("finish_s", "s", 122, 110, 136, 1),
        *RF,
        ("bias_V", "V", 100, 80, 120, 1),
    ],
    "M16.01": [
        ("ox_s", "s", 60, 56, 64, 1),
        ("nit_s", "s", 120, 114, 126, 1),
        *RF,
        ("temp_C", "°C", 350, 325, 375, 1),
    ],
    "M17.05": [
        ("nitride_s", "s", 144, 136, 152, 1),
        ("oxide_s", "s", 121, 115, 127, 1),
        *RF,
        ("bias_V", "V", 100, 80, 120, 1),
    ],
    "M21.01": [
        ("soak_min", "min", 30, 20, 40, 1),
        ("temp_C", "°C", 400, 375, 425, 1),
        ("gas", None, "N2", ["N2", "FGA"], None, None),
    ],
}
LABELS = {
    "rf_W": "RF 전력",
    "pressure_mTorr": "챔버 압력",
    "pressure_Torr": "챔버 압력",
    "flow_sccm": "공정 가스 유량",
    "power_W": "타깃 전력",
    "oxygen_pct": "산소 비율",
    "spin_extra_s": "도포 시간 차이",
    "bake_extra_s": "Bake 시간 차이",
    "bake_C": "Bake 온도",
    "extra_ms": "추가 점유 시간",
    "extra_s": "처리 시간 차이",
    "rpm": "회전 속도",
    "dose_mJ_cm2": "노광량",
    "focus_um": "초점 오프셋",
    "contact_extra_s": "접촉 시간 차이",
    "rinse_extra_s": "린스 시간 차이",
    "develop_extra_s": "현상 시간 차이",
    "temp_C": "온도 설정",
    "dose_pct": "POR 대비 주입량",
    "energy_keV": "주입 에너지",
    "tilt_deg": "주입 경사각",
    "soak_s": "유지 시간",
    "soak_min": "유지 시간",
    "load_kPa": "헤드 압력",
    "speed_rpm": "연마 회전 속도",
    "slurry_ml_min": "슬러리 유량",
    "sites": "측정 위치 수",
    "gas": "열처리 분위기",
    "settle_ms": "Die당 추가 안정화 시간",
    "oxidation_s": "산화 시간",
    "deposition_s": "증착 시간",
    "screen_s": "Screen 산화 시간",
    "polish_s": "연마 시간",
    "ti_s": "Ti 증착 시간",
    "tin_s": "TiN 증착 시간",
    "alcu_s": "AlCu 증착 시간",
    "main_s": "주 식각 시간",
    "finish_s": "마무리 식각 시간",
    "bias_V": "바이어스",
    "ox_s": "산화막 증착 시간",
    "nit_s": "질화막 증착 시간",
    "nitride_s": "질화막 식각 시간",
    "oxide_s": "산화막 식각 시간",
}


def definition(k, t, typ):
    specs = SPECIAL.get(k, COMMON[typ])
    if k in data.MEASURE:
        specs = [("sites", "개", 5, 5, 25, 4)]
    met = typ in ("METROLOGY", "ELECTRICAL")
    category = "MEASUREMENT_CONTROL" if met else "PROCESS_CONTROL"
    defs = {}
    for key, unit, por, low, high, res in specs:
        kind = "ENUM" if res is None else ("DECIMAL" if res < 1 else "INTEGER")
        domain = {"values": low} if kind == "ENUM" else dict(min=low, max=high, resolution=res)
        label = LABELS[key]
        if typ == "EXPOSURE" and key == "extra_ms":
            label = "노광 시간 차이"
        if typ == "WET_ETCH" and key == "flow_sccm":
            label = "약액 공급 유량"
        defs[key] = dict(
            key=key,
            label=label,
            description=t["action_ko"]
            + " · "
            + label
            + (" (POR 대비 추가 시간)" if "extra" in key else " 설정"),
            unit=unit,
            kind=kind,
            por_value=por,
            editable=True,
            domain=domain,
            category=category if not (met and key != "sites") else "OPERATION_CONTROL",
            default_behavior="INHERIT_BASE",
            capability_ref=t["group"] + "@1",
        )
    return defs


def schema(m, k):
    require(isinstance(k, str) and k in m.steps, "UNKNOWN_STEP")
    t = m.steps[k]
    typ = process(k, t)
    defs = definition(k, t, typ)
    group = (
        "LOGISTICS"
        if not defs
        else ("METROLOGY" if typ in ("METROLOGY", "ELECTRICAL") else "MATERIAL_PROCESS")
    )
    sc = dict(
        model=MODEL,
        master_rev=m.version,
        device_id=DEVICE,
        recipe_schema_version=VERSION,
        step_id=k,
        module_id=t["module"],
        display_name=t["action_ko"],
        process_type=typ,
        category=group,
        por_recipe_id="P-" + k + "@1",
        supported_tools=t["choices"].split("|"),
        capability_ref=t["group"] + "@1",
        supported_routes=[p for p, v in m.flows.items() if k in v],
        dynamic_recipe_enabled=bool(defs),
        unavailable_reason=None if defs else "물류·재편·인계 전용",
        parameter_defs=defs,
        combination_constraints=["rf_W <= 350 or pressure_mTorr >= 35"] if "rf_W" in defs else [],
    )
    return sc | {"schema_hash": digest(sc)}


def nominal(sc):
    return {k: v["por_value"] for k, v in sc["parameter_defs"].items()}


def normalize(sc, base, changes):
    require(sc["dynamic_recipe_enabled"] and sc["supported_tools"] != [""], "RECIPE_INCOMPATIBLE")
    defs = sc["parameter_defs"]
    require(isinstance(changes, dict) and set(base) == set(defs), "FIELD")
    result = {}
    for k, x in (base | changes).items():
        require(k in defs, "UNKNOWN_PARAMETER", parameter=k)
        spec = defs[k]
        domain = spec["domain"]
        if isinstance(x, dict):
            require(set(x) == {"value", "unit"} and x["unit"] == spec["unit"], "UNIT", parameter=k)
            x = x["value"]
        if spec["kind"] == "ENUM":
            require(x in domain["values"], "ENUM", parameter=k)
        else:
            require(type(x) in (int, float), "TYPE", parameter=k)
            n = Decimal(str(x))
            require(
                n.is_finite() and Decimal(str(domain["min"])) <= n <= Decimal(str(domain["max"])),
                "PARAMETER_RANGE",
                parameter=k,
            )
            require(
                (n - Decimal(str(domain["min"]))) % Decimal(str(domain["resolution"])) == 0,
                "PARAMETER_RESOLUTION",
                parameter=k,
            )
            x = int(n) if n == int(n) else float(n)
        result[k] = x
    require(result.get("rf_W", 0) <= 350 or result["pressure_mTorr"] >= 35, "PARAMETER_COMBINATION")
    return result


def classify(v):
    key, _ = v["override"].split("=")
    if key in ("select", "condition"):
        return "EFFECT_PRESET"
    if key.endswith("_nm") or key in ("removal_pct", "Lg_um"):
        return "DERIVED_TARGET"
    if key == "sites":
        return "MEASUREMENT_CONTROL"
    if key == "settle_ms" or (
        key == "extra_ms"
        and v["step"] not in ("M03.04", "M07.02", "M08.03", "M09.03", "M13.02", "M15.02", "M17.02")
    ):
        return "OPERATION_ONLY"
    return "DIRECT_CONTROL"


def mapping(sc, v):
    key, x = v["override"].split("=")
    if key not in sc["parameter_defs"]:
        return None
    val = x if key == "gas" else float(x)
    return normalize(sc, nominal(sc), {key: val})


# Independent equipment splits for the base Master. The old level is a search
# alias only. Never pass an outcome or reverse-fit a yield to the model.
# Dwell sweeps use the POR grid, in the direction of the process change.
# M16/M17 use the existing full-flow RF and bias experiment in test_rms.
SPLIT_SERIES = {
    "M02.01": [("removal_pct", "contact_extra_s", (85, 88, 92, 94, 96), (-4, -2, 2, 4, 6))],
    "M03.08": [("trench_nm", "extra_s", (430, 440, 455, 460, 470), (-4, -2, 1, 2, 4))],
    "M05.02": [("tox_nm", "oxidation_s", (80, 81, 82, 83, 84), (1800, 1845, 1890, 1935, 1980))],
    "M06.01": [
        ("poly_nm", "deposition_s", (330, 340, 355, 360, 370), (1140, 1170, 1215, 1230, 1260))
    ],
    "M07.06": [("Lg_um", "extra_s", (9.6, 9.8, 10.1, 10.2, 10.4), (8, 4, -1, -2, -4))],
    "M11.01": [("ild_nm", "deposition_s", (860, 880, 910, 920, 940), (114, 117, 121, 123, 126))],
    "M12.01": [("remove_nm", "polish_s", (520, 535, 560, 565, 580), (84, 87, 92, 93, 96))],
    "M14.01": [
        ("Ti_nm", "ti_s", (23,), (62,)),
        ("TiN_nm", "tin_s", (76, 84), (96, 104)),
        ("AlCu_nm", "alcu_s", (980, 1020), (234, 246)),
    ],
    "M15.05": [("select", "rf_W", (0.95,), (280,))],
    "M16.01": [
        ("condition", "rf_W", ("LOW",), (280,)),
        ("oxide_nm", "ox_s", (290, 310), (58, 62)),
        ("nitride_nm", "nit_s", (610, 650), (116, 124)),
    ],
    "M17.05": [("condition", "bias_V", ("LOW",), (92,))],
    "M20.01": [("removal_pct", "contact_extra_s", (85, 88, 92, 94, 96), (-4, -2, 2, 4, 6))],
}


def control_splits(sc):
    for key, control, old, levels in SPLIT_SERIES.get(sc["step_id"], ()):
        for label, value in zip(old, levels, strict=True):
            yield f"{key}={label}", normalize(sc, nominal(sc), {control: value})


def legacy_links(m, schemas, standards):
    """Cross-reference by full controls, independent of Split numbering and labels."""
    index = {(r["step_id"], digest(r["effective_parameters"])): r["id"] for r in standards.values()}
    links = {t["recipe"]: schemas[k]["por_recipe_id"] for k, t in m.steps.items()}
    alternatives = {k: dict(control_splits(sc)) for k, sc in schemas.items()}
    for key, v in m.variants.items():
        step = v["step"]
        values = mapping(schemas[step], v)
        if values is None:
            values = alternatives[step].get(v["override"])
        links[key] = index.get((step, digest(values))) if values is not None else None
    return links


def record(sc, values, ident, category, base=None):
    meta = {
        k: sc[k]
        for k in (
            "device_id",
            "master_rev",
            "model",
            "step_id",
            "recipe_schema_version",
            "schema_hash",
            "supported_tools",
            "capability_ref",
        )
    }
    meta.update(effective_parameters=values)
    return dict(
        **meta,
        condition_hash=digest(meta),
        id=ident,
        family=ident.split("@")[0],
        revision=int(ident.split("@")[1]),
        category=category,
        por_recipe_id=sc["por_recipe_id"],
        base=base,
        diff={k: v for k, v in values.items() if v != sc["parameter_defs"][k]["por_value"]},
    )


def standards(m, *, extended=True):
    # Deterministic, versioned built-ins. Match by control meaning, never by response.
    schemas = {k: schema(m, k) for k in m.steps}
    result = {}

    def add(sc, values, ident, category):
        r = record(sc, values, ident, category)
        r.update(name=ident, scope="STANDARD", policy="MASTER", author="SYSTEM")
        r.update(content_hash=digest(r), status="RELEASED", rev=1)
        result[ident] = r

    for k, sc in schemas.items():
        add(sc, nominal(sc), sc["por_recipe_id"], "POR")
        levels = []
        for v in m.variants.values():
            if v["step"] != k:
                continue
            values = mapping(sc, v)
            if values and values != nominal(sc) and values not in levels:
                levels.append(values)
        # For a new process without transferable controls use an interior equipment level.
        if not levels and sc["parameter_defs"]:
            key, p = next(iter(sc["parameter_defs"].items()))
            step = p["domain"]["resolution"]
            levels = [normalize(sc, nominal(sc), {key: p["por_value"] + step * i}) for i in (-2, 2)]
        for i, val in enumerate(levels, 1):
            add(sc, val, f"S-{k}-{i}@1", "STANDARD_SPLIT")
        if extended:
            # Keep every original ID, hash and position within its series.
            for i, (_, val) in enumerate(control_splits(sc), 1):
                if val != nominal(sc) and val not in levels:
                    add(sc, val, f"S-{k}-C{i}@1", "STANDARD_SPLIT")
                    levels.append(val)
    return schemas, result
