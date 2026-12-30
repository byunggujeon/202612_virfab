"""Inline measurement workflows in a temporary Fab, also used for manual previews."""

import subprocess
import sys

from playwright.sync_api import expect, sync_playwright

from .scenario import Scenario
from .test_lot_trials import issue, request
from .test_research import linked


def browser_inline(destination=None):
    a = Scenario()
    try:
        linked(a)
        for name in ("L", "Ref"):
            a.lot(name, 6, "FULL")
            if name == "L":
                request(a, "Dose", "M07.02", "M07.02.extra_ms.500@1", [1, 2, 3])
                issue(a, "Dose")
            a.release(name)
        a.finish()
        server = subprocess.Popen(
            [sys.executable, "main.py", "--db", str(a.store.path), "serve", "--port", "0"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
        )
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch()
                page = browser.new_page(viewport={"width": 1450, "height": 1000})
                page.set_default_timeout(8000)
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                try:
                    page.goto(server.stdout.readline().strip())
                    page.fill("#token", a.token)
                    page.click("#login button")
                    page.select_option("#runs", "Study")
                    expect(page.locator("#runDescription")).to_contain_text("Study")
                    inline_actions(page, destination)
                    assert not errors, errors
                except Exception:
                    print(
                        errors,
                        page.locator("#notice").text_content(),
                        page.locator("#ixMessage").text_content(),
                        flush=True,
                    )
                    print(
                        page.locator("#ixStamp").text_content(),
                        page.locator("#ixMetric").input_value(),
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


def inline_actions(p, destination):
    def shot(name):
        if destination:
            p.evaluate("window.scrollTo(0,0)")
            p.screenshot(path=destination / (name + ".png"))

    p.click("nav [data-page='3']")
    expect(p.locator("#m23Lots tbody tr")).to_have_count(2)
    expect(p.locator("#m23Wafers tbody tr")).to_have_count(12)
    for panel in ["m23Lots", "m23Wafers"]:
        for spec in ("2.25 ~ 2.45", "≥ 110", "≤ 130", "≤ 20", "|Ig| ≤ 10"):
            expect(p.locator(f"#{panel} thead")).to_contain_text(spec)
    p.click("#m23Lots tbody button >> nth=0")
    expect(p.locator("#m23Wafers tbody tr")).to_have_count(6)
    shot("electrical")
    p.select_option("#m23Stat", "p95")
    p.click("#m23Wafers th button >> nth=6")
    p.uncheck("#m23Counts")
    expect(p.locator("#m23Wafers td small")).to_have_count(0)
    p.check("#m23Counts")
    with p.expect_download() as dl:
        p.click("#m23Excel")
    assert dl.value.path().stat().st_size > 1000
    p.click("#m23All")
    expect(p.locator("#m23Wafers tbody tr")).to_have_count(12)
    p.select_option("#resultExp", "Dose")
    expect(p.locator("#m23Wafers tbody tr")).to_have_count(3)
    p.select_option("#resultExp", "")
    expect(p.locator("#m23Wafers tbody tr")).to_have_count(12)
    p.set_viewport_size({"width": 390, "height": 850})
    assert p.evaluate("document.documentElement.scrollWidth") == 390
    p.set_viewport_size({"width": 1450, "height": 1000})
    p.click("nav [data-page='7']")
    expect(p.locator("#ixVisits tbody tr")).to_have_count(12)
    expect(p.locator("#ixRaw tbody tr")).to_have_count(5)
    expect(p.locator("#ixByLot tbody tr")).to_have_count(2)
    shot("inline")
    p.select_option("#ixPeriod", "24")
    with p.expect_response(lambda r: r.url.endswith("/inline")) as result:
        p.click("#ixQuery")
    body = result.value.json()
    assert body["filters"]["start"] == max(0, body["as_of_ms"] - 86400000)
    p.select_option("#ixPeriod", "custom")
    p.fill("#ixStartDay", "1")
    p.fill("#ixStartTime", "00:00:00.123")
    expect(p.locator("#ixStart")).to_have_value("86400123")
    p.click("#ixMore summary")
    p.fill("#ixStart", "1")
    expect(p.locator("#ixStartDay")).to_have_value("0")
    expect(p.locator("#ixStartTime")).to_have_value("00:00:00.001")
    p.click("#ixMore summary")
    p.click("#ixQuery")
    expect(p.locator("#ixBody")).to_be_visible()
    shot("inline-period")
    p.click("#ixReset")
    expect(p.locator("#ixPeriod")).to_have_value("all")
    expect(p.locator("#ixBody")).to_be_visible()
    p.click("[data-ix=map]")
    expect(p.locator("#ixGallery .ixWafer")).to_have_count(12)
    p.select_option("#ixB", "6")
    expect(p.locator("#ixPair")).to_contain_text("공통 5점")
    shot("inline-map")
    p.click("[data-ix=spc]")
    p.click("#ixSetLimits")
    p.fill("#ix_lsl", "9.5")
    p.fill("#ix_usl", "10.0")
    p.fill("#ix_lcl", "9.6")
    p.fill("#ix_ucl", "9.95")
    p.click("#ixQuery")
    expect(p.locator("#ixI svg")).to_be_visible()
    p.click("#ixLimits summary")
    shot("inline-spc")
    p.click("[data-ix=tools]")
    p.select_option("#ixSourceQuick", "M07.02")
    expect(p.locator("#ixSourceInfo")).to_contain_text("M07.02")
    expect(p.locator("#ixSourceInfo")).to_be_visible()
    p.select_option("#ixDimension", "source_recipe")
    expect(p.locator("#ixGroups tbody tr")).to_have_count(2)
    shot("inline-tools")
    p.click("#ixSaveOpen")
    p.fill("#ixName", "GateCD")
    p.click("#ixSave")
    expect(p.locator("#ixMessage")).to_contain_text("저장 완료")
    p.click("#ixLotsBox summary")
    p.check("#ixLots input[value=L]")
    p.click("#ixQuery")
    expect(p.locator("#ixTrace tbody tr")).to_have_count(6)
    p.click("#ixLoad")
    expect(p.locator("#ixStamp")).to_contain_text("GateCD v1")
    expect(p.locator("#ixTrace tbody tr")).to_have_count(12)
    for key in ("CSV", "XLSX"):
        with p.expect_download() as dl:
            p.click("#ix" + key)
        assert dl.value.path().stat().st_size > 1000
    p.click("#ixTrace td button >> nth=0")
    expect(p.locator("#ixRaw")).to_contain_text("Lg")
    p.select_option("#ixStep", "M15.08")
    expect(p.locator("#ixRaw")).to_contain_text("loss_obs")
    p.select_option("#ixMetric", "RESIDUE")
    expect(p.locator("#ixRaw")).to_contain_text("RESIDUE")
    expect(p.locator("[data-ix=spc]")).to_be_hidden()
    p.select_option("#ixStep", "M07.09")
    expect(p.locator("#ixRaw")).to_contain_text("Lg")
    p.set_viewport_size({"width": 390, "height": 850})
    for tab in ["data", "map", "spc", "tools"]:
        p.click("[data-ix=" + tab + "]")
        assert p.evaluate("document.documentElement.scrollWidth") == 390, tab
    p.click("nav [data-page='5']")
    p.click('[data-lot="L"]')
    p.click("#boardInline")
    expect(p.locator("#ixVisits tbody tr")).to_have_count(6)
