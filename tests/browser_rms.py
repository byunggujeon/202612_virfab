"""Browser acceptance on an ephemeral HTTP instance. No access to the operator database."""

from playwright.sync_api import expect, sync_playwright

from tools.research_client import Client

from .rms_http import service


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
            page.wait_for_selector("#rmInputs input")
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
            doc = page.locator("#rmTitle").inner_text().split(" · ")[-1]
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
