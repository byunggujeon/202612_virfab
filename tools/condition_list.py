"""Export the same condition choices used by the default Fab."""

import csv
from pathlib import Path

from virfab.conditions import BOTH, MAP, TIME
from virfab.master import Master
from virfab.response import BOUND, STRIPS


def review(step, effect):
    if step in STRIPS.values():
        return "추가 박리 후 잔사 감소 가정 · 후속 세정 민감도"
    if effect != TIME or step in BOUND:
        return ""
    if step == "M23.01":
        return "전기 시험 안정화 · 정착 오차 데이터 필요"
    if step in {"M04.03", "M06.03"}:
        return "면저항 안정화 · 반복 측정 분산 데이터 필요"
    return "광학 검사·판독 · 검출률 또는 판독 오차 데이터 필요"


def export(path):
    m = Master()
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(
            [
                "Step",
                "공정",
                "기본 Recipe",
                "실험 Recipe",
                "변경 항목",
                "기본값",
                "실험값",
                "단위",
                "반영 범위",
                "적용 기준",
                "출처",
                "override",
                "LINKED@1 반영 범위",
                "LINKED@2 반영 범위",
                "시간 전용 조건 검토",
            ]
        )
        for key, step in m.steps.items():
            baseline = [key, step["action_ko"], step["recipe"]]
            items = [v for v in m.variants.values() if v["step"] == key]
            if not items:
                writer.writerow(
                    [
                        *baseline,
                        "",
                        "",
                        "",
                        "",
                        "",
                        "POR 전용",
                        "물류·인계",
                        "",
                        "",
                        "POR 전용",
                        "POR 전용",
                        "",
                    ]
                )
                continue
            for item in items:
                param, value = item["override"].split("=")
                effect = item["effect"]
                note = "F08 물성 계산, 기본 점유 시간"
                if effect == TIME:
                    unit = "회차" if step["mode"] == "B" else "Wafer"
                    if param == "settle_ms":
                        unit = "Die"
                    note = unit + "당 추가 점유 시간"
                elif effect == BOTH:
                    note = "F08 물성 계산 및 유지·처리 시간"
                elif effect == MAP:
                    note = "기존 5점 포함, 기본 점유 시간"
                if item["id"] == "GOX80@1":
                    note = "기본 POR와 동일한 비교용 개정"
                if key.startswith("M15"):
                    note += (
                        " · P2 적용 가능"
                        if item["id"] == "M15.SELECT@1"
                        else " · P2 제외"
                    )
                source = "시뮬레이션 제안" if item.get("suggested") else "v1.0 원본"
                writer.writerow(
                    [
                        *baseline,
                        item["id"],
                        item["label"],
                        item["nominal"],
                        value,
                        item["unit"],
                        effect,
                        note,
                        source,
                        item["override"],
                        BOTH if effect == TIME and key in BOUND else effect,
                        BOTH
                        if key in STRIPS.values() or (effect == TIME and key in BOUND)
                        else effect,
                        review(key, effect),
                    ]
                )


if __name__ == "__main__":
    export(Path(__file__).resolve().parents[1] / "conditions.csv")
