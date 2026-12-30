"""Browser acceptance on an ephemeral HTTP instance. No access to the operator database."""

from playwright.sync_api import expect, sync_playwright

from tools.research_client import Client

from .rms_http import service


def check_legacy(page, client):
    # All displayed IDs must match the original Master, including the seven POR-only visits.
    client.call(
        "runs",
        {
            "id": "create",
            "op": "CREATE_RUN",
            "target": "Legacy",
            "expected_rev": 0,
            "reason": "legacy UI",
            "args": {"master_rev": client.get()["master_rev"], "mode": "DYNAMIC", "seed": 101},
        },
    )
    original = Client(client.url, "Legacy", client.token).get("masters")
    expect(page.locator("#rmLegacy")).to_have_count(0)
    for step, data in original["steps"].items():
        page.select_option("#rmStep", step)
        page.wait_for_selector(f'#rmList button[data-id="P-{step}@1"]')
        shown = page.locator("#rmList").inner_text()
        expected = {k for k, v in original["variants"].items() if v["step"] == step}
        assert all(k in shown for k in expected | {data["recipe"]}), (step, shown)
        assert "undefined" not in shown
    for step, alias, control, target in (
        ("M16.01", "M16.LOW@1", "rf_W", "280"),
        ("M17.05", "M17.LOW@1", "bias_V", "92"),
        ("M21.01", "M21.FGA@1", "gas", "FGA"),
    ):
        page.select_option("#rmStep", step)
        page.fill("#rmSearch", alias)
        page.press("#rmSearch", "Enter")
        button = page.locator("#rmList button").filter(has_text=alias)
        expect(page.locator("#rmList button")).to_have_count(1)
        button.click()
        identifier = button.get_attribute("data-id")
        expect(page.locator("#rmTitle")).to_contain_text(alias)
        expect(page.locator(f'#rmInputs [data-key="{control}"]')).to_have_value(target)
        expect(page.locator(f'#rmLevels option[value="{identifier}"]')).to_contain_text(alias)
        page.locator("#rmActions").get_by_text("ECO에서 선택").click()
        expect(page.locator("#trialStep")).to_have_value(step)
        expect(page.locator("#trialRecipe")).to_have_value(identifier)
        expect(page.locator("#trialRecipe option:checked")).to_contain_text(alias)
        page.click("#rmsNav")
    page.reload()
    page.select_option("#runs", "Legacy")
    expect(page.locator("#runDescription")).to_contain_text("Legacy")
    for step, key in (("M16.01", "M16.LOW@1"), ("M17.05", "M17.LOW@1")):
        page.click("#rmsNav")
        page.wait_for_selector("#rmInputs input")
        page.select_option("#rmStep", step)
        page.locator("#rmList button").filter(has_text=key).click()
        expect(page.locator("#rmTitle")).to_contain_text(key)
        page.locator("#rmActions").get_by_text("ECO에서 선택").click()
        expect(page.locator("#trialStep")).to_have_value(step)
        expect(page.locator("#trialRecipe")).to_have_value(key)
    page.reload()
    page.click("#rmsNav")


