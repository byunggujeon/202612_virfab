"""Exercise the equipment model and Inline QA workflow against a temporary Run."""

import subprocess
import sys

from playwright.sync_api import expect, sync_playwright

from .scenario import Scenario
from .test_realism import advance, configure, overdue


def browser_realism(destination=None):
    a = Scenario("ToolLab")
    try:
        overdue(a)
        configure(a, "MON-01", event="MEASUREMENT", chance_pct=100)
        a.lot("A", 2, "M20")
        a.release("A")
        advance(a, 25000000)
        server = subprocess.Popen(
            [sys.executable, "main.py", "--db", str(a.store.path), "serve", "--port", "0"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
        )
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch()
                p = browser.new_page(viewport={"width": 1440, "height": 960})
                p.set_default_timeout(15000)
                errors = []
                p.on("pageerror", lambda e: errors.append(str(e)))
                p.goto(server.stdout.readline().strip())
                p.fill("#token", a.token)
                p.click("#login button")
                p.click("nav [data-page='4']")
                p.select_option("#tool", "MON-01")
                p.click("#toolModel summary")
                expect(p.locator("#tmFleet tbody tr")).to_have_count(42)
                expect(p.locator("#tmVisits")).to_contain_text("계측 실패")
                if destination:
                    p.locator("#toolModel").screenshot(path=str(destination / "realism.png"))
                p.select_option("#tool", "FGA-01")
                p.select_option("#tmEnabled", "1")
                p.fill("#tmMtbf", "120")
                p.select_option("#tmEvent", "TEMPERATURE")
                p.fill("#tmMagnitude", "3")
                p.click("#tmSave")
                expect(p.locator("#toolModelState")).to_contain_text("고유 편차")
                assert a.get()["equipment"]["FGA-01"]["realism"]["mtbf_h"] == 120
                p.click("nav [data-page='1']")
                p.select_option("#lot", "L")
                p.fill("#lower", "939")
                p.fill("#loss", "0.9")
                p.fill("#reviewEvidence", "verified")
                for i in (1, 2):
                    p.select_option("#reviewUid", f"L-W0{i}")
                    p.click("#review")
                    expect(p.locator("#reviews tbody tr")).to_have_count(i)
                p.fill("#washReason", "thickness confirmed")
                p.click("#washApprove")
                expect(p.locator("#washHistory")).to_contain_text("thickness confirmed")
                p.select_option("#lot", "A")
                expect(p.locator("#irAccept")).to_be_disabled()
                p.fill("#irEvidence", "sensor check")
                p.click("#irRetry")
                expect(p.locator("#irHistory")).to_contain_text("WAITING")
                p.select_option("#rate", "0")
                p.click("#play")
                expect(p.locator("#irAccept")).to_be_enabled()
                p.fill("#irEvidence", "QA accepted")
                p.click("#irAccept")
                expect(p.locator("#irActions")).to_be_hidden()
                assert len(a.get()["lots"]["A"]["inline_retries"]) == 2
                assert not errors, errors
                browser.close()
        finally:
            server.terminate()
            server.wait(timeout=10)
    finally:
        a.tmp.cleanup()
