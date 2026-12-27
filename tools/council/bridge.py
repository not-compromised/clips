"""The Clips window in an ordinary browser, for judging it on synthetic shorts (tools/council/fixtures.py).

    python tools/council/bridge.py <fixtures folder> [--port 8765] [--fonts <folder with selawk*.ttf>]

It listens on this machine only, and works from another device when something private in front of it, such
as Tailscale Serve, passes it on: videos and pictures come from the page's own address, under /media/.

Serves clips/ui as it is, with one extra script that stands in for pywebview: every
window.pywebview.api call is forwarded to app.Api() running in trial mode on the fixtures folder (the
watcher, Twitch checks and T3 are off, and no connection is ever made), and "pywebviewready" is fired
once the page has loaded. Windows-only parts are stood in for: the scheduled task's state, the
clipboard, Explorer, the file dialog, the streams Twitch has saved, and the program that makes shorts (a
make shows its steps over a few seconds and writes nothing).

/ctl/<name> changes what the stand-ins say, for capturing each state: watcher, job, clear_jobs, ask,
clipboard. Lives in tools/, so a release never ships it.
"""
import argparse
import datetime as dt
import http.server
import json
import os
import shutil
import socket
import sys
import threading
import time
import uuid

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CLIPS = os.path.join(ROOT, "clips")
UI = os.path.join(CLIPS, "ui")
sys.path.insert(0, CLIPS)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import app  # noqa: E402
import fixtures  # noqa: E402
import shorts  # noqa: E402
import videos  # noqa: E402

SHIM = r"""
(() => {
  const call = (name, args) => fetch("/api/" + name, {method: "POST", body: JSON.stringify(args)}).then(r => r.json());
  window.pywebview = {api: new Proxy({}, {get: (_, name) => typeof name === "string" ? (...args) => call(name, args) : undefined})};
  window.addEventListener("load", () => setTimeout(() => window.dispatchEvent(new Event("pywebviewready")), 30));
})();
"""

WINDOW_MIN_WIDTH = 900  # as app.main() makes the window, so a phone shows all of it and can zoom in

CTL = {"watcher": {"exists": True, "on": False, "next": "", "last": ""}, "clipboard": ""}
FONT_CSS = """@font-face { font-family: "Segoe UI"; src: url("/fonts/selawk.ttf"); font-weight: 400; }
@font-face { font-family: "Segoe UI"; src: url("/fonts/selawksb.ttf"); font-weight: 600; }
@font-face { font-family: "Segoe UI"; src: url("/fonts/selawkb.ttf"); font-weight: 700 900; }
@font-face { font-family: "Segoe UI"; src: url("/fonts/selawkl.ttf"); font-weight: 300; }
"""


def fake_job(api, label, args, after=None, key=None, **_):
    """What a make looks like in the window, without making anything: the four steps over ~40 s."""
    job_id = "f" + uuid.uuid4().hex[:8]
    with app._lock:
        app._jobs[job_id] = {"label": label, "state": "running", "line": "Starting", "key": key, "step": 0,
                             "started": time.time()}

    def run():
        for _, step, words in app.Api.STEPS:
            time.sleep(10)
            with app._lock:
                if job_id in app._jobs and app._jobs[job_id]["state"] == "running":
                    app._jobs[job_id].update(step=step, line=words)
    threading.Thread(target=run, daemon=True).start()
    return job_id


def no_connection(address, *_, **__):
    raise OSError(f"the page made for judging connects to nothing, so not to {address[0]}")


def made_up_streams():
    now = dt.datetime.now(dt.timezone.utc)
    return [{"video": str(1000 + days), "title": f"Made-up stream: {game}", "length": 3600.0 * hours, "game": game,
             "date": (now - dt.timedelta(days=days)).date().isoformat(), "ended": now - dt.timedelta(days=days), "live": False}
            for days, hours, game in ((1, 3, "GTA VI"), (3, 2, "Rocket League"))]


def setup(folder):
    socket.create_connection = no_connection
    videos.saved_broadcasts = made_up_streams
    app.use_folder(folder)
    shorts.STATE = os.path.join(folder, "state")
    shorts.LOG = os.path.join(shorts.STATE, "log.txt")
    app.task_state = lambda: dict(CTL["watcher"])
    app.set_clipboard = lambda text: CTL.__setitem__("clipboard", text)
    app.Api.reveal = lambda self, name: ({"ok": True} if os.path.isfile(os.path.join(shorts.OUT_DIR, os.path.basename(name)))
                                         else {"ok": False, "error": "That file isn't in the folder any more."})
    app.Api.open_folder = lambda self: None
    app.Api._job = fake_job
    app.Api.choose_files = lambda self, title="": self.add_files(CTL.get("choose", []), title)
    shorts.probe = lambda p: (1080, 1920, 5.0 if "dropped" in p else 7200.0)
    app.migrate_scores()
    app.start_video_server()


