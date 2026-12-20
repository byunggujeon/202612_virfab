"""Bounded, single-factor experiments layered on top of the signed v1 archive."""

from collections import Counter

MAX_CONDITIONS = 5
PHYSICS = "물성"
TIME = "시간만"
MAP = "계측 위치"
BOTH = "물성·시간"
# Parameter, Korean label, unit, nominal, allowed alternatives, binding.
# Each tuple is one factor. Other parameters always inherit the baseline.
FACTORS = {
    "M08.01": [("screen_s", "Screen 산화 유지", "s", 480, (450, 465, 495, 510, 540), BOTH)],
    "M03.08": [("trench_nm", "Trench 깊이", "nm", 450, (430, 440, 455, 460, 470), PHYSICS)],
    "M05.02": [("tox_nm", "Gate 산화막", "nm", 80, (81, 82, 83, 84), PHYSICS)],
    "M06.01": [("poly_nm", "Poly 두께", "nm", 350, (330, 340, 355, 360, 370), PHYSICS)],
    "M07.06": [("Lg_um", "Gate CD 목표", "µm", 10, (9.6, 9.8, 10.1, 10.2, 10.4), PHYSICS)],
    "M10.01": [("soak_s", "활성화 유지", "s", 30, (33, 36, 39, 42, 45), BOTH)],
    "M11.01": [("ild_nm", "ILD 증착 두께", "nm", 900, (860, 880, 910, 920, 940), PHYSICS)],
    "M12.01": [("remove_nm", "CMP 제거량", "nm", 550, (520, 535, 560, 565, 580), PHYSICS)],
    "M14.01": [
        ("Ti_nm", "Ti 두께", "nm", 25, (23,), PHYSICS),
        ("TiN_nm", "TiN 두께", "nm", 80, (76, 84), PHYSICS),
        ("AlCu_nm", "AlCu 두께", "nm", 1000, (980, 1020), PHYSICS),
    ],
    "M15.05": [
        ("select", "산화막 손실 배율", "ratio", 1, (0.95,), PHYSICS),
        ("main_s", "주 식각", "s", 100, (98, 102), BOTH),
        ("finish_s", "마무리 식각", "s", 122, (118, 126), BOTH),
    ],
    "M16.01": [
        ("condition", "플라즈마 손상", "enum", "POR", ("LOW",), PHYSICS),
        ("oxide_nm", "보호 산화막", "nm", 300, (290, 310), PHYSICS),
        ("nitride_nm", "보호 질화막", "nm", 630, (610, 650), PHYSICS),
    ],
    "M17.05": [
        ("condition", "플라즈마 손상", "enum", "POR", ("LOW",), PHYSICS),
        ("nitride_s", "질화막 개방", "s", 144, (140, 148), BOTH),
        ("oxide_s", "산화막 개방", "s", 121, (118, 124), BOTH),
    ],
    "M21.01": [
        ("gas", "열처리 분위기", "enum", "N2", ("FGA",), PHYSICS),
        ("soak_min", "열처리 유지", "min", 30, (25, 35), BOTH),
        ("temp_C", "균일 슬롯 온도", "°C", 400, (390, 410), PHYSICS),
    ],
    "M23.01": [("settle_ms", "Die당 추가 안정화", "ms", 0, (10, 25, 50, 75, 100), TIME)],
}
for step in ("M02.01", "M20.01"):
    FACTORS[step] = [
        ("removal_pct", "모델 입자 제거율", "%", "≈89.97", (85, 88, 92, 94, 96), PHYSICS)
    ]
for step in ("M04.02", "M08.06", "M09.05"):
    FACTORS[step] = [("dose_pct", "POR 대비 주입량", "%", 100, (95, 98, 101, 102, 105), PHYSICS)]

# Additional dwell relative to POR. Never infer an uncalibrated material response.
DWELL = {
    "FW": "세정 접촉",
    "CLN": "세정 접촉",
    "PC": "Pre-clean",
    "OX": "산화 유지",
    "LPC": "증착 유지",
    "ILD": "충전 증착",
    "EXP": "누적 노광",
    "BEX": "누적 노광",
    "DIE": "Hard mask 과식각",
    "ASH": "박리",
    "BAS": "박리",
    "RTA": "치밀화 유지",
    "CMP": "추가 연마",
    "CT": "Contact 과식각",
}
DWELL_STEP = {"M03.16": "질화막 제거", "M03.17": "Pad 산화막 제거"}
SCAN = {
    "DF": "결함 스캔",
    "OVL": "정렬 마크 판독",
    "CD": "CD 판독",
    "RS": "면저항 안정화",
    "BMT": "치수 판독",
    "BIM": "광학 스캔",
}


def factors(k, v, measured):
    if k in FACTORS:
        return FACTORS[k]
    if k in measured:
        return [("sites", "위치 수", "개", 5, (9, 13, 17, 21, 25), MAP)]
    if v["mode"] == "H":
        return []
    group = v["group"]
    if group in ("FW", "PC", "CLN") and k not in DWELL_STEP:
        return [
            ("contact_extra_s", DWELL[group] + " 추가", "s", 0, (2, 4, 6), TIME),
            ("rinse_extra_s", "린스 추가", "s", 0, (3, 5), TIME),
        ]
    if group in ("TRK", "BTK"):
        if "현상" in v["action_ko"]:
            return [
                ("develop_extra_s", "현상 추가", "s", 0, (1, 2, 3), TIME),
                ("rinse_extra_s", "현상 후 린스 추가", "s", 0, (4, 5), TIME),
            ]
        return [
            ("spin_extra_s", "회전 도포 추가", "s", 0, (1, 2), TIME),
            ("bake_extra_s", "도포 후 Bake 추가", "s", 0, (3, 4, 5), TIME),
        ]
    if group in SCAN:
        return [("extra_ms", SCAN[group] + " 추가", "ms", 0, (250, 500, 1000, 1500, 2000), TIME)]
    label = DWELL_STEP.get(k, DWELL[group])
    if group in ("EXP", "BEX"):
        return [("extra_ms", label + " 추가", "ms", 0, (100, 200, 300, 400, 500), TIME)]
    values = (15, 30, 45, 60, 90) if v["mode"] == "B" else (1, 2, 3, 4, 5)
    return [("extra_s", label + " 추가", "s", 0, values, TIME)]


def install(master):
    from .data import MEASURE

    variants = master.variants
    original = {(v["step"], v["override"]): v for v in variants.values()}
    for k, step in master.steps.items():
        for param, label, unit, nominal, options, effect in factors(k, step, MEASURE):
            for value in (nominal, *options):
                override = f"{param}={value}"
                item = original.get((k, override))
                if not item:
                    if value == nominal:
                        continue
                    key = f"{k}.{param}.{value}@1"
                    if key in variants:
                        raise ValueError(key)
                    item = variants[key] = {
                        "id": key,
                        "step": k,
                        "base": step["recipe"],
                        "unit": unit,
                        "override": override,
                        "profile": key,
                        "suggested": True,
                    }
                item.update(
                    label=label,
                    nominal=str(nominal),
                    effect=effect,
                    options=[str(x) for x in options],
                )
    if max(Counter(v["step"] for v in variants.values()).values()) > MAX_CONDITIONS:
        raise ValueError("CONDITION_LIMIT")
    if any("effect" not in v for v in variants.values()):
        raise ValueError("UNBOUND_CONDITION")
