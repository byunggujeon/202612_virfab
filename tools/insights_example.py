"""Export the same M21 experiment and POR controls used in the interface example."""

from tests.scenario import Scenario
from tests.test_insights import populate
from tools.outputs import example_path
from virfab import insights, study


def example():
    a = Scenario("Yield-Lab")
    try:
        populate(a)
        report = a.get("yield-insights", experiment="Gas", step="M21.01", metric="ss_mVdec")
        path = example_path("yield_insights.xlsx")
        path.write_bytes(study.workbook(insights.sheets(report)))
        print(path)
    finally:
        a.tmp.cleanup()


if __name__ == "__main__":
    example()