def ctl(name, body):
    if name == "watcher":
        CTL["watcher"].update(body)
    elif name == "job":  # {"label", "state", "line", "step", "seconds", "key"}
        job_id = body.pop("id", "c" + uuid.uuid4().hex[:8])
        seconds = body.pop("seconds", 0)
        again = body.pop("again", False)
        with app._lock:
            app._jobs[job_id] = dict({"key": None, "step": 0, "line": ""}, **body, started=time.time() - seconds)
            if again:  # a failed make that "Try again" starts once more
                app._retry[job_id] = (body["label"], ["make"], None, None)
    elif name == "clear_jobs":
        with app._lock:
            app._jobs.clear()
    elif name == "choose":
        CTL["choose"] = body.get("paths", [])
    elif name == "reset":  # every state back as fixtures.py makes it
        with app._lock:
            app._jobs.clear()
        app._asks.clear()
        CTL["watcher"] = {"exists": True, "on": False, "next": "", "last": ""}
        CTL["failing"] = set()
        for entry in os.listdir(shorts.OUT_DIR):
            full = os.path.join(shorts.OUT_DIR, entry)
            shutil.rmtree(full) if os.path.isdir(full) else os.remove(full)
        fixtures.main(shorts.OUT_DIR)  # with fresh times; the videos come from fixtures' cache
    elif name == "remove":  # a short's video gone from the folder behind the window's back
        os.remove(os.path.join(shorts.OUT_DIR, os.path.basename(body["name"])))  # a name in the folder, nothing else
    elif name == "pairback":  # T3 finished: versions 2 A and B of a short being re-edited
        key, name = body["key"], body["name"]
        stem = os.path.splitext(name)[0]
        for label, style in (("A", "Straight in"), ("B", "Tight")):
            shutil.copyfile(os.path.join(shorts.OUT_DIR, name), os.path.join(shorts.OUT_DIR, f"{stem} v2 {label}.mp4"))
            with open(os.path.join(shorts.OUT_DIR, stem + ".txt"), encoding="utf-8") as f:
                txt = f.read().replace("Trimmed:", f"Version: 2 {label}\nStyle: {style}\nChanges: Cut to the last fight; Sound evened out\nTrimmed:")
            with open(os.path.join(shorts.OUT_DIR, f"{stem} v2 {label}.txt"), "w", encoding="utf-8") as f:
                f.write(txt)
        edits = app.load_reedits()
        for e in edits:
            if e["key"] == key:
                e["status"] = "done"
        app.save_reedits(edits)
        data = app.load_scores()
        data[key].pop("changes", None)
        app.save_scores(data)
    elif name == "fail":  # make one of the window's saves fail, or work again
        CTL.setdefault("failing", set())
        (CTL["failing"].add if body.get("on") else CTL["failing"].discard)(body["method"])
    elif name == "log":
        with open(shorts.LOG, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S") + "  " + body["line"] + "\n")
    return {"ok": True, "clipboard": CTL["clipboard"]}


class Handler(app.VideoHandler):
    api = None
    fonts = None

    def send(self, data, kind, code=200):
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = self.path.split("?")[0]
        if path in ("/", "/index.html"):
            with open(os.path.join(UI, "index.html"), encoding="utf-8") as f:
                html = f.read()
            extra = '<script src="/bridge.js"></script>'
            if self.fonts:
                extra = '<link rel="stylesheet" href="/fonts.css">' + extra
            html = html.replace('<script src="app.js"></script>', extra + '<script src="app.js"></script>')
            html = html.replace("width=device-width, initial-scale=1", f"width={WINDOW_MIN_WIDTH}")
            self.send(html.encode(), "text/html; charset=utf-8")
        elif path == "/bridge.js":
            self.send(SHIM.encode(), "text/javascript")
        elif path == "/fonts.css":
            self.send(FONT_CSS.encode(), "text/css")
        elif path.startswith("/fonts/") and self.fonts:
            with open(os.path.join(self.fonts, os.path.basename(path)), "rb") as f:
                self.send(f.read(), "font/ttf")
        elif path.endswith((".js", ".css")) and os.path.isfile(os.path.join(UI, os.path.basename(path))):
            with open(os.path.join(UI, os.path.basename(path)), "rb") as f:
                self.send(f.read(), "text/javascript" if path.endswith(".js") else "text/css")
        elif path.startswith("/media/"):
            self.path = self.path[len("/media"):]
            super().do_GET()
        else:
            self.send(b"", "text/plain", 404)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"null")
        if self.path.startswith("/api/"):
            method = self.path[5:]
            if method == "state" and method in CTL.get("failing", set()):  # the app not answering at all
                self.send(b"", "text/plain", 500)
                return
            result = ({"ok": False, "error": "could not save"} if method in CTL.get("failing", set())
                      else getattr(self.api, method)(*(body or [])))
        elif self.path.startswith("/ctl/"):
            result = ctl(self.path[5:], body or {})
        else:
            self.send(b"", "text/plain", 404)
            return
        text = json.dumps(result).replace(f"http://127.0.0.1:{app.VIDEO_PORT}/", "/media/")
        self.send(text.encode(), "application/json")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("folder")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--fonts")
    a = ap.parse_args()
    setup(os.path.abspath(a.folder))
    Handler.api = app.Api()
    Handler.fonts = a.fonts
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", a.port), Handler)
    print(f"http://127.0.0.1:{srv.server_address[1]}/", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
