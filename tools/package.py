"""Build and smoke-test a source distribution without accounts or run data."""

import csv
import hashlib
import io
import subprocess
import sys
import tempfile
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
FILES = (
    "README.md",
    ".python-version",
    "pyproject.toml",
    "uv.lock",
    "main.py",
    "Virtual_Fab_Spec_v1.0.md",
    "Virtual_Fab_Spec_v1.0.zip",
    "docs/ADMIN.md",
    "docs/RMS.md",
    "docs/RMS_VALIDATION.md",
    "docs/RESEARCH_API.md",
    "results/examples/parameter_catalog.json",
    "results/examples/rms_mapping.csv",
    "results/examples/rms_standards.csv",
    "results/examples/rms_steps.csv",
    "results/tests/acceptance-rms.csv",
    "results/tests/endurance-rms.csv",
    "results/tests/rms_checks.txt",
    "results/tests/rms_http.json",
    "results/tests/rms_requests.json",
    "results/tests/rms_acceptance.csv",
    "tools/research_client.py",
    "tools/rms_catalog.py",
    "tools/rms_migration_check.py",
    "docs/API.md",
    "docs/API-commands.md",
    "docs/DISPATCH.md",
    "docs/ELECTRICAL.md",
    "docs/FAB.md",
    "docs/REALISM.md",
    "docs/INSIGHTS.md",
    "docs/IMPROVEMENT.md",
    "docs/ENGINEER.md",
    "docs/EXPERIMENTS.md",
    "docs/HISTORY.md",
    "docs/IMPLEMENTATION.md",
    "docs/INLINE.md",
    "docs/INTAKE.md",
    "docs/OPERATIONS.md",
    "docs/OPTIMIZATION.md",
    "docs/RESEARCH.md",
    "docs/SCREENS.md",
    "docs/VALIDATION.md",
    "docs/WORKSPACE.md",
    "docs/screens/board.png",
    "docs/screens/desk.png",
    "docs/screens/dispatch.png",
    "docs/screens/electrical.png",
    "docs/screens/fab.png",
    "docs/screens/realism.png",
    "docs/screens/yield-trends.png",
    "docs/screens/yield-effects.png",
    "docs/screens/yield-lab.png",
    "docs/screens/home.png",
    "docs/screens/inline-period.png",
    "docs/screens/inline-map.png",
    "docs/screens/inline-spc.png",
    "docs/screens/inline-tools.png",
    "docs/screens/inline.png",
    "docs/screens/intake-queue.png",
    "docs/screens/intake.png",
    "docs/screens/journey.png",
    "docs/screens/matrix.png",
    "docs/screens/mobile.png",
    "docs/screens/timeline.png",
    "docs/screens/wafer.png",
    "results/README.md",
    "results/examples/conditions.csv",
    "results/examples/dispatch_example.csv",
    "results/examples/doe_assignments.csv",
    "results/examples/doe_quality.xlsx",
    "results/examples/gate_paired.csv",
    "results/examples/gate_study.csv",
    "results/examples/gate_study.xlsx",
    "results/examples/inline_gate.csv",
    "results/examples/inline_gate.xlsx",
    "results/examples/intake_example.csv",
    "results/examples/lot_example.csv",
    "results/examples/ss_study.csv",
    "results/examples/yield_insights.xlsx",
    "results/examples/yield_experiment.xlsx",
    "results/examples/yield_window.csv",
    "results/examples/tool_effects.csv",
    "results/tests/acceptance.csv",
    "results/tests/acceptance-yield-v2.csv",
    "results/tests/endurance.csv",
    "results/tests/performance.csv",
    "results/tests/production.csv",
    "tools/condition_list.py",
    "tools/dispatch_example.py",
    "tools/inline_example.py",
    "tools/insights_example.py",
    "tools/improvement_example.py",
    "tools/realism_example.py",
    "tools/intake_example.py",
    "tools/lot_example.py",
    "tools/optimization_example.py",
    "tools/outputs.py",
    "tools/package.py",
    "tools/research_example.py",
    "tools/workspace_preview.py",
)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def package():
    source = sorted(
        [
            "main.py",
            "uv.lock",
            *(
                p.relative_to(ROOT).as_posix()
                for folder in ("virfab", "tests")
                for p in (ROOT / folder).iterdir()
                if p.suffix in {".py", ".html", ".css", ".js"}
            ),
        ]
    )
    contents = {}
    for name in sorted(set(source).union(FILES)):
        path = ROOT / name
        if path.is_symlink() or not path.is_file():
            raise ValueError(name)
        contents[name] = path.read_bytes()
    build = sha(b"".join(contents[name] for name in source))[:16]
    for report in ("acceptance.csv", "acceptance-rms.csv"):
        tests = list(csv.DictReader(io.StringIO(contents[f"results/tests/{report}"].decode())))
        if tests and tests[0]["build"] == build:
            break
    if len(tests) != 90 or any(
        t["build"] != build or t["status"] not in ("PASS", "FAIL") for t in tests
    ):
        raise ValueError("Run the complete acceptance suite for this build first")
    failures = [t["test_id"] for t in tests if t["status"] == "FAIL"]
    print(f"Build {build}, {len(tests)} tests, failures {failures}")
    contents["SHA256SUMS"] = "".join(
        f"{sha(blob)}  {name}\n" for name, blob in contents.items()
    ).encode()
    out = ROOT / "dist"
    out.mkdir(exist_ok=True)
    name = f"virtual-fab-{build}.zip"
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        archive = Path(tmp) / name
        with ZipFile(archive, "w") as z:
            for filename, blob in contents.items():
                z.writestr(ZipInfo(filename), blob, compress_type=ZIP_DEFLATED)
        extracted = Path(tmp) / "verify"
        with ZipFile(archive) as z:
            z.extractall(extracted)
        for filename, blob in contents.items():
            if (extracted / filename).read_bytes() != blob:
                raise ValueError(filename)
        subprocess.run([sys.executable, "main.py", "check"], cwd=extracted, check=True)
        subprocess.run(
            [
                sys.executable,
                "-m",
                "unittest",
                "tests.test_design",
                "tests.test_engineer",
                "tests.test_workspace",
                "tests.test_dispatch",
                "tests.test_electrical",
                "tests.test_inline",
                "tests.test_intake",
                "tests.test_planning",
                "tests.test_production",
                "tests.test_fab",
                "tests.test_realism",
                "tests.test_insights",
                "tests.test_improvement",
                "tests.test_yield_model",
                "tests.test_monitoring",
                "tests.test_lot_trials",
                "tests.test_conditions",
                "tests.test_research",
                "tests.test_optimization",
            ],
            cwd=extracted,
            check=True,
        )
        digest = sha(archive.read_bytes())
        archive.replace(out / name)
        (out / (name + ".sha256")).write_text(f"{digest}  {name}\n", encoding="ascii")
    print(out / name, digest)


if __name__ == "__main__":
    package()
