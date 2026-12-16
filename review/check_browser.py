import json
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


def wait_for(page, condition):
    deadline = time.monotonic() + 8
    while not page.evaluate(condition):
        if time.monotonic() > deadline:
            raise AssertionError(condition)
        page.wait_for_timeout(50)


def check(browser, origin):
    def visit(user, width):
        context = browser.new_context(viewport={"width": width, "height": 900},
                                      extra_http_headers={"Tailscale-User-Login": user},
                                      permissions=["clipboard-read", "clipboard-write"])
        page = context.new_page()
        page.on("pageerror", lambda e: print("Browser error", e))
        page.goto(origin)
        expect(page.locator("#play")).to_be_enabled()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        return page

    first = visit("one", 1280)
    second = visit("two", 390)
    first.locator("#play").click()
    wait_for(first, "document.querySelector('video').currentTime > 0.6")
    first.locator("#play").click()
    times = first.locator("video").evaluate_all("vs => vs.map(v => v.currentTime)")
    assert abs(times[0] - times[1]) < .15
    first.locator("#cues button").nth(2).click()
    first.locator("[data-kind=idea]").click()
    first.locator("textarea").fill("Hold the landing a little longer.")
    first.locator("#save").click()
    expect(second.locator("#notes")).to_contain_text("Hold the landing", timeout=12000)
    second.locator("#notes button").first.click()
    expect(second.locator("#stamp")).to_have_text("0:04.80")
    second.locator("[data-kind=B]").click()
    second.locator("#save").click()
    expect(first.locator("#notes")).to_contain_text("Prefers B", timeout=12000)
    first.locator("#share").click()
    link = first.evaluate("navigator.clipboard.readText()")
    second.goto(link)
    expect(second.locator("#stamp")).to_have_text("0:04.80")
    first.locator("#cues button").first.click()
    for page, file in [(first, "desktop.png"), (second, "mobile.png")]:
        wait_for(page, "Array.from(document.querySelectorAll('video')).every(v => !v.seeking && v.readyState >= 2)")
        page.screenshot(path=file, full_page=True)
    second.select_option("#library", index=1)
    expect(second.locator("#title")).to_have_text("Title and reaction")
    expect(second.locator("#notes")).to_contain_text("No notes yet")
    second.goto(origin + "/#review=missing")
    expect(second.locator("#title")).to_contain_text("unavailable")


with tempfile.TemporaryDirectory() as scratch, sync_playwright() as playwright:
    root = Path(scratch)
    for name in ["reviews.json", "previous.mp4", "original.mp4", "gameplay.mp4"]:
        shutil.copyfile(Path(sys.argv[1]) / name, root / name)
    origin = "http://127.0.0.1:3968"
    (root / "access.json").write_text(json.dumps({"origin": origin, "reviewers": {"one": "Alex", "two": "Jamie"}}))
    server = subprocess.Popen(["node", str(Path(__file__).with_name("server.mjs")), scratch])
    try:
        browser = playwright.chromium.launch()
        assert server.poll() is None
        check(browser, origin)
        browser.close()
        print("Shared playback, notes, links, switching and mobile layout passed")
    finally:
        server.terminate()
        server.wait()
