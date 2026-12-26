"""Exercise the production dashboard and equipment settings against a temporary Run."""

import subprocess
import sys

from playwright.sync_api import expect, sync_playwright

from .scenario import Scenario


def browser_fab(destination=None):
    a = Scenario("Fab-Flow")
    try:
        for i in range(5):
            key = f"F{i + 1:02}"
            a.lot(key, 4, "M20")
            a.release(key)
        a.send("ADVANCE", args={"until": 12_000_000})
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
                p.click("#fabOpen")
                expect(p.locator("#fabKPIs strong").first).to_have_text("20")
                expect(p.locator("#fabDaysTable tbody tr")).to_have_count(1)
                p.select_option("#fabDays", "1")
                expect(p.locator("#fabRefresh")).to_be_enabled()
                p.click("#fabPorts")
                expect(p.locator("#fabStores tbody tr")).to_have_count(6)
                p.click("#fabBottleneck")
                expect(p.locator("#fabRanking tbody tr")).to_have_count(42)
                if destination:
                    p.locator("#fabPanel").screenshot(path=str(destination / "fab.png"))
                p.select_option("#fabRank", "utilization")
                p.fill("#fabFind", "fga")
                expect(p.locator("#fabRanking tbody tr")).to_have_count(1)
                p.click("#fabManage")
                expect(p.locator("#tool")).to_have_value("FGA-01")
                expect(p.locator("#pmLimit")).to_have_value("500")
                p.fill("#pmLimit", "275")
                p.fill("#pmMinutes", "35")
                p.click("#pmApply")
                expect(p.locator("#autoPMInfo")).to_contain_text("275장 · 정비 35분")
                p.click("#pmReset")
                expect(p.locator("#autoPMInfo")).to_contain_text("500장 · 정비 60분")
                p.select_option("#tool", "MET-01")
                expect(p.locator("#pmLimit")).to_have_attribute("max", "127")
                assert not errors, errors
                browser.close()
        finally:
            server.terminate()
            server.wait(timeout=10)
    finally:
        a.tmp.cleanup()
