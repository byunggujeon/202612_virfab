"""Write developer migration tables and the independent, public parameter catalog."""

import csv
import json
from collections import Counter
from virfab import parameters as p, rms
from virfab.master import Master
from tools.outputs import example_path


def table(name, records):
    with example_path(name).open("w", encoding="utf-8-sig", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=records[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(records)


def run():
    m = Master()
    sc, assets = rms.STANDARDS(m)
    example_path("parameter_catalog.json").write_text(
        json.dumps(dict(model=p.MODEL, items=list(sc.values())), indent=2, ensure_ascii=False)
        + "\n"
    )
    steps = []
    for k, s in sc.items():
        defs = s["parameter_defs"]
        steps.append(
            dict(
                step=k,
                name=s["display_name"],
                category=s["category"],
                process=s["process_type"],
                por=s["por_recipe_id"],
                tools="|".join(s["supported_tools"]),
                routes="|".join(s["supported_routes"]),
                editable=len(defs),
                keys="|".join(defs),
                splits=sum(
                    r["step_id"] == k and r["category"] == "STANDARD_SPLIT" for r in assets.values()
                ),
                binding=(
                    "물류·인계 전용"
                    if not defs
                    else "공정 제어와 물성"
                    if s["category"] == "MATERIAL_PROCESS"
                    else "관측 위치와 시간"
                    if "sites" in defs
                    else "점유 시간 전용"
                ),
                constraint=" / ".join(s["combination_constraints"]),
            )
        )
    table("rms_steps.csv", steps)
    table(
        "rms_standards.csv",
        [
            dict(
                id=r["id"],
                step=r["step_id"],
                category=r["category"],
                parameters=json.dumps(r["effective_parameters"], sort_keys=True),
                condition_hash=r["condition_hash"],
                content_hash=r["content_hash"],
            )
            for r in assets.values()
        ],
    )
    rows = []
    links = rms.legacy_links(m)
    for rid, v in sorted(m.variants.items()):
        k = v["step"]
        cls = p.classify(v)
        dest = links[rid]
        why = {
            "DERIVED_TARGET": "결과량 직접 지정",
            "EFFECT_PRESET": "효과 지정",
            "OPERATION_ONLY": "운영 시간만 변경",
            "MEASUREMENT_CONTROL": "계측 위치 수",
            "DIRECT_CONTROL": "동일 제어 키와 단위 유지",
        }[cls]
        assert dest and assets[dest]["step_id"] == k
        if cls in ("DERIVED_TARGET", "EFFECT_PRESET"):
            control = assets[dest]["diff"]
            why += " → 독립 제어 조건 " + (
                ", ".join(f"{name}={value}" for name, value in control.items()) or "POR"
            )
        rows.append(
            dict(
                step=k,
                legacy_id=rid,
                base=v["base"],
                setting=v["override"],
                effect=v["effect"],
                unit=v["unit"],
                classification=cls,
                legacy="F08|LINKED@1|LINKED@2",
                parametric=dest,
                basis=why,
            )
        )
    table("rms_mapping.csv", rows)
    print(len(steps), len(rows), Counter(r["classification"] for r in rows), len(assets))
    print(Counter(d["kind"] for s in sc.values() for d in s["parameter_defs"].values()))
    print(Counter(d["category"] for s in sc.values() for d in s["parameter_defs"].values()))
    print(Counter(s["process_type"] for s in sc.values()))
    print("Linked variants:", len({r["legacy_id"] for r in rows}))


if __name__ == "__main__":
    run()
