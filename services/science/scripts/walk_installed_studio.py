"""Hosted Windows installed Studio browser qualification. Only synthetic rehearsal data."""
import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright


def walk(folder, evidence):
    address = (folder / "studio-ready.txt").read_text("ascii")
    assert address.startswith("http://127.0.0.1:") and address.endswith("#pulse")
    errors = []
    with sync_playwright() as driver:
        browser = driver.chromium.launch(channel="msedge", args=["--disable-webgl"])
        try:
            page = browser.new_page(viewport={"width": 911, "height": 480}, reduced_motion="reduce")
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.set_default_timeout(20000)
            page.goto(address.removesuffix("#pulse") + "#sheet")
            page.locator("#grid").wait_for()
            picker = page.locator("#say select[data-open]").first
            if picker.input_value() != evidence["recording"]:
                picker.select_option(value=evidence["recording"])
            page.locator("#waveform button").click()
            page.locator("#wave-range").wait_for()
            page.locator("#sheet summary", has_text="Sample values").click()
            assert page.locator("#sheet tbody tr").count() == 4
            page.locator('[data-wave-analysis="force_left_n"]').click()
            assert page.locator('#method [data-f="outcome"] select').input_value() == "force_left_n"
            gap = page.locator('#method [data-f="maximum_gap_seconds"] input')
            gap.fill("0.0011")
            gap.press("Enter")
            page.locator("[data-keep]").wait_for()
            page.locator("[data-keep]").click()
            page.get_by_text("Saved as ", exact=False).first.wait_for()
            if page.locator("#numbers").get_attribute("aria-pressed") != "true":
                page.locator("#numbers").click()
            page.locator("#sheet tbody").first.wait_for()
            assert "0.345" in page.locator("#sheet").inner_text()
            page.keyboard.press("Escape")
            page.locator('button[data-way=""]').click()
            page.get_by_text("Search all methods", exact=True).click()
            search = page.locator("[data-method-search]")
            search.fill("sensor_fusion")
            hits = page.locator('details [data-way]:not([hidden])')
            assert hits.count() == 1 and hits.first.get_attribute("data-way") == "sensor_fusion"
            hits.first.click()
            page.locator('#method [data-f="channel"]').wait_for(state="attached")
            for key in ["localPlan", "localSim", "models", "trials", "canvas", "records"]:
                button = page.locator(f'#rail [data-go="{key}"]')
                button.focus()
                page.keyboard.press("Enter")
                page.locator(f'#rail [data-go="{key}"][aria-current="true"]').wait_for(state="attached")
                assert "Statistics could not start" not in page.locator("#say").inner_text()
            assert not errors, errors
            return dict(browser=browser.version, viewport=page.viewport_size, reduced_motion=True,
                        webgl=False, sample_rows=4, saved_window=True, method_search=True, keyboard_routes=6)
        except Exception:
            print("Studio page errors", errors)
            print("Studio screen", page.locator("body").inner_text()[:1800])
            raise
        finally:
            browser.close()


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions must be enabled")
    path = Path(sys.argv[2])
    evidence = json.loads(path.read_text())
    evidence["browser"] = walk(Path(sys.argv[1]), evidence)
    path.write_text(json.dumps(evidence, indent=2))
