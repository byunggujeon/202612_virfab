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
    "SCREENS.md",
    ".python-version",
    "pyproject.toml",
    "uv.lock",
    "main.py",
    "Virtual_Fab_Spec_v1.0.md",
    "Virtual_Fab_Spec_v1.0.zip",
    "acceptance.csv",
    "endurance.csv",
    "performance.csv",
    "production.csv",
    "tools/package.py",
    "tools/lot_example.py",
    "lot_example.csv",
    "tools/condition_list.py",
    "conditions.csv",
    "tools/research_example.py",
    "gate_paired.csv",
    "gate_study.xlsx",
    "gate_study.csv",
    "ss_study.csv",
    "RESEARCH.md",
    "OPTIMIZATION.md",
    "tools/optimization_example.py",
    "doe_assignments.csv",
    "doe_quality.xlsx",
    "WORKSPACE.md",
    "ENGINEER.md",
    "DISPATCH.md",
    "INLINE.md",
    "tools/inline_example.py",
    "inline_gate.csv",
    "inline_gate.xlsx",
    "docs/screens/inline.png",
    "docs/screens/inline-map.png",
    "docs/screens/inline-spc.png",
    "docs/screens/inline-tools.png",
    "tools/dispatch_example.py",
    "dispatch_example.csv",
    "docs/screens/dispatch.png",
    "tools/workspace_preview.py",
    "docs/screens/home.png",
    "docs/screens/desk.png",
    "docs/screens/journey.png",
    "docs/screens/timeline.png",
    "docs/screens/board.png",
    "docs/screens/wafer.png",
    "docs/screens/matrix.png",
    "docs/screens/mobile.png",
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
    tests = list(csv.DictReader(io.StringIO(contents["acceptance.csv"].decode())))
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
                "tests.test_inline",
                "tests.test_planning",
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
