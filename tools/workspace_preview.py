"""Capture the operator screens using disposable local data."""

import subprocess
import sys
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from tests.scenario import Scenario
from tests.test_lot_trials import issue, request


def main():
    destination = Path(__file__).resolve().parents[1] / "docs" / "screens"
    destination.mkdir(parents=True, exist_ok=True)
    a = Scenario("NMOS-Study")
    try:
        a.lot("L", 8, "M20")
        request(a, "Anneal", "M21.01", "M21.FGA@1", [2, 4, 6, 8])
        issue(a, "Anneal")
        a.release("L")
        a.finish()
        for lot, qty in (("L-102", 12), ("L-103", 16), ("L-104", 24)):
            a.lot(lot, qty, "FULL")
        a.send(
            "APPLY_LOT",
            "Gate-CD",
            {
                "title": "Gate 노광 시간 비교",
                "lot": "L-102",
                "slot_rev": 1,
                "objective": "CD",
                "rows": [
                    {
                        "step": "M07.02",
                        "recipe": "M07.02.extra_ms.500@1",
                        "target": [f"L-102-W{i:02}" for i in range(1, 6)],
                    }
                ],
            },
        )
        server = subprocess.Popen(
            [
                sys.executable,
                "main.py",
                "--db",
                str(a.store.path),
                "serve",
                "--port",
                "0",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
        )
        try:
            origin = server.stdout.readline().strip()
            with sync_playwright() as pw:
                b = pw.chromium.launch()
                p = b.new_page(viewport={"width": 1400, "height": 920})
                errors = []
                p.on("pageerror", lambda exc: errors.append(exc))
                p.set_default_timeout(5000)

                def shot(name, selector=None):
                    path = destination / (name + ".png")
                    if selector:
                        p.locator(selector).screenshot(path=path)
                    else:
                        p.screenshot(path=path)
                    print(
                        path,
                        p.evaluate("document.documentElement.scrollWidth"),
                        flush=True,
                    )

                p.goto(origin)
                p.fill("#token", a.token)
                p.click("#login button")
                expect(p.locator("#metrics")).to_contain_text("4968")
                shot("home")
                p.click("#overviewTrials")
                p.click('[data-lot="L"]')
                shot("wafer", "#boardDetail")
                p.click('[data-lot="L-102"]')
                shot("board")
                p.click("#boardEdit")
                p.fill("#matrixFind", "M21.01")
                p.click("#matrixAdd")
                p.fill("#matrixFind", "M07.06")
                p.click("#matrixAdd")
                p.select_option(
                    '#matrixGrid [data-step="M21.01"][data-uid="L-102-W01"]',
                    "M21.FGA@1",
                )
                for key, value in (
                    ("name", "Thermal-CD"),
                    ("title", "Gate CD와 열처리"),
                    ("objective", "열처리 분위기별 전기 특성 확인"),
                ):
                    p.fill(f"#trialForm input[name={key}]", value)
                p.select_option(
                    '#matrixGrid [data-step="M07.06"][data-uid="L-102-W01"]',
                    "M07.06.Lg_um.9.8@1",
                )
                for uid in ("W02", "W03"):
                    p.check(f'#matrixGrid [aria-label="L-102-{uid} 선택"]')
                p.click("#matrixCopy")
                p.select_option(
                    '#matrixGrid [data-step="M21.01"][data-uid="L-102-W04"]',
                    "R-M21.01@1",
                )
                shot("matrix", "#trialForm")
                p.set_viewport_size({"width": 390, "height": 830})
                for i in (2, 5, 0, 1, 3, 4):
                    p.click(f'nav [data-page="{i}"]')
                    p.wait_for_timeout(180)
                    assert p.evaluate("document.documentElement.scrollWidth") == 390, i
                    if i == 5:
                        shot("mobile")
                assert not errors, errors
                b.close()
        finally:
            server.terminate()
            server.wait(timeout=10)
    finally:
        a.tmp.cleanup()


if __name__ == "__main__":
    main()
