"""Compare M23 results on matched virtual wafers, with and without tool effects."""

import csv

from tests.scenario import Scenario
from tools.outputs import example_path


def paired(tool, enabled):
    a = Scenario("Matched", seed=101)
    try:
        if enabled:
            a.send("SET_TOOL_MODEL", tool, {"settings": {"enabled": True, "drift_pct": 1}})
        a.lot("Compare", 4)
        a.experiment("Pair", ["Compare"], tools=[tool])
        a.release("Compare")
        job = a.finish()["jobs"]["Compare/M23.01"]
        assert job["tool"] == tool
        effect = job.get("tool_effect", {})
        for wafer in a.get("yield-insights")["wafers"]:
            yield {
                "seed": 101,
                "tool": tool,
                "model_enabled": enabled,
                "uid": wafer["uid"],
                "recipe": wafer["recipe"] or "POR",
                "bias_pct": effect.get("bias_pct", 0),
                "offset_pct": round(job.get("wafer_offsets", {}).get(wafer["uid"], 0), 6),
                "valid": wafer["valid"],
                "ion_uA": round(wafer["ion_uA"], 6),
                "vth_V": round(wafer["vth_V"], 6),
                "yield_pct": wafer["yield_pct"],
            }
    finally:
        a.tmp.cleanup()


def example():
    rows = [
        r
        for tool in ("ETEST-01", "ETEST-02")
        for enabled in (False, True)
        for r in paired(tool, enabled)
    ]
    assert len(rows) == 16
    for uid in {r["uid"] for r in rows}:
        control, first, other, second = [r for r in rows if r["uid"] == uid]
        assert control["ion_uA"] == other["ion_uA"]
        assert first["ion_uA"] != second["ion_uA"]
    path = example_path("tool_effects.csv")
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print(path)


if __name__ == "__main__":
    example()
