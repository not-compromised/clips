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
    errors = []

    def visit(user, width):
        context = browser.new_context(viewport={"width": width, "height": 900},
                                      extra_http_headers={"Tailscale-User-Login": user},
                                      permissions=["clipboard-read", "clipboard-write"])
        page = context.new_page()
        page.on("pageerror", lambda error: errors.append(error))
        page.route("**/reviews", lambda route: route.abort())
        page.goto(origin + "/?from=share")
        expect(page.locator("#share")).to_be_disabled()
        page.unroute("**/reviews")
        page.reload()
        expect(page.locator("#play")).to_be_enabled()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        return page

    first = visit("one", 1280)
    second = visit("two", 390)
    assert first.locator("[data-kind][aria-pressed]").count() == 4
    first.locator("video").nth(1).evaluate("""v => {
        v.play = () => Promise.reject(new Error('test'))
    }""")
    first.locator("#play").click()
    expect(first.locator("#problem")).to_contain_text("Could not play")
    first.locator("video").nth(1).evaluate("v => delete v.play")
    first.locator("#play").click()
    wait_for(first, "document.querySelector('video').currentTime > 0.6")
    expect(first.locator("#problem")).to_be_empty()
    for state, value, event in [("readyState", 2, "waiting"), ("seeking", True, "seeking")]:
        videos = first.locator("video")
        videos.nth(1).evaluate("""(v, [state, value, event]) => {
            v.pause()
            Object.defineProperty(v, state, {value, configurable: true})
            v.dispatchEvent(new Event(event))
        }""", [state, value, event])
        first.wait_for_timeout(180)
        assert videos.evaluate_all("vs => vs.every(v => v.paused)"), "Both cuts must wait"
        held = videos.first.evaluate("v => v.currentTime")
        first.wait_for_timeout(150)
        assert videos.first.evaluate("v => v.currentTime") == held
        videos.nth(1).evaluate("""(v, state) => {
            delete v[state]
            v.dispatchEvent(new Event(state === 'seeking' ? 'seeked' : 'canplay'))
        }""", state)
        wait_for(first, f"Array.from(document.querySelectorAll('video')).every(v => !v.paused && v.currentTime > {held + .12})")
    first.locator("#play").click()
    times = first.locator("video").evaluate_all("vs => vs.map(v => v.currentTime)")
    assert abs(times[0] - times[1]) <= .09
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
    first.mouse.move(0, 0)
    expect(first.locator("#share")).to_have_text("Copy moment link")
    for page, file in [(first, "desktop.png"), (second, "mobile.png")]:
        wait_for(page, "Array.from(document.querySelectorAll('video')).every(v => !v.seeking && v.readyState >= 2)")
        if len(sys.argv) > 1:
            page.screenshot(path=file, full_page=True)
    second.select_option("#library", index=1)
    expect(second.locator("#title")).to_have_text("Title and reaction")
    expect(second.locator("#notes")).to_contain_text("No notes yet")
    second.goto(origin + "/#review=missing")
    expect(second.locator("#title")).to_contain_text("unavailable")
    assert not errors, errors


with tempfile.TemporaryDirectory() as scratch, sync_playwright() as playwright:
    root = Path(scratch)
    shutil.copyfile(Path(__file__).with_name("example.json"), root / "reviews.json")
    for i, name in enumerate(["previous.mp4", "original.mp4", "gameplay.mp4"]):
        if len(sys.argv) > 1:
            shutil.copyfile(Path(sys.argv[1]) / name, root / name)
        else:
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=180x320:r=24:d=8",
                            "-vf", f"hue=h={90 * i}", "-c:v", "libx264", "-preset", "ultrafast",
                            "-movflags", "+faststart", str(root / name)], check=True)
    origin = "http://127.0.0.1:0"
    (root / "access.json").write_text(json.dumps({"origin": origin, "reviewers": {"one": "Alex", "two": "Jamie"}}))
    server = subprocess.Popen(["node", str(Path(__file__).with_name("server.mjs")), scratch], stdout=subprocess.PIPE)
    try:
        origin = f"http://127.0.0.1:{int(server.stdout.readline())}"
        browser = playwright.chromium.launch()
        assert server.poll() is None
        check(browser, origin)
        browser.close()
        print("Shared playback, notes, links, switching and mobile layout passed")
    finally:
        server.terminate()
        server.wait()
