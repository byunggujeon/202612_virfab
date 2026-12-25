"""Exercise the MES intake panel against a disposable local Run."""

import subprocess
import sys
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from .scenario import Scenario
from .test_lot_trials import request


def browser_intake(destination=None):
    a = Scenario("Line-A")
    try:
        for k in ("L", "Ref", "Pilot"):
            a.lot(k, 6, "FULL")
        request(a, "Dose", "M07.02", "M07.02.extra_ms.500@1", [1, 2, 3])
        server = subprocess.Popen(
            [sys.executable, "main.py", "--db", str(a.store.path), "serve", "--port", "0"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
        )
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch()
                p = browser.new_page(viewport={"width": 1400, "height": 930})
                p.set_default_timeout(7500)
                errors = []
                p.on("pageerror", lambda e: errors.append(str(e)))
                try:
                    p.goto(server.stdout.readline().strip())
                    p.fill("#token", a.token)
                    p.click("#login button")
                    expect(p.locator("#runDescription")).to_contain_text("Line-A")
                    actions(p, destination)
                    assert not errors, errors
                except Exception:
                    print(
                        errors,
                        p.locator("#inMsg").text_content(),
                        p.locator("#notice").text_content(),
                        flush=True,
                    )
                    raise
                finally:
                    browser.close()
        finally:
            server.terminate()
            server.wait(timeout=10)
    finally:
        a.tmp.cleanup()


def actions(p, destination):
    def shot(name):
        if destination:
            p.locator("#inPanel").screenshot(path=destination / (name + ".png"))

    p.click("nav [data-page='1']")
    p.click("#inOpen")
    p.fill("#inCap", "3")
    p.click("#inSetCap")
    expect(p.locator("#inFacts")).to_contain_text("0 / 3")
    p.fill("#inLimit", "12")
    p.fill("#inBatch", "2")
    p.fill("#inInitial", "2")
    expect(p.locator("#inPreview")).to_contain_text("300장")
    p.click("#inTitle")
    shot("intake")
    p.click("#inSubmit")
    expect(p.locator("#inNext")).to_contain_text("시각 대기")
    p.click("#inPause")
    expect(p.locator("#inNext")).to_contain_text("일시정지")
    p.click("#inPause")
    expect(p.locator("#inNext")).to_contain_text("시각 대기")
    p.click("[data-intab=inExisting]")
    p.check("#inCandidates input[value='L']")
    p.check("#inCandidates input[value='Ref']")
    p.click("#inReserve")
    expect(p.locator("#inQueue tbody tr")).to_have_count(2)
    p.click("#inClose")
    p.click("#step")
    expect(p.locator("#time")).to_contain_text("1 ms")
    p.click("#inOpen")
    expect(p.locator("#inFacts")).to_contain_text("3 / 3")
    p.click("[data-intab=inExisting]")
    expect(p.locator("#inQueue")).to_contain_text("EPS 발행 대기")
    shot("intake-queue")
    p.click("#inQueue button")
    expect(p.locator("#inQueue tbody tr")).to_have_count(0)
    p.set_viewport_size({"width": 390, "height": 844})
    for page in ("inExisting", "inNew", "inLog"):
        p.click("[data-intab=" + page + "]")
        assert p.locator("#inPanel").evaluate("e=>e.scrollWidth===e.clientWidth"), page
    expect(p.locator("#inHistory")).to_contain_text("AUTO-0002")
    p.click("[data-intab=inNew]")
    p.click("#inStop")
    expect(p.locator("#inNext")).to_contain_text("종료")
    p.click("#inClose")
    p.select_option("#lot", "Pilot")
    p.click("#inBookOne")
    expect(p.locator("#inCandidates input[value=Pilot]")).to_be_checked()
    p.select_option("#inWhen", "at_ms")
    p.fill("#inTime", "3600000")
    p.click("#inReserve")
    expect(p.locator("#inQueue")).to_contain_text("01:00:00")
    p.click("#inClose")
    p.click("nav [data-page='0']")
    p.click("#inOverview")
    expect(p.locator("#inFacts")).to_contain_text("1 Lot")


if __name__ == "__main__":
    browser_intake(Path("docs/screens"))
