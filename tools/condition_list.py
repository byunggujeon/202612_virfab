"""Export the same condition choices used by the default Fab."""

import csv
from pathlib import Path

from virfab.conditions import BOTH, MAP, TIME
from virfab.master import Master


def export(path):
    m = Master()
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.writer(file)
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
            ]
        )
        for key, step in m.steps.items():
            baseline = [key, step["action_ko"], step["recipe"]]
            items = [v for v in m.variants.values() if v["step"] == key]
            if not items:
                writer.writerow([*baseline, "", "", "", "", "", "POR 전용", "물류·인계", "", ""])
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
                    note += " · P2 적용 가능" if item["id"] == "M15.SELECT@1" else " · P2 제외"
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
                    ]
                )


if __name__ == "__main__":
    export(Path(__file__).resolve().parents[1] / "conditions.csv")
