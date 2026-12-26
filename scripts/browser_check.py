"""Check both the self-contained presentation and live FastAPI interaction."""

import os
import subprocess
import sys
import time
from pathlib import Path
from urllib.request import ProxyHandler, build_opener

from playwright.sync_api import expect, sync_playwright


def exercise(url: str, static: bool):
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get("CHROMIUM") or None)
        page = browser.new_page(viewport={"width": 1440, "height": 975}, accept_downloads=True)
        page.set_default_timeout(40000)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(url)
        el = page.locator
        expect(el("#parts button")).to_have_count(12, timeout=60000)
        page.wait_for_function("document.querySelector('#frame').dataset.painted !== undefined")
        expect(el("#summary")).to_contain_text("Ausschuss")
        expect(el("#badge")).to_have_text("Ausschuss")
        page.evaluate("Promise.all(Array.from(document.images).map(i=>i.decode()))")
        if static:
            page.screenshot(path="runtime/overview.png", full_page=True)
        el("#filter").select_option("reject")
        expect(el("#parts button")).to_have_count(5)
        el("#parts button").last.click()
        expect(el("#part")).to_contain_text("R-10")
        el("#play").click()
        expect(el("#play")).to_have_text("Ⅱ")
        el("#play").click()
        with page.expect_download() as save:
            el("#export").click()
        assert len(save.value.path().read_text().splitlines()) == 13
        el("#metricTab").click()
        expect(el("#results tr")).to_have_count(6)
        expect(el("#interpret")).to_contain_text("Haarrisse")
        el("#set").select_option("images")
        expect(el("#interpret")).to_contain_text("Standardlicht")
        el("#mainTab").click()
        el("#demo").select_option("image")
        expect(el("#parts button")).to_have_count(1, timeout=20000)
        expect(el("#capture")).to_contain_text("Einzelbild")
        if not static:
            el("#file").set_input_files("runtime/media/normal.png")
            expect(el("#capture")).to_have_text("Eigene Aufnahme", timeout=20000)
            expect(el("#badge")).not_to_have_text("Ausschuss")
        el("#demo").select_option("glare")
        expect(el("#capture")).to_contain_text("Dauerreflexion", timeout=60000)
        expect(el("#message")).to_contain_text("manuell prüfen")
        el("#demo").select_option("stress")
        expect(el("#capture")).to_contain_text("Störlicht", timeout=60000)
        page.set_viewport_size({"width": 390, "height": 845})
        assert page.evaluate("document.body.scrollWidth <= window.innerWidth")
        if static:
            page.screenshot(path="runtime/mobile.png", full_page=True)
        assert not errors, errors
        browser.close()
        print("Browser passed", "offline" if static else "server")


def main():
    exercise(Path("runtime/inspect.html").resolve().as_uri(), True)
    if "--offline" in sys.argv:
        return
    url = "http://127.0.0.1:18058"
    server = subprocess.Popen([sys.executable, "-m", "ringscope", "serve", "--port", "18058"])
    try:
        for _ in range(120):
            try:
                with build_opener(ProxyHandler({})).open(url + "/healthz", timeout=2):
                    break
            except OSError:
                time.sleep(0.25)
        else:
            raise TimeoutError("Local API did not start")
        exercise(url, False)
    finally:
        server.terminate()
        server.wait(timeout=20)


if __name__ == "__main__":
    main()
