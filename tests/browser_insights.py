"""Run interactive analysis on a private two-Lot scenario."""

import subprocess
import sys
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

from .scenario import Scenario
from .test_insights import populate


def browser_insights(destination=None):
    a = Scenario("Yield-Lab")
    try:
        populate(a)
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
                p.set_default_timeout(10000)
                errors = []
                p.on("pageerror", lambda e: errors.append(str(e)))
                p.goto(server.stdout.readline().strip())
                p.fill("#token", a.token)
                p.click("#login button")
                p.click('[data-page="3"]')
                p.click("#yiOpen")
                expect(p.locator("#yiBody")).to_be_visible()
                p.select_option("#yiGroup", "week")
                expect(p.locator("#yiPlot circle")).to_have_count(1)
                p.select_option("#yiGroup", "lot")
                expect(p.locator("#yiPlot circle")).to_have_count(2)
                if destination:
                    p.locator("#yiPanel").screenshot(path=str(destination / "yield-trends.png"))
                p.click('[data-yi="fail"]')
                expect(p.locator("#yiReasons")).to_contain_text("SS")
                expect(p.locator("#yiCandidates")).to_contain_text("M21.01")
                p.locator("#yiRelations button").first.click()
                expect(p.locator("#yiJoined tbody tr")).to_have_count(12)
                p.fill("#yiFind", "L-W06")
                expect(p.locator("#yiTrace")).to_contain_text("M21.FGA@1")
                p.click('[data-yi="tool"]')
                expect(p.locator("#yiMachines")).to_contain_text("FGA-01")
                p.click('[data-yi="effect"]')
                p.select_option("#yiExperiment", "Gas")
                p.select_option("#yiMetric", "ss_mVdec")
                p.click("#yiRun")
                expect(p.locator("#yiEffects")).to_contain_text("0.02857")
                if destination:
                    p.locator("#yiPanel").screenshot(path=str(destination / "yield-effects.png"))
                with p.expect_download() as download:
                    p.click("#yiExport")
                with ZipFile(download.value.path()) as z:
                    assert (
                        len([n for n in z.namelist() if n.startswith("xl/worksheets/sheet")]) == 16
                    )
                p.select_option("#yiRef", "Ref")
                p.click("#yiRun")
                expect(p.locator("#yiBaseline")).to_contain_text("기준 Ref")
                p.select_option("#yiPeriod", "custom")
                p.fill("#yiTo", "0")
                p.click("#yiRun")
                expect(p.locator("#yiStatus")).to_contain_text("결과가 없습니다")
                expect(p.locator("#yiExport")).to_be_disabled()
                p.select_option("#yiPeriod", "0")
                p.click("#yiRun")
                p.click('[data-yi="inline"]')
                p.locator("#yiTrace button").first.click()
                expect(p.locator("#sample option:checked")).to_contain_text("M23.01")
                expect(p.locator("#filterUid")).to_have_value("L-W06")
                p.click("#yiOpen")
                p.click('[data-yi="audit"]')
                p.select_option("#yiExperiment", "Gas")
                p.click("#yiRun")
                expect(p.locator("#labAuditTitle")).to_contain_text("4 / 4장")
                expect(p.locator("#labEvidence tbody tr")).to_have_count(4)
                expect(p.locator("#labAuditNote")).to_contain_text("기준군이 없습니다")
                with p.expect_download() as audit:
                    p.click("#labAuditSave")
                with ZipFile(audit.value.path()) as z:
                    assert "UID 대조" in z.read("xl/workbook.xml").decode()
                p.select_option("#yiPeriod", "0")
                p.select_option("#yiExperiment", "")
                p.select_option("#yiLot", "")
                p.click("#yiRun")
                p.click('[data-yi="lab"]')
                expect(p.locator("#labGoal")).to_contain_text("SS")
                p.fill("#labTarget", "101")
                p.click("#labRun")
                expect(p.locator("#labStatus")).to_contain_text("목표 수율")
                p.fill("#labTarget", "99")
                p.click("#labRun")
                expect(p.locator("#labTable tbody tr")).to_have_count(8, timeout=40000)
                if destination:
                    p.locator("#yiPanel").screenshot(path=str(destination / "yield-lab.png"))
                p.select_option("#labArm", "8")
                p.fill("#labRepeat", "4")
                p.click("#labPreview")
                expect(p.locator("#labPlanStatus")).to_contain_text("25장")
                p.fill("#labRepeat", "3")
                p.click("#labPreview")
                expect(p.locator("#labSlots tbody tr")).to_have_count(24)
                with p.expect_download(timeout=40000) as download:
                    p.click("#labDownload")
                with ZipFile(download.value.path()) as z:
                    assert "배정 미리보기" in z.read("xl/workbook.xml").decode()
                p.click("#labApply")
                expect(p.locator("#yiPanel")).not_to_be_visible()
                expect(p.locator("#trialQty")).to_have_value("24")
                expect(p.locator("#trialDraft tbody tr")).to_have_count(6)
                expect(p.locator("#trialDraft")).to_contain_text("M21.FGA@1")
                expect(p.locator("#trialForm [name=objective]")).to_have_value(
                    "목표 수율 99% · POR 대비 M16.01 M16.LOW@1 / M17.05 M17.LOW@1 / M21.01 M21.FGA@1 검증 · 배정 Seed 101"
                )
                assert len(a.get()["lots"]) == 2
                assert not errors, errors
                browser.close()
        finally:
            server.terminate()
            server.wait(timeout=10)
    finally:
        a.tmp.cleanup()
