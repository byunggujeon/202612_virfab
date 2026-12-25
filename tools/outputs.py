"""Locations for generated reports and examples in a source checkout or release."""

from pathlib import Path

RESULTS = Path(__file__).resolve().parents[1] / "results"


def example_path(name):
    folder = RESULTS / "examples"
    folder.mkdir(parents=True, exist_ok=True)
    return folder / name


def report_path(name):
    folder = RESULTS / "tests"
    folder.mkdir(parents=True, exist_ok=True)
    return folder / name