def run():
    with service() as (url, tokens, admin, other), sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1500, "height": 1000})
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.set_default_timeout(10000)
            page.goto(url)
            page.fill("#token", admin)
            page.click("#login button")
            page.click("#rmsNav")
            check_legacy(page, Client(url, "A", admin))
            page.wait_for_selector("#rmInputs input")
            expect(page.locator("#rmDelete")).to_have_count(0)
            page.fill("#rmName", "Disposable draft")
            page.click("#rmCREATE_RECIPE_DRAFT")
            expect(page.locator("#rmDelete")).to_have_text("초안 삭제")
            page.once("dialog", lambda dialog: dialog.dismiss())
            page.click("#rmDelete")
            expect(page.locator("#rmTitle")).to_contain_text("Disposable draft")
            page.once("dialog", lambda dialog: dialog.accept())
            page.click("#rmDelete")
            expect(page.locator("#notice")).to_contain_text("삭제 완료")
            expect(page.locator("#rmList")).not_to_contain_text("Disposable draft")
            page.select_option("#rmState", "DELETED")
            expect(page.locator("#rmTitle")).to_contain_text("Disposable draft")
            expect(page.locator("#rmDelete")).to_have_count(0)
            page.select_option("#rmState", "")
            expect(page.locator("#rmTitle")).to_contain_text("P-M15.05@1")
            page.fill("#rmName", "Metal pair")
            page.fill('[aria-label="main_s"]', "99")
            page.fill('[aria-label="finish_s"]', "125")
            page.click("#rmCREATE_RECIPE_DRAFT")
            page.wait_for_selector("#rmUPDATE_RECIPE_DRAFT")
            page.fill('[aria-label="finish_s"]', "126")
            page.click("#rmUPDATE_RECIPE_DRAFT")
            expect(page.locator("#rmHistory")).to_contain_text('"rev": 2')
            page.click("#rmVALIDATE_RECIPE_DRAFT")
            page.click("#rmRELEASE_RECIPE")
            page.wait_for_selector("#rmEnable")
            expect(page.locator("#rmNote")).to_contain_text("현재 운전에 활성화")
            doc = page.locator("#rmTitle").inner_text().split(" · ")[-1]
            page.select_option("#runs", "Legacy")
            expect(page.locator("#runDescription")).to_contain_text("Legacy")
            page.click("#rmsNav")
            page.locator(f'#rmList button[data-id="{doc}"]').click()
            expect(page.locator("#rmEnable")).to_have_count(0)
            page.click("#rmNewRun")
            expect(page.locator("#responseChoice")).to_have_value("PARAMETRIC@1")
            page.click("#close")
            page.select_option("#runs", "A")
            expect(page.locator("#runDescription")).to_contain_text("PARAMETRIC@1")
            page.click("#rmsNav")
            page.locator(f'#rmList button[data-id="{doc}"]').click()
            page.click("#rmEnable")
            page.wait_for_function(
                "id=>Array.from(document.querySelectorAll('#rmLevels option')).some(o=>o.value===id)",
                arg=doc,
            )
            expect(page.locator("#rmMeta")).to_contain_text("현재 운전 활성")
            page.select_option("#rmCompare", doc)
            expect(page.locator("#rmCompare")).to_have_value(doc)
            page.select_option("#rmLevels", ["P-M15.05@1", doc])
            page.click("#rmPreview")
            page.click("#rmApply")
            for op, status in [
                ("APPROVE", "APPROVE"),
                ("ISSUE", "ISSUE"),
                ("RELEASE_LOT", "RELEASE_LOT"),
                ("ADVANCE", "ADVANCE"),
            ]:
                previous = {
                    "APPROVE": "APPLY_LOT",
                    "ISSUE": "APPROVE",
                    "RELEASE_LOT": "ISSUE",
                    "ADVANCE": "RELEASE_LOT",
                }[op]
                expect(page.locator("#notice")).to_contain_text(previous)
                page.click("#rm" + op)
                expect(page.locator("#notice")).to_contain_text(status, timeout=30000)
            page.click("#rmTrace")
            expect(page.locator("#rmReport")).to_contain_text(doc)
            client = Client(url, "A", tokens[0])
            assert client.get("m23-summary")["lots"][0]["valid"] == 1242
            record = client.get("recipes/" + doc)
            assert record["diff"] == dict(main_s=99, finish_s=126)
            page.click("#rmTrials")
            page.wait_for_selector('#workspace nav [data-page="2"][aria-current="page"]')
            page.click("#logout")
            page.fill("#token", tokens[0])
            page.click("#login button")
            page.wait_for_selector("#rmList button")
            expect(page.locator("#rmList")).not_to_contain_text("M15.SELECT")
            expect(page.locator("#newRun")).to_be_hidden()
            page.fill("#rmSearch", doc)
            page.click("#rmFind")
            page.click("#rmCREATE_RECIPE_DRAFTRev")
            expect(page.locator("#rmMeta")).to_contain_text("DRAFT")
            page.click("#logout")
            page.fill("#token", admin)
            page.click("#login button")
            page.click("#rmsNav")
            page.fill("#rmSearch", doc)
            page.click("#rmFind")
            page.once("dialog", lambda dialog: dialog.accept())
            page.click("#rmRetire")
            expect(page.locator("#rmMeta")).to_contain_text("RETIRED")
            assert not client.get("recipes/" + doc)["available"]
            expect(page.locator("#rmDelete")).to_have_text("Recipe 삭제")
            page.once("dialog", lambda dialog: dialog.accept())
            page.click("#rmDelete")
            expect(page.locator("#notice")).to_contain_text("Metal pair 삭제 완료")
            expect(page.locator("#rmList")).not_to_contain_text("Metal pair")
            expect(page.locator(f'#rmLevels option[value="{doc}"]')).to_have_count(0)
            page.select_option("#rmState", "DELETED")
            page.locator(f'#rmList button[data-id="{doc}"]').click()
            expect(page.locator("#rmMeta")).to_contain_text("DELETED")
            expect(page.locator("#rmHistory")).to_contain_text("DELETE_RECIPE")
            expect(page.locator("#rmActions button")).to_have_count(0)
            assert client.get("recipes/" + doc)["binding"]["snapshot"]["id"] == doc
            assert not errors, errors
            print("PASS RMS browser", doc)
        except Exception:
            print(
                "browser",
                errors,
                page.locator("#notice").inner_text(),
                page.locator("#rmMeta").inner_text(),
            )
            raise
        finally:
            browser.close()


if __name__ == "__main__":
    run()
