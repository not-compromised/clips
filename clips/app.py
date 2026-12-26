"""Clips: the home base for shorts. Watcher switch, the shorts waiting to be posted, judging.

Start it with "Clips" in the Start menu, or: .venv\\Scripts\\pythonw.exe app.py
"""
import contextlib
import datetime as dt
import hashlib
import html
import http.server
import json
import os
from pathlib import Path
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import shorts  # noqa: E402
import compare  # noqa: E402
import editor  # noqa: E402
import style  # noqa: E402
import voice  # noqa: E402
import insights  # noqa: E402
import serverlink  # noqa: E402
import updates  # noqa: E402

TASK = "Inviser clip watcher"
BACKUP_TASK = "Inviser clips backup"  # backup.py, the daily copy to the stream PC
EVERY_MINUTES = 15
MAX_TITLE = 60
VIDEO_CHUNK = 2 << 20  # the player gets the video in 2 MB pieces, so no file stays open for long
SCORES = os.path.join(shorts.STATE, "scores.json")
OLD_SCORES = os.path.join(HERE, "scores.json")  # where scores were kept before 2026-11-28, inside the code
DROPS = os.path.join(shorts.STATE, "drops.json")
REEDITS = os.path.join(shorts.STATE, "reedits.json")
IDS = None  # where the clip IDs are saved; None: in the state folder (shorts.ids_path)
STYLE = None  # My style's file; None: style.json in the state folder
SETTINGS = None  # what the Settings panel saves; None: settings.json in the state folder
PREVIEW = "style preview"  # the folder in the shorts folder for My style's before and after; never judged
WEBHOOK_SERVICE = "stream-clips-t3-drop"  # Windows Credential Manager entry holding the T3 task's link
REEDIT_SERVICE = "stream-clips-t3-reedit"  # the same for the task that makes A/B versions from his notes
TALK_SERVICE = "stream-clips-t3-talk"  # and for the one that opens a thread to work on a clip with him
OTHER = shorts.OTHER_VERSIONS  # versions that lost an A/B pick or were replaced, kept here; nothing is deleted
REEDIT_WAIT = 60  # seconds after Send before a short goes to be re-edited, so Undo can still stop it
STUCK_AFTER = dt.timedelta(hours=3)  # a re-edit with T3 this long can be sent again, like a long video
VIDEO_EXT = (".mp4", ".mkv", ".mov", ".webm", ".flv", ".m4v", ".avi", ".ts")
CATEGORIES = ["Moment", "Hook", "Framing", "Captions", "Title", "Overall"]
PLATFORMS = ("youtube", "tiktok")
ASIDE = shorts.ASIDE  # nothing in it is deleted
if shorts.INSTALLED:  # Clips.exe has no console; clips-cli.exe does, so a make's progress can be read
    EXE_DIR = os.path.dirname(sys.executable)
    SHORTS = [os.path.join(EXE_DIR, "clips-cli.exe")]
    WATCH_EXE = os.path.join(EXE_DIR, "Clips.exe")
    WATCH_ARGS = "watch"
    WATCH_CMD = f'"{WATCH_EXE}" {WATCH_ARGS}'
    BACKUP_ARGS = "backup"
else:
    SHORTS = [os.path.join(HERE, ".venv", "Scripts", "python.exe"), os.path.join(HERE, "shorts.py")]
    WATCH_EXE = os.path.join(HERE, ".venv", "Scripts", "pythonw.exe")
    WATCH_ARGS = f'"{os.path.join(HERE, "shorts.py")}" watch'
    WATCH_CMD = f'"{WATCH_EXE}" {WATCH_ARGS}'
    BACKUP_ARGS = f'"{os.path.join(HERE, "backup.py")}"'
# The scheduled tasks that run Clips with no window, each with what it is given; both run WATCH_EXE
TASKS = {TASK: WATCH_ARGS, BACKUP_TASK: BACKUP_ARGS}
NO_WINDOW = shorts.NO_WINDOW
TRIAL = False  # set by use_folder: a trial run never touches the watcher, Twitch checks or T3

_lock = threading.Lock()
_one_at_a_time = threading.Lock()  # each make takes about 2 GB of memory; several dropped files wait in turn
_asks = {}  # id -> a video file waiting for "remake it?"
_jobs = {}  # id -> {"label", "state": running|done|failed|skipped, "line", "key", "step", "started"}
_retry = {}  # job id -> what started it, so a failed one can be tried again from the window
_style_preview = {}  # My style's latest before and after: {"name": preview file, "short": its short, "values"}
_voice = {"rec": None}  # the recording under way while the person talks instead of typing; one at a time


def _run(args):
    return subprocess.run(args, capture_output=True, text=True, creationflags=NO_WINDOW)


read_txt = shorts.read_txt  # the program reads the same .txt


short_key = shorts.short_key


def link_paths():
    """Where the "Make new shorts on" choice and the server's last answer are kept: a trial run keeps
    them in its own folder."""
    if TRIAL:
        return serverlink.Paths(shorts.OUT_DIR, shorts.OUT_DIR, style_path(), os.path.join(shorts.OUT_DIR, "caption names.txt"))
    return serverlink.pc_paths()


def style_path():
    return STYLE or style.path_in(shorts.STATE)


def settings_path():
    return SETTINGS or os.path.join(shorts.STATE, "settings.json")


def my_style_args(snapshot=None):
    """The style a make uses: a short's own (a remake keeps its look), else the saved one."""
    if snapshot is None:
        now = style.read(style_path())
        snapshot = style.snapshot(now["revision"], now["values"])
    return ["--my-style", snapshot]


def edit_args(info):
    """The choices a remake keeps: this short's opening, caption font, look and the style it was made
    with (a short from before My style keeps the built-in one)."""
    font = info.get("caption_font")
    look = shorts.parse_look(info.get("look"))
    revision, values = style.of_short(info)
    return (opening_args(info.get("opening")) + (["--caption-font", shorts.caption_font(info)] if font else [])
            + (["--look", shorts.look_text(look)] if look else []) + my_style_args(style.snapshot(revision, values)))


def opening_args(opening):
    if opening == "off":
        return ["--no-hook"]
    if opening and re.fullmatch(r"\d+(?:\.\d+)?", opening):
        return ["--hook-at", opening]
    return []


def remake_args(info, title=None, whole=False):
    """The command that makes this short again, from its Twitch clip or its source file."""
    if info.get("url"):
        args = [*SHORTS, "make", info["url"]]
    elif info.get("source") and os.path.isfile(info["source"]):
        args = [*SHORTS, "make", info["source"]]
        m = re.match(r"([\d.]+) s to ([\d.]+) s", info.get("moment", ""))
        if m:
            args += ["--start", m.group(1), "--end", m.group(2)]
    else:
        return None
    args += ["--out", shorts.OUT_DIR]
    if title:
        args += ["--title", title]
    if whole or info.get("trimmed", "").startswith("off"):
        args.append("--no-trim")
    return args + edit_args(info)


def load_scores():
    for path in (SCORES, OLD_SCORES):  # the old place only until the first save writes the new one
        try:
            with open(path, encoding="utf-8") as f:
                return json.load(f)
        except FileNotFoundError:
            continue
        except json.JSONDecodeError:
            return {}
    return {}


def save_scores(data):
    os.makedirs(os.path.dirname(SCORES), exist_ok=True)
    tmp = SCORES + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1, ensure_ascii=False)
    os.replace(tmp, SCORES)


def import_scores(path):
    """Bring in judging saved somewhere else, such as an older copy of the app. The scores and note
    are taken from wherever they were updated last, and Send from wherever it happened last, since
    the app writes the two at different times. Returns how many shorts changed.
    Run it only while no Clips window uses this copy's scores."""
    try:
        with open(path, encoding="utf-8") as f:
            other = json.load(f)
    except (OSError, json.JSONDecodeError):
        return 0
    with _lock:
        data = load_scores()
        changed = 0
        for key, theirs in other.items():
            mine = data.get(key)
            merged = dict(mine) if mine else {}
            if mine is None or str(theirs.get("updated") or "") > str(mine.get("updated") or ""):
                merged.update({k: v for k, v in theirs.items() if k != "sent"})
            # Only a Send newer than anything said here: one taken back here stays taken back.
            if str(theirs.get("sent") or "") > max(str(merged.get("sent") or ""), str(merged.get("unsent") or "")):
                merged["sent"] = theirs["sent"]
            if merged != mine:
                data[key] = merged
                changed += 1
        if changed:
            save_scores(data)
    return changed


def load_drops():
    try:
        with open(DROPS, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return []


def save_drops(drops):
    os.makedirs(os.path.dirname(DROPS), exist_ok=True)
    tmp = f"{DROPS}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(drops, f, indent=1, ensure_ascii=False)
    os.replace(tmp, DROPS)


def stuck(edit):
    """A re-edit that went to T3 three hours ago or more and never came back."""
    try:
        return dt.datetime.now() - dt.datetime.fromisoformat(edit.get("sent_at") or edit["added"]) >= STUCK_AFTER
    except (KeyError, ValueError):
        return True


def load_reedits():
    try:
        with open(REEDITS, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return []


def save_reedits(edits):
    os.makedirs(os.path.dirname(REEDITS), exist_ok=True)
    tmp = f"{REEDITS}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(edits, f, indent=1, ensure_ascii=False)
    os.replace(tmp, REEDITS)


def task_state():
    p = _run(["schtasks", "/query", "/tn", TASK, "/fo", "csv", "/v"])
    if p.returncode != 0:
        return {"exists": False, "on": False}
    lines = [l for l in p.stdout.splitlines() if l.strip()]
    import csv
    rows = list(csv.reader(lines))
    head, row = rows[0], rows[1]
    d = dict(zip(head, row))
    status = d.get("Scheduled Task State") or d.get("Status") or ""
    return {"exists": True, "on": status.strip().lower() != "disabled",
            "next": d.get("Next Run Time", ""), "last": d.get("Last Run Time", "")}


def _task_xml(name):
    p = _run(["schtasks", "/query", "/tn", name, "/xml"])
    return p.stdout.replace("\x00", "") if p.returncode == 0 else None


def task_program(name, xml=None):
    """The program a scheduled task starts, read from its XML, whose names are the same in every Windows
    language; None when there is no such task."""
    xml = _task_xml(name) if xml is None else xml
    if xml is None:
        return None
    m = re.search(r"<Command>(.*?)</Command>", xml, re.S)
    return os.path.normcase(html.unescape(m.group(1)).strip().strip('"')) if m else ""


def tasks_run_this_copy():
    """The tasks made for another copy of Clips (the one before the installer) run this one from now on.
    Each is made again from its own XML with only the program changed, so its times and its on or off
    stay; schtasks /change /tr would ask for the account's password. Its working folder goes: it was the
    other copy's, and nothing here needs one."""
    for name, args in TASKS.items():
        xml = before = _task_xml(name)
        if xml is None or task_program(name, xml) == os.path.normcase(WATCH_EXE):
            continue
        action = f"<Command>{html.escape(WATCH_EXE)}</Command><Arguments>{html.escape(args)}</Arguments>"
        xml = re.sub(r"<Command>.*?</Command>(\s*<Arguments>.*?</Arguments>)?(\s*<WorkingDirectory>.*?</WorkingDirectory>)?",
                     lambda m: action, xml, count=1, flags=re.S)
        path = os.path.join(shorts.STATE, f"{name}.xml")
        os.makedirs(shorts.STATE, exist_ok=True)
        with open(path, "w", encoding="utf-16") as f:
            f.write(xml)
        if _task_xml(name) != before:
            continue  # switched on or off meanwhile: the next start points it
        p = _run(["schtasks", "/create", "/tn", name, "/xml", path, "/f"])
        if p.returncode != 0:
            shorts.log(f"{name} still runs another copy of Clips: {(p.stderr or p.stdout).strip()}")


def tasks_leave_with_this_copy():
    """Uninstalling: a task that runs this copy would run a program that is gone, so it goes too.
    Switching the watcher on in another copy makes it again."""
    for name in TASKS:
        if task_program(name) == os.path.normcase(WATCH_EXE):
            _run(["schtasks", "/delete", "/tn", name, "/f"])


# How a log line reads in the window. The log file itself keeps everything.
PLAIN_LOG = (
    (r"making one: (.+)", lambda m: "Started a short from " + (
        "a clip link" if "twitch" in m[1] else os.path.basename(m[1].replace("\\", "/")))),
    (r"making: (['\"])(.*)\1 \(", lambda m: f"Started a short: {m[2]}"),  # repr() quotes: '...', or "..." when the title has an apostrophe
    (r"ready: (.+)", lambda m: "Finished: " + os.path.splitext(re.split(r"[\\/]", m[1])[-1])[0]),
    (r"skipped: (.+)", lambda m: f"Skipped a clip: {m[1]}"),
    (r"(\d+) clips in the last \d+ days, (\d+) to make", lambda m: f"Checked Twitch: {m[1]} clips this week, {m[2]} new"),
    (r"live on Twitch", lambda m: "You're live: making shorts slowly in the background, so the game keeps its speed"),
    (r"you went live", lambda m: "You went live: carrying on slowly in the background"),
    (r"could not ask Twitch", lambda m: "Couldn't ask Twitch whether you're live: working slowly in the background"),
    (r"watcher switched (on|off)", lambda m: f"Watcher switched {m[1]}"),
    (r"failed \(try (\d+) of (\d+)\)", lambda m: f"A clip didn't work (try {m[1]} of {m[2]})"),
    (r"check failed", lambda m: "A check didn't work"),
    (r"another check is still running", lambda m: "A check was already running"),
    (r"from your server: (.+)", lambda m: "From your server: " + os.path.splitext(m[1])[0]),
    (r"can't reach your server", lambda m: "Can't reach your server"),
    (r"your server has not answered since (\S+ \S+)", lambda m: f"Your server has been away since {m[1]}: this PC makes new shorts"),
    (r"your server answers again", lambda m: "Your server answers again: it makes new shorts"),
)


def plain_log(lines):
    out, making = [], ""
    for line in lines:
        m = re.match(r"(\d{4}-\d\d-\d\d \d\d:\d\d):\d\d\s+(.*)", line)
        if not m:
            continue
        for pattern, words in PLAIN_LOG:
            found = re.match(pattern, m[2].strip())
            if found:
                at = dt.datetime.fromisoformat(m[1])
                day = "" if at.date() == dt.date.today() else f"{at:%b} {at.day}, "
                said = words(found)
                if said.startswith("Started a short: "):  # the watcher's own start; a make from the window
                    making = said.split(": ", 1)[-1]          # ("Started a short from …") is shown in its own card
                elif said.startswith(("Finished:", "Skipped")):
                    making = ""  # that one is over: a later failure is another clip's
                elif said.startswith("A clip didn't work"):
                    if making:  # say which one: the clip started last, still unfinished
                        said = said.replace("A clip didn't work", f"{making[:1].upper()}{making[1:]} didn't work", 1)
                    making = ""
                if said.startswith("Finished:"):  # its "Started" line has nothing more to say
                    started = next((i for i in range(len(out) - 1, -1, -1) if "  Started a short" in out[i]), None)
                    if started is not None:
                        del out[started]
                out.append(f"{day}{at.strftime('%I:%M %p').lstrip('0')}  {said}")
                break
    return out


def log_tail(n=8):
    try:
        with open(shorts.LOG, encoding="utf-8") as f:
            lines = f.read().splitlines()
    except OSError:
        return []
    return plain_log(lines[-80:])[-n:]


# ---------------------------------------------------------------- clipboard
def _clipboard():
    import ctypes
    user32, kernel32, H = ctypes.windll.user32, ctypes.windll.kernel32, ctypes.c_void_p
    kernel32.GlobalAlloc.restype = H
    kernel32.GlobalAlloc.argtypes = [ctypes.c_uint, ctypes.c_size_t]
    kernel32.GlobalLock.restype = H
    kernel32.GlobalLock.argtypes = kernel32.GlobalUnlock.argtypes = [H]
    user32.OpenClipboard.argtypes = [H]
    user32.SetClipboardData.argtypes = [ctypes.c_uint, H]
    user32.GetClipboardData.restype = H
    for _ in range(20):  # another program may be holding it for a moment
        if user32.OpenClipboard(None):
            return ctypes, user32, kernel32
        time.sleep(0.05)
    raise OSError("the clipboard is busy")


def set_clipboard(text):
    ctypes, user32, kernel32 = _clipboard()
    try:
        data = (text + "\0").encode("utf-16-le")
        handle = kernel32.GlobalAlloc(2, len(data))  # movable memory, which the clipboard then owns
        ctypes.memmove(kernel32.GlobalLock(handle), data, len(data))
        kernel32.GlobalUnlock(handle)
        user32.EmptyClipboard()
        if not user32.SetClipboardData(13, handle):  # 13: Unicode text
            raise OSError("Windows refused it")
    finally:
        user32.CloseClipboard()


def get_clipboard():
    ctypes, user32, kernel32 = _clipboard()
    try:
        handle = user32.GetClipboardData(13)
        if not handle:
            return None
        text = ctypes.wstring_at(kernel32.GlobalLock(handle))
        kernel32.GlobalUnlock(handle)
        return text
    finally:
        user32.CloseClipboard()


# ---------------------------------------------------------------- thumbnails and lengths
_thumb_queue = queue.Queue()
_thumb_asked = set()


def thumb_dir():
    return os.path.join(shorts.STATE, "thumbs")


def thumb_id(name, stamp):
    return hashlib.sha1(f"{shorts.OUT_DIR}|{name}|{stamp}".encode()).hexdigest()[:20]


def make_thumb(path, ident):
    """A small still from 4 s in (after the title card) and the video's length."""
    import cv2
    import numpy as np
    cap = cv2.VideoCapture(path)
    try:
        fps = cap.get(cv2.CAP_PROP_FPS) or 0
        frames = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0
        seconds = frames / fps if fps else 0
        cap.set(cv2.CAP_PROP_POS_MSEC, 1000 * min(4.0, seconds / 2))
        ok, frame = cap.read()
    finally:
        cap.release()
    os.makedirs(thumb_dir(), exist_ok=True)
    if ok:
        jpg = cv2.imencode(".jpg", cv2.resize(frame, (135, 240), interpolation=cv2.INTER_AREA))[1]
        np.asarray(jpg).tofile(os.path.join(thumb_dir(), ident + ".jpg"))  # any folder name, accents and all
    with open(os.path.join(thumb_dir(), ident + ".json"), "w", encoding="utf-8") as f:
        json.dump({"seconds": round(seconds, 1)}, f)


def thumb_worker():
    while True:
        path, ident = _thumb_queue.get()
        try:
            make_thumb(path, ident)
        except Exception:
            pass  # no thumbnail is not worth stopping for


def thumb_for(path, name, stamp):
    """(thumbnail address or None, length in seconds or None)."""
    ident = thumb_id(name, stamp)
    try:
        with open(os.path.join(thumb_dir(), ident + ".json"), encoding="utf-8") as f:
            seconds = json.load(f).get("seconds")
    except (OSError, json.JSONDecodeError):
        if ident not in _thumb_asked:
            _thumb_asked.add(ident)
            _thumb_queue.put((path, ident))
        return None, None
    jpg = os.path.join(thumb_dir(), ident + ".jpg")
    return (f"http://127.0.0.1:{VIDEO_PORT}/thumb/{ident}.jpg" if os.path.isfile(jpg) else None), seconds


def stats(scores):
    """Averages over the finished shorts (their Finished scores), and how often each editing style won
    an A/B pick."""
    done = [e.get("final_scores") or e.get("scores") for e in scores.values() if e.get("sent")]
    done = [x for x in done if x]
    styles = {}
    for e in scores.values():
        for pair in (e.get("ab") or {}).values():
            won = pair.get("picked")
            for label in ("A", "B"):
                style = (pair.get(label) or {}).get("style")
                if won and style:
                    tally = styles.setdefault(style, {"won": 0, "lost": 0})
                    tally["won" if label == won else "lost"] += 1
    if not done:
        return {"count": 0, "styles": styles}
    avg = {}
    for c in CATEGORIES:
        values = [x[c] for x in done if x.get(c)]
        if values:
            avg[c] = round(sum(values) / len(values), 1)
    rest = [(c, v) for c, v in avg.items() if c != "Overall"]
    return {"count": len(done), "overall": avg.get("Overall"), "averages": avg, "styles": styles,
            "weakest": min(rest, key=lambda cv: cv[1]) if rest else None}


def last_check_line():
    try:
        with open(os.path.join(shorts.STATE, "last.json"), encoding="utf-8") as f:
            last = json.load(f)
        at = dt.datetime.fromisoformat(last["at"])
    except (OSError, ValueError, KeyError):
        return "No check has run yet."
    day = "" if at.date() == dt.date.today() else f"{at:%b} {at.day}, "
    return f"Last check {day}{at.strftime('%I:%M %p').lstrip('0')}: {last['text']}."


# ---------------------------------------------------------------- serving the videos to the window
# The window can't play files straight off the disk, so the shorts folder is served on this PC only
# (127.0.0.1), with byte ranges so the player can skip around.
VIDEO_PORT = 0


class VideoHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send_thumb(self, path):
        try:
            with open(path, "rb") as f:
                data = f.read()
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "max-age=86400")
            self.end_headers()
            self.wfile.write(data)
        except (ConnectionError, OSError):
            pass

    def do_GET(self):
        name = urllib.parse.unquote(self.path.lstrip("/").split("?")[0])
        m = re.fullmatch(r"thumb/([0-9a-f]{20}\.jpg)", name)
        if m:
            self.send_thumb(os.path.join(thumb_dir(), m.group(1)))
            return
        preview = re.fullmatch(r"cuts/([a-f0-9]{24})/((?:source|[a-f0-9]{16})\.mp4)", name)
        if preview:
            try:
                path = compare.media(Path(shorts.OUT_DIR).resolve() / "cut previews" / preview[1], preview[2])
            except ValueError:
                self.send_error(404)
                return
        elif name.startswith(PREVIEW + "/") and re.fullmatch(r"[^/\\:]+\.mp4", name[len(PREVIEW) + 1:]):
            path = os.path.join(shorts.OUT_DIR, PREVIEW, name[len(PREVIEW) + 1:])
        elif "/" in name or "\\" in name or ":" in name or not name.lower().endswith(".mp4"):
            self.send_error(404)
            return
        else:
            path = os.path.join(shorts.OUT_DIR, name)
        if not os.path.isfile(path):
            self.send_error(404)
            return
        size = os.path.getsize(path)
        start, end = 0, size - 1
        m = re.match(r"bytes=(\d*)-(\d*)", self.headers.get("Range", ""))
        if m:
            if m.group(1):
                start = int(m.group(1))
                if m.group(2):
                    end = min(int(m.group(2)), size - 1)
            elif m.group(2):
                start = max(0, size - int(m.group(2)))
            if start >= size:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                self.end_headers()
                return
            end = min(end, start + VIDEO_CHUNK - 1)
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        else:
            self.send_response(200)
        self.send_header("Content-Type", "video/mp4")
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1))
        self.end_headers()
        try:
            with open(path, "rb") as f:
                f.seek(start)
                left = end - start + 1
                while left > 0:
                    chunk = f.read(min(1 << 20, left))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    left -= len(chunk)
        except (ConnectionError, OSError):
            pass


def start_video_server():
    global VIDEO_PORT
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), VideoHandler)
    srv.daemon_threads = True
    VIDEO_PORT = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    threading.Thread(target=thumb_worker, daemon=True).start()


# The sentences the program writes on purpose. Anything else stays in the log.
OWN_REASONS = ("The source changed", "Choose a local file", "Try again when Twitch", "Choose a horizontal source", "this short has no", "This short changed", "Twitch has no clip at that link", "Twitch gave no clip to download", "only Twitch clip links",
               "Choose a moment after the opening", "There isn't room for a teaser",
               "a moment must be", "the new short was made, but", "Windows wouldn't start")


def why_failed(last):
    """The program's last line as a sentence he can act on."""
    reason = re.sub(r"^(failed: )?([\w.]*(Error|Exception):\s*)?", "", last).strip()
    if reason.startswith(OWN_REASONS):
        return reason
    if reason.endswith("is not installed"):
        return f"a tool it needs is missing ({reason[:-len(' is not installed')]}). Ask an agent in T3 to fix it."
    if reason.startswith("could not read frames"):
        return "couldn't read that video. It may be damaged."
    if re.search(r"getaddrinfo|urlopen|timed out|connection", reason, re.I):
        return "couldn't reach the internet. Try again in a moment."
    try:
        shorts.log(f"a job failed: {last}")
    except OSError:
        pass
    return "something went wrong in the program. Try once more; if it happens again, ask an agent in T3 to look at the log."


class Api:
    def __init__(self):
        self._installed_version = updates.current() if shorts.INSTALLED else ""

    def state(self):
        out_dir = shorts.OUT_DIR
        scores = load_scores()
        mine = style.read(style_path())
        found = {}
        names = os.listdir(out_dir) if os.path.isdir(out_dir) else []
        files = {}  # key -> [(version, label, mtime, name, path, st, info)]
        for name in names:
            if not name.lower().endswith(".mp4") or name.endswith(".part.mp4"):
                continue
            path = os.path.join(out_dir, name)
            try:
                st = os.stat(path)
            except OSError:
                continue
            info = read_txt(os.path.splitext(path)[0] + ".txt")
            version, label = shorts.version_of(info)
            files.setdefault(short_key(name, info), []).append((version, label, st.st_mtime_ns, name, path, st, info))
        found = {}
        for key, versions in files.items():
            s = scores.get(key, {})
            current, paired = self._on_screen(versions, s)
            top = current[0][0]
            pair = [self._shown(v, ((s.get("ab") or {}).get(str(top)) or {}).get(v[1]) or {}) for v in current] if paired else None
            version, label, _, name, path, st, info = current[0]
            made = dt.datetime.fromtimestamp(st.st_mtime)
            # The judging on screen belongs to one version: a newer one (from a T3 thread, say) starts blank.
            item = self._shown(current[0], s if s.get("version", 1) == version else {})
            item.update({
                "key": key, "version": version, "pair": pair, "made": made.strftime("%Y-%m-%d %H:%M"),
                "caption": s.get("caption", info.get("caption", "")), "postTitle": s.get("post_title"),
                "sent": bool(s.get("sent")), "sentAt": (s.get("sent") or "")[:10],
                "finalScores": s.get("final_scores") or {}, "posted": s.get("posted", {}),
                "rounds": [{k: r.get(k) for k in ("version", "file", "scores", "note", "at")} for r in s.get("rounds", [])],
                "changes": bool(s.get("changes")),
                "fresh": not s and (dt.datetime.now() - made) < dt.timedelta(hours=24),
                "reedit": None, "talk": None, "inMyStyle": style.of_short(info)[1] == mine["values"],
            })
            if info.get("preview"):
                try:
                    here = compare.folder(path)
                    item["offlineCut"] = ("Ready" if (here / "preview.json").exists() else
                                          "Will retry" if (here / "retry.json").exists() else
                                          "Waiting for offline check" if (here / "queued.json").exists()
                                          else "Full edit not queued")
                except (ValueError, OSError):
                    item["offlineCut"] = "Source unavailable"
            found[key] = item
        # By the clip's own date, so a remade short keeps its place in the list.
        items = sorted(found.values(), key=lambda i: (i["info"].get("date") or i["made"][:10], i["key"]), reverse=True)
        by_key = {i["key"]: i for i in items}
        for e in load_reedits():  # the newest re-edit and T3 thread of each short, as the window shows them
            if e["key"] in by_key:
                by_key[e["key"]]["talk" if e.get("kind") == "talk" else "reedit"] = dict(
                    {k: e.get(k) for k in ("id", "status", "result", "why", "sent_at", "added", "due", "version", "name")},
                    stuck=e["status"] in ("sent", "working") and stuck(e))
        if not TRIAL:
            threading.Thread(target=self._send_due, daemon=True).start()
        now = time.time()
        with _lock:
            jobs = [dict(v, id=k, seconds=int(now - v["started"]) if v["state"] == "running" else 0, again=k in _retry)
                    for k, v in _jobs.items()]
            drops = list(reversed(load_drops()))[:8]
        for d in drops:  # only what the window shows
            d.pop("path", None)
            moments = d.get("moments") or []
            d["made"] = sum(str(m.get("result", "")).lower().endswith(".mp4") for m in moments)
            d["moments"] = len(moments)
        try:
            folder = os.path.join(out_dir, ASIDE)
            aside = [{"name": n, "info": read_txt(os.path.join(folder, os.path.splitext(n)[0] + ".txt"))}
                     for n in sorted(os.listdir(folder)) if n.lower().endswith(".mp4")]
        except OSError:
            aside = []
        for a in aside:
            a["key"] = short_key(a["name"], a["info"])
        # Every short has an ID, set aside or not; the oldest clip gets the lowest number.
        dated = [(i["info"].get("date") or i["made"][:10], i["key"]) for i in items]
        dated += [(a["info"].get("date") or "", a["key"]) for a in aside]
        with _lock:
            ids = shorts.give_ids([k for _, k in sorted(dated)], IDS)
        for i in items + aside:
            i["id"] = ids.get(i["key"], "")
        return {"watcher": task_state(), "every": EVERY_MINUTES, "log": log_tail(), "last": last_check_line(),
                "style": {"revision": mine["revision"], "problem": mine["problem"]},
                "items": items, "categories": CATEGORIES, "jobs": jobs, "folder": out_dir, "drops": drops,
                "stats": stats(scores), "aside": aside, "trial": TRIAL, "update": updates.ready(),
                "installedVersion": self._installed_version,
                "maker": serverlink.summary(link_paths(), TRIAL, self._installed_version),
                "asks": [{"id": k, "text": v["text"], "key": v["key"]} for k, v in _asks.items()]}

    @staticmethod
    def _on_screen(versions, s):
        """Which of a clip's files the window shows: the top version; of an A/B pair the newest A and the newest
        B (a remade A sits beside the first try as "v2 A (2)") unless one was picked; else the newest file.
        versions: (version, label, mtime, name, ...) tuples. Returns (those shown, whether they are a pair)."""
        top = max(v[0] for v in versions)
        current = sorted((v for v in versions if v[0] == top), key=lambda v: (v[1], v[2]))
        picked = ((s.get("ab") or {}).get(str(top)) or {}).get("picked")
        if picked:
            current = [v for v in current if v[1] == picked] or current[-1:]
        newest = {}
        for v in current:
            if v[1] in ("A", "B") and (v[1] not in newest or v[2] > newest[v[1]][2]):
                newest[v[1]] = v
        if not picked and len(newest) == 2:
            return [newest["A"], newest["B"]], True
        return [max(current, key=lambda v: (v[2], v[1]))], False

    @staticmethod
    def _shown(v, judging):
        """One version as the window shows it: its file, picture and length, and its judging."""
        version, label, _, name, path, st, info = v
        thumb, seconds = thumb_for(path, name, st.st_mtime_ns)
        return {"label": label, "name": name, "path": os.path.abspath(path), "info": info,
                "file": f"http://127.0.0.1:{VIDEO_PORT}/" + urllib.parse.quote(name) + f"?v={st.st_mtime_ns}",
                "thumb": thumb, "seconds": seconds, "scores": judging.get("scores", {}), "note": judging.get("note", "")}

    def whats_working(self):
        """The What's working tab: whether the shorts are getting better and what to change next, from the
        judging already kept. Reads only."""
        now = self.state()
        state = Path(SCORES).parent
        ids = {i["key"]: i["id"] for i in now["items"] + now["aside"] if i.get("id")}
        try:
            seen = json.loads((state / "seen.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            seen = {}
        with _lock:
            scores = load_scores()
            try:
                choices = compare.read(state / "cut-choices.json", {})
            except (OSError, ValueError):
                choices = {}
        out = insights.build(scores, now["items"], now["aside"], choices=choices if isinstance(choices, dict) else {},
                             seen=seen if isinstance(seen, dict) else {}, ids=ids,
                             labels_path=state / "note-groups.json")
        mine = style.read(style_path())
        out = insights.with_style(out, mine["values"], mine["problem"])
        return dict(out, styles=list(shorts.STYLES), cutStyles=list(editor.PROFILES), styleProblem=mine["problem"])

    def stream_editing(self, mode=None):
        state = Path(SCORES).parent
        if mode is not None:
            if mode not in compare.MODES:
                return {"ok": False, "error": "Choose a stream mode."}
            with _lock:
                compare.write(state / "stream-editing.json", {"mode": mode})
        return {"ok": True, "mode": compare.mode(state)}

    def cut_preview(self, name, action="open", payload=None):
        """An experiment has its own files and feedback. Only 'use' publishes a new version."""
        try:
            return self._cut_preview(name, action, payload or {})
        except (OSError, ValueError, KeyError, TypeError, StopIteration, IndexError) as exc:
            return {"ok": False, "error": str(exc) or "Reopen the comparison and check the settings."}

    def _cut_preview(self, name, action, payload):
        if not name or name != os.path.basename(name) or ":" in name or name.endswith(".part.mp4"):
            return dict(self.GONE)
        info = self._txt(name)
        key = short_key(name, info)
        path = Path(shorts.OUT_DIR) / name
        directory = compare.folder(path)
        history = Path(SCORES).with_name("cut-choices.json")
        root = f"http://127.0.0.1:{VIDEO_PORT}/cuts/{directory.name}/"
        with _lock:
            data = compare.read(directory / "analysis.json")
            preview = compare.read(directory / "preview.json")
            scores = load_scores()
            entry = scores.get(key, {})
            if (
                shorts.version_of(info) != (1, "")
                or entry.get("sent")
                or entry.get("changes")
                or entry.get("posted")
                or self._gone(key, name, "", entry)
                or any(
                    e.get("key") == key and e.get("status") in ("sent", "working", "waiting")
                    for e in load_reedits()
                )
            ):
                return {"ok": False, "error": "Choose an unposted first cut with no re-edit in progress."}
            if action != "open" and payload.get("id") != directory.name:
                return dict(self.GONE)
            running = next(
                (dict(j, id=i) for i, j in _jobs.items() if j["key"] == key and j["state"] == "running"), None
            )
            if action == "open":
                choices = compare.read(history, {})
                if preview and not compare.media(directory, preview["name"]).is_file():
                    preview = None
                if data and not compare.media(directory, "source.mp4").is_file():
                    data = None
                if preview:
                    preview["file"] = root + preview["name"]
                return dict(
                    ok=True,
                    id=directory.name,
                    data=data,
                    source=root + "source.mp4",
                    preview=preview,
                    vote=choices.get(directory.name),
                    running=running,
                    tips=compare.recommendations(choices, scores),
                    record=compare.results(choices),
                    profiles=editor.PROFILES,
                    fonts=list(shorts.CAPTION_FONTS),
                    looks=list(shorts.TITLE_LOOKS),
                    colours=list(shorts.COLOURWAYS),
                )
            if running:
                return {"ok": False, "error": "Wait for the current edit to finish."}
            if action == "remember":
                compare.remember(Path(SCORES).with_name("caption names.txt"), payload["word"])
                return {"ok": True}
            if action in ("vote", "use"):
                if not preview or preview["name"] != payload.get("preview"):
                    return dict(self.GONE)
                choices = compare.read(history, {})
                if action == "vote":
                    ratings = payload["ratings"]
                    if payload["pick"] not in ("A", "B") or not all(
                        type(ratings[side].get(c)) is int and 1 <= ratings[side][c] <= 10
                        for side in ("A", "B")
                        for c in CATEGORIES
                    ):
                        raise ValueError("Score all six rows for both cuts first.")
                    opts = preview["options"]
                    # The clip, its game and the pace go with each vote, for What's working (votes from
                    # before 2026-12-18 have none of the three).
                    choices[directory.name] = dict(
                        key=key,
                        game=info.get("game", ""),
                        # Chaos ticks "Shorten still stretches" by itself; only a clip with still stretches was shortened.
                        **({"pace": "Shorten still stretches" if opts["tighten"] and (data or {}).get("pauses")
                            else "Normal pace"} if "tighten" in opts else {}),
                        at=dt.datetime.now().isoformat(timespec="seconds"),
                        pick=payload["pick"],
                        ratings=ratings,
                        preview=preview["name"],
                        why=str(payload.get("why", ""))[:400],
                        seconds=preview["seconds"],
                        choices={
                            "Style": opts["profile"],
                            "Opening": opts["opening"],
                            "Font": preview["font"],
                            "Look": preview["look"],
                            "Zooms": opts.get("density"),
                        },
                    )
                    compare.write(history, choices)
                    return {"ok": True}
                vote = choices.get(directory.name, {})
                if vote.get("pick") != "B" or vote.get("preview") != preview["name"]:
                    raise ValueError("Compare both cuts and choose B first.")
                if entry.get("final_scores"):
                    raise ValueError("This cut already has Finished scores. Keep it and the preview separate.")
                source = compare.media(directory, preview["name"])
                other = read_txt(str(source.with_suffix(".txt")))
                if short_key(name, other) != key or shorts.version_of(other) != (2, ""):
                    return dict(self.GONE)
                dest = Path(shorts.unique_path(shorts.OUT_DIR, shorts.base_name(name) + " v2", ".mp4"))
                # The app only sees complete videos. Never replace an existing file.
                side = dest.with_suffix(".txt")
                with side.open("xb") as out:
                    try:
                        out.write(source.with_suffix(".txt").read_bytes())
                    except OSError:
                        out.close()
                        side.unlink(missing_ok=True)
                        raise
                try:
                    os.link(source, dest)
                except OSError:
                    side.unlink(missing_ok=True)
                    raise
                return {"ok": True, "name": dest.name}
        if action not in ("prepare", "render"):
            raise ValueError("Unknown comparison action.")
        args = [*SHORTS, "compare", str(path), directory.name]
        if TRIAL:
            args.append("--trial")
        if action == "render":
            options = payload["options"]
            plan = editor.make_plan(data, options)
            shorts.check_plan(plan, info, 2, "")
            shorts.plan_pieces(plan, data["duration"])
            token = uuid.uuid4().hex
            compare.write(directory / (token + ".json"), options)
            args += ["--request", token]
        label = "Check captions and openings" if action == "prepare" else "Render comparison"
        return {"ok": True, "job": self._job(label, args, key=key, compare=True)}

    def set_watcher(self, on):
        if TRIAL:
            return {"ok": False, "error": "This is a trial run on another folder: the watcher is left as it is."}
        if on:
            if not task_state()["exists"]:
                p = _run(["schtasks", "/create", "/tn", TASK, "/sc", "minute", "/mo", str(EVERY_MINUTES),
                          "/tr", WATCH_CMD, "/f"])
            else:
                p = _run(["schtasks", "/change", "/tn", TASK, "/enable"])
        else:
            p = _run(["schtasks", "/change", "/tn", TASK, "/disable"]) if task_state()["exists"] else None
        if p is not None and p.returncode != 0:
            shorts.log(f"watcher switch failed: {(p.stderr or p.stdout).strip()}")
            return {"ok": False, "error": "Windows wouldn't switch the watcher. Try once more; "
                                          "if it happens again, ask an agent in T3 to look."}
        shorts.log(f"watcher switched {'on' if on else 'off'} in the app")
        return {"ok": True}

    STEPS = (("making one:", 1, "Getting the clip"), ("cam:", 2, "Writing captions"),
             ("captions:", 3, "Making the video"), ("ready:", 4, "Finishing"))

    def _job(self, label, args, after=None, key=None, compare=False, in_turn=True):
        """in_turn: wait for the make before it (each takes about 2 GB). Asking the server doesn't wait: it
        is the watcher's own check, which keeps out of the window's way the same as its scheduled runs,
        including when the server has been away 30 minutes and this PC makes new shorts."""
        job_id = dt.datetime.now().strftime("%H%M%S%f")
        with _lock:
            _jobs[job_id] = {"label": label, "state": "running", "line": "Starting", "key": key, "step": 0,
                             "started": time.time(), "compare": compare}

        def show(**changes):
            with _lock:
                if job_id in _jobs:
                    _jobs[job_id].update(changes)

        def plain(line):
            return re.sub(r"^\d{4}-\d\d-\d\d \S+\s+", "", line).strip()

        def run():
            # The program must print UTF-8, or a file name with an accent comes back garbled.
            env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
            return subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                    encoding="utf-8", errors="replace", creationflags=NO_WINDOW, env=env)

        def work():
            show(line="waiting for its turn")
            with (_one_at_a_time if in_turn else contextlib.nullcontext()):
                show(line="Starting", started=time.time())
                try:
                    p = run()
                except OSError as e:  # the program couldn't even start: a failure he can try again
                    exe = os.path.basename(str(args[0]))
                    code, last, ready = 1, (f"{exe} is not installed" if isinstance(e, FileNotFoundError)
                                            else "failed: Windows wouldn't start the program that makes shorts. Try once more"), None
                else:
                    code, last, ready = follow(p)
            finish(code, last, ready)

        def follow(p):
            last, ready = "", None
            for line in p.stdout:
                line = line.strip()
                m = re.search(r"\sready: (.+\.mp4)$", line)
                if m:
                    ready = m.group(1)
                if line and not re.search(r"\b\w*Warning\b.*:|warnings\.warn\(", line):
                    last = line
                    for mark, step, words in self.STEPS:
                        if plain(line).startswith(mark):
                            show(step=step, line=words)
            return p.wait(), last, ready

        def finish(code, last, ready):
            if code == 3:  # the program skipped it on purpose (Twitch's subtitles): not a failure
                show(state="skipped", line=plain(last))
                return
            ok, note = code == 0, None
            if ok and after:
                try:
                    note = after(ready)
                except Exception as e:
                    ok, last = False, str(e)
            if ok:
                show(state="done", line=note or ("Ready" if key else "Done"), step=4, note=bool(note))
            else:
                show(state="failed", line=f"It didn't work: {why_failed(plain(last))}")

        threading.Thread(target=work, daemon=True).start()
        return job_id

    def _start(self, label, args, after=None, key=None):
        """A job that can be tried again from the window if it fails."""
        job_id = self._job(label, args, after, key)
        with _lock:
            _retry[job_id] = (label, args, after, key)
        return job_id

    def retry_job(self, job_id):
        """Try again: the same make, remake or check as the one that failed."""
        with _lock:  # one look, one taking: two presses can't both start it
            job, again = _jobs.get(job_id), _retry.get(job_id)
            if not job or not again or job.get("state") != "failed":
                return {"ok": False, "error": "That one can't be tried again from here. Start it again above."}
            if again[3] and any(j["state"] == "running" and j["key"] == again[3] for j in _jobs.values()):
                return {"ok": False, "error": "That short is already being made."}
            _jobs.pop(job_id, None)
            _retry.pop(job_id, None)
            # Held as being made until its job is registered, so a second card for the same clip waits.
            _jobs[job_id] = {"label": again[0], "state": "running", "line": "Starting", "key": again[3], "step": 0,
                             "started": time.time()}
        try:
            return {"ok": True, "job": self._start(*again)}
        finally:
            with _lock:
                _jobs.pop(job_id, None)

    def restart_to_update(self):
        with _lock:
            making = any(j["state"] == "running" for j in _jobs.values())
        handed = "busy" if making else updates.apply()
        if handed == "busy":
            return {"ok": False, "error": "A short is being made or Twitch is being checked. Restart once it's done."}
        if handed == "failed":
            return {"ok": False, "error": "The update couldn't start. Close Clips and open it again to put it in."}
        if handed == "handed":
            self._window.destroy()
        return {"ok": True}

    def dismiss_job(self, job_id):
        with _lock:
            if _jobs.get(job_id, {}).get("state") != "running":
                _jobs.pop(job_id, None)
                _retry.pop(job_id, None)

    @staticmethod
    def _busy(key):
        with _lock:
            return any(j["state"] == "running" and j["key"] == key for j in _jobs.values())

    def check_now(self):
        on_server = serverlink.where(link_paths()) == "server"
        if TRIAL and on_server:
            return {"ok": True, "job": self._fetch_here()}
        if TRIAL:  # the watcher writes to the real shorts folder
            return {"ok": False, "error": "This is a trial run on another folder, so it doesn't check Twitch."}
        if on_server:
            return {"ok": True, "job": self._job("Ask your server for new shorts", [*SHORTS, "watch", "--once"], in_turn=False)}
        return self._start("Check Twitch for new clips", [*SHORTS, "watch", "--once"])

    def _fetch_here(self):
        """A trial run has no watcher: Check now fetches from the server in this window, the way the PC's
        watcher does, into the trial folder."""
        job_id = dt.datetime.now().strftime("%H%M%S%f")
        with _lock:
            _jobs[job_id] = {"label": "Ask your server for new shorts", "state": "running", "line": "Asking your server",
                             "key": None, "step": 0, "started": time.time()}

        def say(**changes):
            with _lock:
                _jobs[job_id].update(changes)

        def work():
            said = []
            try:
                kept = serverlink.on_server(paths=link_paths(), line=serverlink.saved_line(True), pc_version=self._installed_version,
                                            log=said.append, last_check=lambda text: said.append(text))
            except Exception as e:
                return say(state="failed", line=f"It didn't work: {e}")
            link = serverlink.summary(link_paths(), True)
            say(state="done" if kept == "server" and link["state"] == "ok" else "failed", step=4,
                line=(said[-1][:1].upper() + said[-1][1:]) if said else link["line"])

        threading.Thread(target=work, daemon=True).start()
        return job_id

    def make_on(self, place):
        """The "Make new shorts on" setting: "pc" or "server"."""
        done = serverlink.choose(link_paths(), place, TRIAL)
        if done["ok"] and place == "server" and not TRIAL and not task_state()["on"]:
            switched = self.set_watcher(True)
            if not switched["ok"]:
                return switched
        if done["ok"]:
            shorts.log(f"new shorts are made on {'your server' if place == 'server' else 'this PC'}")
        return done

    def connect_server(self, text):
        """The paste box: check the line with the server, keep it in Credential Manager, choose the server."""
        done = serverlink.connect(link_paths(), text, TRIAL, self._installed_version)
        if done["ok"]:
            shorts.log("connected to your server: new shorts are made there")
            if not TRIAL and not task_state()["on"]:
                switched = self.set_watcher(True)
                if not switched["ok"]:
                    return switched
        return done

    @staticmethod
    def _keep_only_new(key):
        """After a remake: one short per clip. Remove the clip's older short(s), keep the new one.

        A short that is playing in the window can't be deleted until the player lets go of it, so the
        video is tried again for up to 90 seconds. Its .txt goes only once the video is gone, so a
        short is never left without its clip link."""
        def after(ready):
            if not ready or not os.path.isfile(ready):
                raise RuntimeError("the new short was made, but its file can't be found, so nothing was removed")
            new = os.path.normcase(os.path.abspath(ready))
            stuck = []
            for name in os.listdir(shorts.OUT_DIR):
                path = os.path.join(shorts.OUT_DIR, name)
                if not name.lower().endswith(".mp4") or os.path.normcase(os.path.abspath(path)) == new:
                    continue
                if short_key(name, read_txt(os.path.splitext(path)[0] + ".txt")) != key:
                    continue
                for _ in range(45):
                    try:
                        os.remove(path)
                        break
                    except FileNotFoundError:
                        break
                    except OSError:
                        time.sleep(2)
                if os.path.exists(path):
                    stuck.append(name)
                    continue
                try:
                    os.remove(os.path.splitext(path)[0] + ".txt")
                except OSError:
                    pass
            if stuck:
                return (f"Made. The old version ({', '.join(stuck)}) was still playing and couldn't be "
                        "removed; stop it and remake again, or delete it in the folder.")
            # The new file got " (2)" because the old one was still there; now the plain name is free.
            m = re.match(r"(.*) \(\d+\)$", os.path.splitext(os.path.basename(ready))[0])
            plain = os.path.join(os.path.dirname(ready), m.group(1)) if m else None
            if (plain and not shorts.name_taken(os.path.dirname(plain), os.path.basename(plain) + ".mp4")
                    and not shorts.name_taken(os.path.join(os.path.dirname(plain), ASIDE), os.path.basename(plain) + ".mp4")):
                try:
                    os.replace(ready, plain + ".mp4")
                except OSError:
                    return None
                try:
                    os.replace(os.path.splitext(ready)[0] + ".txt", plain + ".txt")
                except OSError:
                    os.replace(plain + ".mp4", ready)  # keep the pair together
            return None
        return after

    def make(self, link, title, replace=False):
        link = (link or "").strip()
        slug = shorts.clip_slug(link)
        if not slug:
            return {"ok": False, "error": "That isn't a link to one Twitch clip. Copy the clip's own link "
                                          "(clips.twitch.tv/… or twitch.tv/…/clip/…), not the channel or a stream."}
        title = (title or "").strip()
        if len(title) > MAX_TITLE:
            return {"ok": False, "error": f"Keep the big text to {MAX_TITLE} letters or fewer so it reads on a phone."}
        if self._busy(slug):
            return {"ok": False, "error": "That clip is already being made."}
        old = next((i for i in self.state()["items"] if i["key"] == slug), None)
        typed = bool(title)
        if old and not title:
            title = old["info"].get("title", "")  # a remake keeps the title card it had
        if old and not replace:
            return {"ok": False, "key": slug, "confirm": self._replace_words(old, title, typed)}
        args = [*SHORTS, "make", link, "--out", shorts.OUT_DIR]
        if title:
            args += ["--title", title]
        if old and old["info"].get("trimmed", "").startswith("off"):
            args.append("--no-trim")  # he had put the trimmed part back
        args += edit_args(old["info"]) if old else my_style_args()
        named = title or (self._called(old["info"]) if old else "")
        label = f"Short: {named}" if named else f"Short from your clip link ({dt.datetime.now().strftime('%I:%M %p').lstrip('0')})"
        return {"ok": True, "key": slug, "job": self._start(label, args, self._keep_only_new(slug), slug)}

    @staticmethod
    def _called(info, fallback=""):
        """What the window calls a short: its big text, else what is said, else the game."""
        spoken = info.get("said", "")
        name = info.get("title") or (spoken if spoken and not spoken.startswith("(no speech") else "") or info.get("game") or fallback
        return name if len(name) <= 32 else name[:33].rsplit(" ", 1)[0] + "\u2026"

    @staticmethod
    def _replace_words(old, title, typed, what="clip"):
        card = ""
        if title:
            card = f" It {'gets the new' if typed else 'keeps the'} big text \u201c{title}\u201d on the video."
        info = old.get("info") or {}
        spoken = info.get("said", "")
        if info.get("title"):
            name = info["title"]
        elif spoken and not spoken.startswith("(no speech"):
            name = spoken if len(spoken) <= 40 else spoken[:41].rsplit(" ", 1)[0] + "\u2026"
        else:
            name = ", ".join(x for x in (info.get("game"), info.get("date")) if x) or os.path.splitext(old["name"])[0]
        if title and name == title:
            card = " It keeps its big text."
        return f"You already have a short from this {what}: \u201c{name}\u201d.{card} Your scores stay."

    FINAL_FIXED = ("This version was made by T3 from your notes, so its big text and cuts can't be changed here. "
                   "Write what to change in the note and send it for changes.")

    def _remake(self, name, label, title=None, whole=False, opening=None, font=None, restyle=False):
        info = read_txt(os.path.splitext(os.path.join(shorts.OUT_DIR, name))[0] + ".txt")
        if shorts.version_of(info)[0] > 1:
            return {"ok": False, "error": self.FINAL_FIXED}
        key = short_key(name, info)
        if self._busy(key):
            return {"ok": False, "error": "This short is already being remade."}
        if opening is not None:
            info["opening"] = opening
            title = info.get("title")
        if font is not None:
            if font not in shorts.CAPTION_FONTS:
                return {"ok": False, "error": "Choose a caption font from the list."}
            if shorts.caption_font(info) == font:
                return {"ok": False, "error": "This short already uses that font."}
            info["caption_font"] = font
            title = info.get("title")
        if restyle:  # made again as a new short would be: the saved style picks the font and look
            for field in ("my_style", "caption_font", "look"):
                info.pop(field, None)
            title = info.get("title")
        args = remake_args(info, title, whole=whole)
        if not args:
            return {"ok": False, "error": "This short has no Twitch link or source file left to remake it from."}
        if restyle:
            args = args[:args.index("--my-style")] + my_style_args()
        called = self._called(info, name)
        label = label.replace("{short}", called) if "{short}" in label else f"{label}: {called}"
        return {"ok": True, "job": self._start(label, args, self._keep_only_new(key), key)}

    def restyle(self, name):
        """Remake a first cut with the saved style, on purpose. Its big text, trim and teaser choice stay."""
        return self._remake(name, "Remaking with My style", restyle=True)

    # ------------------------------------------------------------ My style
    def style_state(self):
        now = style.read(style_path())
        settings = [{"key": x.key, "group": x.group, "label": x.label, "kind": x.kind, "allowed": x.allowed,
                     "low": x.low, "high": x.high, "step": x.step, "help": x.help, "default": style.DEFAULTS[x.key]}
                    for x in style.SETTINGS]
        history = [{k: h.get(k) for k in ("revision", "at", "by", "changes", "undoes")} for h in now["history"][-12:]][::-1]
        undone = {h.get("undoes") for h in now["history"]}
        can_undo = any("undoes" not in h and h["revision"] not in undone for h in now["history"])
        with _lock:
            preview = dict(_style_preview) if _style_preview else None
        if preview:
            preview["file"] = f"http://127.0.0.1:{VIDEO_PORT}/{urllib.parse.quote(PREVIEW)}/" + urllib.parse.quote(preview["name"])
        return {"values": now["values"], "revision": now["revision"], "problem": now["problem"], "history": history,
                "canUndo": can_undo, "settings": settings, "languages": style.LANGUAGES, "preview": preview,
                "names": self._names_path()}

    def _style_done(self, done):
        return dict(self.style_state(), ok=True, saved=done["history"][-1]["changes"] if done["history"] else [])

    def style_save(self, values, revision):
        """The window's Save: every setting changed in the panel, as one change by "you"."""
        try:
            with _lock:
                done = style.save(style_path(), values or {}, "you", expect=revision)
        except ValueError as e:
            return {"ok": False, "error": str(e)}
        return self._style_done(done)

    def style_set(self, setting, value, by="you"):
        """One setting of My style, for a button such as "Make this my default". by: "you" or "an agent"."""
        with _lock:
            return style.set_value(setting, value, by, path=style_path())

    def style_reset(self, revision):
        try:
            with _lock:
                if int(revision) != style.read(style_path())["revision"]:
                    raise ValueError("Your style was changed meanwhile. Look at it again first.")
                done = style.reset(style_path(), "you")
        except ValueError as e:
            return {"ok": False, "error": str(e)}
        return self._style_done(done)

    def style_undo(self, revision=None):
        try:
            with _lock:
                done = style.undo(style_path(), "you", revision)
        except ValueError as e:
            return {"ok": False, "error": str(e)}
        return self._style_done(done)

    def style_preview(self, name, values):
        """Make one of his shorts again in the style being edited, into the preview folder, to set beside the
        short as it is. Nothing is saved and the short itself is not touched."""
        if not name or name != os.path.basename(name) or ":" in name:
            return dict(self.GONE)
        info = self._txt(name)
        if not os.path.isfile(os.path.join(shorts.OUT_DIR, name)) or not (info.get("url") or info.get("source")):
            return {"ok": False, "error": "Choose a short that still has its Twitch link or video file."}
        try:
            draft = style.merged()
            for key, value in (values or {}).items():
                key, draft[key] = style.check(key, value)
        except ValueError as e:
            return {"ok": False, "error": str(e)}
        with _lock:
            if any(j["state"] == "running" and j["key"] == PREVIEW for j in _jobs.values()):
                return {"ok": False, "error": "A preview is being made. Wait for it to finish."}
        folder = os.path.join(shorts.OUT_DIR, PREVIEW)
        os.makedirs(folder, exist_ok=True)
        for old in os.listdir(folder):
            try:
                os.remove(os.path.join(folder, old))
            except OSError:
                pass
        args = remake_args(dict(info, opening=None), info.get("title") or None)
        if not args:
            return {"ok": False, "error": "Choose a short that still has its Twitch link or video file."}
        args = args[:args.index("--out")] + ["--out", folder] + (["--title", info["title"]] if info.get("title") else [])
        args += (["--no-trim"] if info.get("trimmed", "").startswith("off") else []) + my_style_args(style.snapshot(0, draft))
        if not TRIAL:
            args.append("--offline-only")

        def after(ready):
            if not ready or not os.path.isfile(ready):
                raise RuntimeError("the preview was made, but its file can't be found")
            with _lock:
                _style_preview.clear()
                _style_preview.update(name=os.path.basename(ready), short=name, values=draft)
            return "Preview ready in My style"

        with _lock:
            _style_preview.clear()
        return {"ok": True, "job": self._job(f"My style preview: {self._called(info, name)}", args, after, PREVIEW)}

    def _names_path(self):
        return os.path.join(shorts.OUT_DIR, "caption names.txt") if TRIAL else shorts.CAPTION_NAMES

    def open_names(self):
        """The names list speech-to-text is given as hints, opened to edit. Made with a first line if missing."""
        path = self._names_path()
        if not os.path.exists(path):
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                f.write("# One name or word per line: friends, games, places. Lines starting with # are skipped.\n")
        try:
            os.startfile(path)
        except (AttributeError, OSError):
            return {"ok": False, "error": f"Open it yourself: {path}"}
        return {"ok": True}

    # ------------------------------------------------ Settings, and talking instead of typing
    def settings(self):
        """What the Settings panel shows: the microphones Windows offers now and the one chosen."""
        offered = voice.mics()
        mic = voice.chosen(settings_path())
        found = voice.find(mic, offered)
        return {"ok": True, "mics": offered or [], "mic": found or mic, "missing": bool(mic) and not found,
                "problem": "" if offered is not None else "Clips can't list the microphones on this PC."}

    def set_mic(self, mic_id):
        mic = next((m for m in voice.mics() or [] if m["id"] == mic_id), None)
        if not mic:
            return {"ok": False, "error": "That microphone isn't plugged in any more. Pick another."}
        with _lock:
            voice.choose(settings_path(), mic)
        return self.settings()

    @staticmethod
    def _voice_language():
        language = style.read(style_path())["values"]["language"]
        return None if language == "auto" else language

    @staticmethod
    def _live():
        """Live, or Twitch can't be asked: the game and the stream keep the PC and the internet."""
        if TRIAL:
            return False
        try:
            return shorts.is_live()
        except Exception:
            return True

    def voice_start(self):
        """Starts listening to the chosen microphone. "choose": Settings has to be opened first."""
        mic = voice.chosen(settings_path())
        if not mic:
            return {"ok": False, "choose": True, "error": "Pick the microphone to talk into first."}
        found = voice.find(mic, voice.mics())
        if not found:
            return {"ok": False, "choose": True, "error": f"{mic['name']} isn't plugged in. Pick another microphone."}
        with _lock:
            old, _voice["rec"] = _voice["rec"], None
        if old:
            old.stop()
        try:
            rec = voice.Recording(found)
        except (OSError, RuntimeError):
            return {"ok": False, "error": "Clips can't record on this PC: its FFmpeg is missing."}
        # Asked while the person talks, so nothing waits for Twitch. Until it answers: as if live.
        rec.live = True
        rec.asking = threading.Thread(target=lambda: setattr(rec, "live", self._live()), daemon=True)
        rec.asking.start()
        # The notes' speech model is a 480 MB download: never while live.
        voice.get_ready(voice.model_name(self._voice_language()), shorts.MODELS, lambda: not self._live())
        if not rec.wait_for_sound():
            return {"ok": False, "choose": True, "error": rec.error}
        with _lock:
            _voice["rec"] = rec
        return {"ok": True, "mic": found["name"]}

    def voice_level(self):
        """For the meter while listening: how loud the last tenth of a second was, and for how long."""
        rec = _voice["rec"]
        if not rec:
            return {"on": False, "level": 0, "seconds": 0}
        return {"on": rec.on, "level": round(rec.level, 3), "seconds": int(rec.seconds)}

    def voice_stop(self, keep=True):
        """Stops listening and gives the words that were said. keep=False throws the recording away."""
        with _lock:
            rec, _voice["rec"] = _voice["rec"], None
        if not rec:
            return {"ok": False, "error": "Clips wasn't listening. Press Talk and try again."}
        sound = rec.stop()
        if not keep:
            return {"ok": True, "text": ""}
        if rec.loudest < voice.SILENT:
            return {"ok": False, "choose": True, "error": f"{rec.mic['name']} gave no sound at all. "
                    "Check it is on, or pick another microphone in Settings."}
        language = self._voice_language()
        try:
            with voice.gently(rec.live):
                model = voice.model_for(voice.model_name(language), shorts.MODELS)
                text = voice.words(sound, model, language, shorts.caption_names(self._names_path()))
        except voice.NoModel:
            return {"ok": False, "error": "Talking needs a speech model that isn't on this PC yet (a 480 MB download, "
                    "once). Clips gets it when you are off stream and online. Try again then."}
        except Exception as e:
            shorts.log(f"voice: could not turn speech into text ({e.__class__.__name__}: {e})")
            return {"ok": False, "error": "Clips couldn't turn that into text. Try again."}
        if not text:
            return {"ok": False, "error": "Clips heard no words. Talk a little closer or louder and try again. "
                    "In Settings, Try it shows whether this microphone hears you."}
        return {"ok": True, "text": text}

    def set_caption_font(self, name, font):
        return self._remake(name, "Changing caption font", font=font or "")

    def teaser(self, name, position=None):
        """A first cut is a teaser followed by the source from the trimmed start."""
        if position is None:
            return self._remake(name, "Removing teaser", opening="off")
        info = self._txt(name)
        if info.get("timeline"):
            try:
                start, intro = map(float, info["timeline"].split())
            except ValueError:
                return {"ok": False, "error": "The timing for this short is unreadable. Remake it first."}
        else:  # older shorts had no teaser
            cut = re.match(r"([\d.]+) s off the start", info.get("trimmed", ""))
            start, intro = float(cut[1]) if cut else 0.0, 0.0
        if not 0.5 <= position - intro <= shorts.MAX_CLIP_SECONDS:
            return {"ok": False, "error": "Move past the opening to the moment you want to show first."}
        at = start + position - intro
        for cut in (info.get("cuts") or "").split(","):  # shortened pauses: the source runs on past each one
            a, _, b = cut.strip().partition("-")
            try:
                a, b = float(a), float(b)
            except ValueError:
                continue
            if at >= a:
                at += b - a
        return self._remake(name, "Changing teaser", opening=f"{at:.3f}")

    def retitle(self, name, title):
        title = (title or "").strip()
        if not title:
            return {"ok": False, "error": "Type the words first."}
        if len(title) > MAX_TITLE:
            return {"ok": False, "error": f"Keep the big text to {MAX_TITLE} letters or fewer so it reads on a phone."}
        if title == read_txt(os.path.splitext(os.path.join(shorts.OUT_DIR, name))[0] + ".txt").get("title", ""):
            return {"ok": False, "error": "Those words are already on it."}
        words = title.replace("{", "(").replace("}", ")")
        return self._remake(name, f"New big text \u201c{words}\u201d on {{short}}", title)

    def untitle(self, name):
        return self._remake(name, "Removing big text")

    def retrim(self, name):
        """Cut the dull start again: remake from the clip with trimming on, same big text."""
        info = read_txt(os.path.splitext(os.path.join(shorts.OUT_DIR, name))[0] + ".txt")
        if shorts.version_of(info)[0] > 1:
            return {"ok": False, "error": self.FINAL_FIXED}
        info.pop("trimmed", None)
        key = short_key(name, info)
        if self._busy(key):
            return {"ok": False, "error": "This short is already being remade."}
        args = remake_args(info, info.get("title") or None)
        if not args:
            return {"ok": False, "error": "This short has no Twitch link or source file left to remake it from."}
        return {"ok": True, "job": self._start(f"Trimming: {self._called(info, name)}", args, self._keep_only_new(key), key)}

    def untrim(self, name):
        """Put back what the trim cut: remake the short from the whole clip, same title."""
        info = read_txt(os.path.splitext(os.path.join(shorts.OUT_DIR, name))[0] + ".txt")
        return self._remake(name, "Putting the trim back", info.get("title") or None, whole=True)

    # ------------------------------------------------------------ the drop area
    def add_files(self, paths, title=""):
        """Dropped or chosen videos. Up to 3 minutes: made into a short now. Longer: handed to a T3
        thread that picks the moments (it runs the program for each). A video that already has a short
        is asked about first. What can't be added stays listed with the jobs until dismissed."""
        out = []
        title = (title or "").strip()[:MAX_TITLE]
        for p in paths or []:
            name = os.path.basename(p or "") or "That"
            if not p or not os.path.isfile(p) or not p.lower().endswith(VIDEO_EXT):
                out.append(self._refused(name, "not a video file"))
                continue
            try:
                seconds = shorts.probe(p)[2]
            except Exception as e:
                shorts.log(f"can't read {name}: {e}")
                out.append(self._refused(name, "can't read it; it may be damaged or still being written"))
                continue
            if seconds <= shorts.MAX_CLIP_SECONDS:
                key = short_key(name, {"source": p})
                if self._busy(key):
                    out.append(self._refused(name, "it is already being made"))
                    continue
                old = next((i for i in self.state()["items"] if i["key"] == key), None)
                if old:
                    card = title or old["info"].get("title", "")
                    for old_ask in [k for k, v in _asks.items() if v["key"] == key]:
                        del _asks[old_ask]
                    _asks[uuid.uuid4().hex[:8]] = {
                        "edits": edit_args(old["info"]),
                        "path": p, "title": card, "key": key, "called": self._called(old["info"]), "whole": old["info"].get("trimmed", "").startswith("off"),
                        "text": self._replace_words(old, card, bool(title), "video")}
                    out.append(f"{name}: you already have a short from it")
                    continue
                self._make_file(p, title)
                out.append(f"{name}: making a short")
            else:
                drop = {"id": uuid.uuid4().hex[:12], "path": p, "name": name, "seconds": round(seconds),
                        "added": dt.datetime.now().isoformat(timespec="seconds"), "status": "queued"}
                with _lock:
                    drops = load_drops()
                    drops.append(drop)
                    save_drops(drops)
                said = self._send_drop(drop["id"])
                if said.startswith("not sent"):
                    self._refused(name, said, f"The long video wasn't sent: {said.split(': ', 1)[-1]}.")
                out.append(f"{name}: {said}")
        return out

    @staticmethod
    def _refused(name, why, line=None):
        with _lock:
            _jobs["r" + uuid.uuid4().hex[:8]] = {"label": name, "state": "failed", "line": line or f"Not added: {why}.",
                                                 "key": None, "step": 0, "started": time.time()}
        return f"{name}: {why}"

    def _make_file(self, path, title="", whole=False, called="", edits=None):
        name = os.path.basename(path)
        key = short_key(name, {"source": path})
        args = [*SHORTS, "make", path, "--out", shorts.OUT_DIR]
        if title:
            args += ["--title", title]
        if whole:
            args.append("--no-trim")
        self._start(f"Short: {title or called or name}", args + (edits or my_style_args()), self._keep_only_new(key), key)

    def answer_ask(self, ask_id, yes):
        ask = _asks.pop(ask_id, None)
        if not ask or not yes:
            return {"ok": True}
        if not os.path.isfile(ask["path"]):
            return {"ok": False, "error": "That video isn't there any more."}
        if self._busy(ask["key"]):
            return {"ok": False, "error": "That short is already being made."}
        self._make_file(ask["path"], ask["title"], ask["whole"], ask.get("called", ""), ask.get("edits"))
        return {"ok": True}

    def choose_files(self, title=""):
        import webview
        paths = self._window.create_file_dialog(
            webview.FileDialog.OPEN, allow_multiple=True,
            file_types=("Videos (*.mp4;*.mkv;*.mov;*.webm;*.flv;*.m4v;*.avi;*.ts)", "All files (*.*)"))
        return self.add_files(list(paths or []), title)

    def forget_drop(self, drop_id, undo=False):
        """Stop showing a long video as not sent (or undo that). The record stays."""
        with _lock:
            drops = load_drops()
            for d in drops:
                if d["id"] == drop_id:
                    if undo:
                        if d["status"] == "not sending":  # not if he has sent it since
                            d["status"] = d.pop("was", d["status"])
                    else:
                        d["was"], d["status"] = d["status"], "not sending"
            save_drops(drops)
        return {"ok": True}

    @staticmethod
    def _wake(service, body, what):
        """Wake a T3 task by its link (kept in Windows Credential Manager, never in a file). Only an id
        is sent. Returns None when it went, else the status to record ("not sent: ...")."""
        try:
            import keyring
            url = keyring.get_password(service, "webhook")
        except Exception:
            url = None
        if TRIAL:
            return "not sent: trial run"
        if not url:
            return "not sent: T3 link missing"
        try:
            # Cloudflare in front of the relay refuses Python's default client name (error 1010).
            req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                         headers={"Content-Type": "application/json",
                                                  "User-Agent": "stream-clips/1.0"})
            with urllib.request.urlopen(req, timeout=20) as r:
                r.read()
            return None
        except Exception as e:
            shorts.log(f"sending {what} to T3 failed: {e}")
            return "not sent: couldn't reach T3"

    def _send_drop(self, drop_id):
        """Wake the T3 task for long videos. Only the drop's id is sent; the path stays on this PC."""
        status = self._wake(WEBHOOK_SERVICE, {"drop": drop_id}, "a long video") or "sent"
        msg = {"sent": "sent to T3; a thread there picks the moments",
               "not sent: trial run": "not sent: this is a trial run",
               "not sent: T3 link missing": "not sent: the link to T3 is missing",
               }.get(status, "not sent: couldn't reach T3. Use Send again under Activity")
        with _lock:
            drops = load_drops()
            for d in drops:
                if d["id"] == drop_id:
                    d["status"] = status
                    d["sent_at"] = dt.datetime.now().isoformat(timespec="seconds")
            save_drops(drops)
        return msg

    def resend_drop(self, drop_id):
        return self._send_drop(drop_id)

    # ------------------------------------------------------------ judging rounds
    # He scores a short and writes what to change, then sends it for changes: a T3 thread makes two
    # versions in two editing styles (A and B), which come back to To judge. He scores both, picks the
    # better one, and goes again, until he presses Finished and scores the finished short once more.
    # (decisions/2026-11-29-judging-rounds-ab-versions-and-finished). Sending waits a minute, so Undo
    # still stops it. "Work on it in T3" opens a thread to change the clip together with an agent.
    ACTIVE = ("waiting", "sent", "working")

    def _txt(self, name):
        return read_txt(os.path.splitext(os.path.join(shorts.OUT_DIR, os.path.basename(name)))[0] + ".txt")

    def _judging(self, entry, name, which):
        """Where the scores and note for `which` live: "" the short on screen, "A"/"B" one of a pair,
        "final" the Finished scores."""
        if which in ("A", "B"):
            version = shorts.version_of(self._txt(name))[0]
            pair = entry.setdefault("ab", {}).setdefault(str(version), {})
            side = pair.setdefault(which, {})
            side.update(file=os.path.basename(name), style=self._txt(name).get("style", ""))
            return side
        if which == "final":
            return {"scores": entry.setdefault("final_scores", {})}
        return entry

    def _roll(self, entry, name):
        """Judging a version newer than the one the scores and note were for: those go into the rounds
        (as history) and this version starts blank."""
        version = shorts.version_of(self._txt(name))[0]
        if entry.get("version", 1) == version:
            return
        if entry.get("scores") or (entry.get("note") or "").strip():
            entry.setdefault("rounds", []).append({
                "at": dt.datetime.now().isoformat(timespec="seconds"), "file": entry.get("file", ""),
                "version": entry.get("version", 1), "scores": entry.pop("scores", {}), "note": entry.pop("note", ""),
                "not_sent": True})
        entry.pop("scores", None)
        entry.pop("note", None)
        entry["version"] = version

    GONE = {"ok": False, "gone": True, "error": "That version isn't the one on screen any more, so this wasn't saved."}

    def _gone(self, key, name, which, entry):
        """A judging write for a file the window doesn't show for this clip any more (picked away, set aside, a
        newer version or a newer render of it, the other side of the pair), or one that would take the judging
        back to an older version. Refused, so it can never land on another version's judging. Called under
        _lock with the clip's scores entry, by the same rule state() uses to choose what to show."""
        name = os.path.basename(name)
        versions = []
        for other in os.listdir(shorts.OUT_DIR):
            if other.lower().endswith(".mp4") and not other.endswith(".part.mp4"):
                info = self._txt(other)
                if short_key(other, info) == key:
                    try:
                        mtime = os.stat(os.path.join(shorts.OUT_DIR, other)).st_mtime_ns
                    except OSError:
                        continue
                    version, label = shorts.version_of(info)
                    versions.append((version, label, mtime, other))
        if not versions:
            return True
        current, paired = self._on_screen(versions, entry)
        mine = next((v for v in current if v[3] == name), None)
        if not mine or paired != (which in ("A", "B")) or (paired and mine[1] != which):
            return True
        return which in ("", "final") and mine[0] < entry.get("version", 1)

    def score(self, key, name, category, value, which=""):
        with _lock:
            data = load_scores()
            entry = data.setdefault(key, {})
            if self._gone(key, name, which, entry):
                return dict(self.GONE)
            if which == "":
                self._roll(entry, name)
            info = self._txt(name)
            entry.update({"file": os.path.basename(name), "info": info, "v": 3,
                          "updated": dt.datetime.now().isoformat(timespec="seconds")})
            judging = self._judging(entry, name, which)
            judging.setdefault("scores", {})
            if value is None:
                judging["scores"].pop(category, None)
            else:
                judging["scores"][category] = int(value)
            save_scores(data)
        return {"ok": True}

    def note(self, key, name, text, which=""):
        with _lock:
            data = load_scores()
            entry = data.setdefault(key, {})
            if self._gone(key, name, which, entry):
                return dict(self.GONE)
            if which in ("", "final"):
                self._roll(entry, name)
            entry.update({"file": os.path.basename(name), "updated": dt.datetime.now().isoformat(timespec="seconds")})
            self._judging(entry, name, which if which != "final" else "")["note"] = text
            save_scores(data)
        return {"ok": True}

    def send_changes(self, key, name):
        """His scores and note go to T3, which makes two new versions (A and B) from them. A minute
        later, so Undo can still stop it."""
        name = os.path.basename(name)
        now = dt.datetime.now().isoformat(timespec="seconds")
        with _lock:
            data = load_scores()
            entry = data.get(key, {})
            if entry.get("version", 1) != shorts.version_of(self._txt(name))[0]:
                entry = {}  # scores and note of an older version don't count for this one
            missing = [c for c in CATEGORIES if not entry.get("scores", {}).get(c)]
            if missing:
                return {"ok": False, "error": "Score " + ", ".join(missing) + " first."}
            if not (entry.get("note") or "").strip():
                return {"ok": False, "error": "Write in the note what you want changed: the re-edit works from it."}
            edits = load_reedits()
            if any(e["key"] == key and e.get("kind") != "talk" and e["status"] in self.ACTIVE for e in edits):
                return {"ok": False, "error": "This short is already being re-edited."}
            version = shorts.version_of(self._txt(name))[0]
            entry.setdefault("rounds", []).append({"at": now, "file": name, "version": version,
                                                   "scores": entry.pop("scores"), "note": entry.pop("note")})
            entry.update({"file": name, "changes": now, "v": 3})
            data[key] = entry
            save_scores(data)
            due = (dt.datetime.now() + dt.timedelta(seconds=REEDIT_WAIT)).isoformat(timespec="seconds")
            edits.append({"id": uuid.uuid4().hex[:12], "kind": "changes", "key": key, "name": name,
                          "version": version + 1, "added": now, "due": due, "status": "waiting"})
            save_reedits(edits)
        return {"ok": True}

    def take_back(self, key):
        """Back to judging after Send for changes: Undo while it waits its minute, or later when the
        re-edit ended without A and B (skipped, failed, not sent, stuck). Not while T3 is on it."""
        with _lock:
            edits = load_reedits()
            mine = [e for e in edits if e["key"] == key and e.get("kind") != "talk"]
            if any(e["status"] in ("sent", "working") and not stuck(e) for e in mine):
                return {"ok": False, "error": "T3 is working on it now. Wait for A and B, or for it to stop."}
            data = load_scores()
            entry = data.get(key, {})
            if not entry.get("changes"):
                return {"ok": False, "error": "It isn't waiting for changes."}
            for e in mine:
                if e["status"] in ("waiting", "sent", "working"):
                    e["status"] = "taken back"
            save_reedits(edits)
            back_to = (entry.get("rounds") or [{}])[-1].get("version", entry.get("version", 1))
            # A lone A or B from a re-edit that stopped halfway moves aside, so the version his scores
            # and note were for is the one on screen again (nothing is deleted).
            for name in os.listdir(shorts.OUT_DIR):
                if not name.lower().endswith(".mp4") or name.endswith(".part.mp4"):
                    continue
                info = self._txt(name)
                version, label = shorts.version_of(info)
                if label and version > back_to and short_key(name, info) == key:
                    self._move_pair(name, shorts.OUT_DIR, os.path.join(shorts.OUT_DIR, OTHER))
            if entry.get("rounds"):
                last = entry["rounds"].pop()
                entry.update(scores=last.get("scores", {}), note=last.get("note", ""))
            entry.pop("changes", None)
            save_scores(data)
        return {"ok": True}

    def pick(self, key, label, why=""):
        """The better of an A/B pair. Its judging becomes the short's; the other version, and any older
        one still in the folder, move to "other versions" (nothing is deleted)."""
        item = next((i for i in self.state()["items"] if i["key"] == key), None)
        if not item or not item.get("pair") or label not in ("A", "B"):
            return {"ok": False, "error": "There is no A and B to pick from here any more."}
        for side in item["pair"]:
            missing = [c for c in CATEGORIES if not side["scores"].get(c)]
            if missing:
                return {"ok": False, "error": f"Score {side['label']} first: " + ", ".join(missing) + "."}
        winner = next(p for p in item["pair"] if p["label"] == label)
        with _lock:
            data = load_scores()
            entry = data.setdefault(key, {})
            pair = entry.setdefault("ab", {}).setdefault(str(item["version"]), {})
            pair.update(picked=label, why=(why or "").strip(), at=dt.datetime.now().isoformat(timespec="seconds"))
            for p in item["pair"]:  # which style each one was, for the A/B wins, whatever was scored where
                pair.setdefault(p["label"], {}).update(file=p["name"], style=p["info"].get("style", ""))
            mine = pair.get(label, {})
            entry.update(scores=dict(mine.get("scores", {})), note=mine.get("note", ""), file=winner["name"], v=3,
                         version=item["version"])
            entry.pop("changes", None)
            save_scores(data)
        moved = []
        for name in os.listdir(shorts.OUT_DIR):
            if not name.lower().endswith(".mp4") or name == winner["name"] or name.endswith(".part.mp4"):
                continue
            if short_key(name, self._txt(name)) == key:
                r = self._move_pair(name, shorts.OUT_DIR, os.path.join(shorts.OUT_DIR, OTHER))
                moved.append(name) if r.get("ok") else None
        return {"ok": True, "name": winner["name"], "moved": moved}

    def finish(self, key, name):
        """He is happy with it: with all six Finished scores it moves to step 2, ready to post."""
        with _lock:
            data = load_scores()
            entry = data.get(key, {})
            missing = [c for c in CATEGORIES if not (entry.get("final_scores") or {}).get(c)]
            if missing:
                return {"ok": False, "error": "Give it its finished scores first: " + ", ".join(missing) + "."}
            entry.update({"file": os.path.basename(name), "sent": dt.datetime.now().isoformat(timespec="seconds"), "v": 3})
            entry.pop("unsent", None)
            data[key] = entry
            save_scores(data)
        return {"ok": True}

    def unfinish(self, key):
        """Back to To judge. Its Finished scores stay, for if he finishes it again."""
        with _lock:
            data = load_scores()
            if key in data:
                data[key].pop("sent", None)
                data[key]["unsent"] = data[key]["updated"] = dt.datetime.now().isoformat(timespec="seconds")
                data[key]["v"] = 3
                save_scores(data)
        return {"ok": True}

    def talk(self, key, name):
        """Open a T3 thread to work on this clip with an agent, there and then."""
        name = os.path.basename(name)
        if not os.path.isfile(os.path.join(shorts.OUT_DIR, name)):
            return {"ok": False, "error": "That file isn't in the folder any more."}
        now = dt.datetime.now().isoformat(timespec="seconds")
        edit = {"id": uuid.uuid4().hex[:12], "kind": "talk", "key": key, "name": name,
                "version": shorts.version_of(self._txt(name))[0] + 1, "added": now, "due": now, "status": "waiting"}
        with _lock:
            edits = load_reedits()
            edits.append(edit)
            save_reedits(edits)
        return self._send_reedit(edit["id"])

    def _send_reedit(self, edit_id, expect=None):
        """Wake T3 for one entry. `expect` is the (status, sent_at) the sender left it in; if the entry has
        moved on since (a T3 run already took it), nothing is sent and nothing is written."""
        before = next(((e.get("kind"), e["status"], e.get("sent_at")) for e in load_reedits() if e["id"] == edit_id),
                      ("changes", None, None))
        if expect is not None and before[1:] != tuple(expect):
            return {"ok": True}
        kind = before[0]
        service, what = (TALK_SERVICE, "a clip to work on") if kind == "talk" else (REEDIT_SERVICE, "a short to re-edit")
        status = self._wake(service, {"talk" if kind == "talk" else "reedit": edit_id}, what) or "sent"
        with _lock:
            edits = load_reedits()
            mine = next((e for e in edits if e["id"] == edit_id), None)
            # Only if nothing moved it on meanwhile: a T3 run already at work may have taken it ("working").
            # Then the file isn't written at all, so nothing T3 wrote can be put back.
            if mine and (mine["status"], mine.get("sent_at")) == before[1:]:
                mine["status"] = status
                mine["sent_at"] = dt.datetime.now().isoformat(timespec="seconds")
                save_reedits(edits)
        if status == "sent":
            return {"ok": True}
        return {"ok": False, "error": {"not sent: trial run": "This is a trial run: nothing goes to T3.",
                                       "not sent: T3 link missing": "The link to T3 is missing on this PC. Ask an agent in T3 to put it back, then press Send again.",
                                       }.get(status, "Couldn't reach T3. Try Send again in a moment.")}

    def resend_reedit(self, edit_id):
        """Send again: one that never got through, failed, or has been with T3 three hours or more."""
        with _lock:
            edits = load_reedits()
            e = next((e for e in edits if e["id"] == edit_id), None)
            if not e:
                return {"ok": False, "error": "That re-edit isn't listed any more."}
            if e["status"] in ("sent", "working") and not stuck(e):
                return {"ok": False, "error": "It is with T3 now. Give it a few minutes."}
            if e["status"] in ("done", "taken back"):
                return {"ok": False, "error": "That one is over."}
        return self._send_reedit(edit_id)

    _sending = threading.Lock()

    def _send_due(self, all_waiting=False):
        """Send what has waited its minute, if it wasn't taken back. Runs beside the window's regular
        refresh, so a slow T3 never holds the window up. `all_waiting`: the window is closing, so Undo
        can't come any more: send every one still waiting."""
        if not self._sending.acquire(blocking=all_waiting):
            return
        try:
            now = "9999" if all_waiting else dt.datetime.now().isoformat(timespec="seconds")
            due = []
            with _lock:
                scores = load_scores()  # read under the lock, so an Undo can't land between this and the claim
                edits, changed = load_reedits(), False
                for e in edits:
                    if e["status"] == "waiting" and e["due"] <= now:
                        if e.get("kind") == "talk" or scores.get(e["key"], {}).get("changes"):
                            # Claimed for T3 before it is woken: from here Undo is refused, never "taken
                            # back" while it still goes. A failed wake sets the "not sent" status after.
                            e["status"], e["sent_at"], changed = "sent", dt.datetime.now().isoformat(timespec="seconds"), True
                            due.append((e["id"], (e["status"], e["sent_at"])))
                        else:
                            e["status"], changed = "taken back", True
                if changed:
                    save_reedits(edits)
            for edit_id, claimed in due:
                self._send_reedit(edit_id, expect=claimed)
        finally:
            self._sending.release()

    def _keep(self, key, name, change):
        with _lock:
            data = load_scores()
            entry = data.setdefault(key, {})
            info = read_txt(os.path.splitext(os.path.join(shorts.OUT_DIR, name))[0] + ".txt")
            entry.update({"file": name, "updated": dt.datetime.now().isoformat(timespec="seconds"), "v": 2})
            if info:
                entry["info"] = info
            change(entry)
            save_scores(data)
        return {"ok": True}

    def set_posted(self, key, name, platform, on, date=None):
        """Kyle's own tick that he posted it by hand. Nothing is uploaded from here."""
        if platform not in PLATFORMS:
            return {"ok": False, "error": "Unknown place."}

        def change(entry):
            posted = entry.setdefault("posted", {})
            if on:
                posted[platform] = date or dt.date.today().isoformat()  # an undone untick keeps its day
            else:
                posted.pop(platform, None)
        return self._keep(key, name, change)

    def copy(self, text):
        try:
            set_clipboard(str(text))
        except OSError as e:
            shorts.log(f"copy failed: {e}")
            return {"ok": False, "error": "Couldn't copy: another program is holding the clipboard. Press the copy button again."}
        return {"ok": True}

    def set_post_title(self, key, name, text):
        return self._keep(key, name, lambda entry: entry.update(post_title=text))

    def set_caption(self, key, name, text):
        return self._keep(key, name, lambda entry: entry.update(caption=text))

    def reveal(self, name):
        path = os.path.join(shorts.OUT_DIR, os.path.basename(name))
        if not os.path.isfile(path):
            return {"ok": False, "error": "That file isn't in the folder any more."}
        subprocess.Popen(f'explorer /select,"{os.path.abspath(path)}"')
        return {"ok": True}

    @staticmethod
    def _move_pair(name, src, dst):
        """Move a short and its .txt together, never onto anything: if the name is in use where it goes
        (a video, a text, or one still being made), it gets a number. The player may hold the video for
        a moment."""
        stem, ext = os.path.splitext(name)
        if os.path.basename(name) != name or not os.path.isfile(os.path.join(src, name)):
            return {"ok": False, "error": "That file isn't in the folder any more."}
        os.makedirs(dst, exist_ok=True)
        free, n = stem, 2
        while shorts.name_taken(dst, free + ext):
            free, n = f"{stem} ({n})", n + 1
        for attempt in range(10):
            try:
                os.rename(os.path.join(src, name), os.path.join(dst, free + ext))  # fails rather than overwrites
                break
            except OSError:
                if attempt == 9:
                    return {"ok": False, "error": "The video is still in use. Stop it and try again."}
                time.sleep(0.3)
        txt = os.path.join(src, stem + ".txt")
        if os.path.isfile(txt):
            try:
                os.rename(txt, os.path.join(dst, free + ".txt"))
            except OSError:
                os.rename(os.path.join(dst, free + ext), os.path.join(src, name))  # keep the pair together
                return {"ok": False, "error": "Its text file is in use. Close it and try again."}
        return {"ok": True, "name": free + ext}

    def set_aside(self, name):
        info = read_txt(os.path.splitext(os.path.join(shorts.OUT_DIR, name))[0] + ".txt")
        if self._busy(short_key(name, info)):
            return {"ok": False, "error": "Wait for the remake to finish first."}
        return self._move_pair(name, shorts.OUT_DIR, os.path.join(shorts.OUT_DIR, ASIDE))

    def restore(self, name):
        folder = os.path.join(shorts.OUT_DIR, ASIDE)
        key = short_key(name, read_txt(os.path.join(folder, os.path.splitext(name)[0] + ".txt")))
        if self._busy(key):
            return {"ok": False, "error": "That clip is being made right now. Bring it back when it has finished."}
        mine = os.path.join(folder, os.path.basename(name))
        if os.path.isfile(mine):
            made = os.path.getmtime(mine)
            if any(i["key"] == key and os.path.getmtime(i["path"]) >= made for i in self.state()["items"]):
                return {"ok": False, "error": "There is already a newer short from that clip. Set that one aside first."}
        return self._move_pair(name, folder, shorts.OUT_DIR)

    def open_folder(self):
        os.makedirs(shorts.OUT_DIR, exist_ok=True)
        os.startfile(shorts.OUT_DIR)


def migrate_scores():
    """Judging from before the rounds (2026-11-29): a sent short counts as finished, its scores as its
    Finished scores. Shorts judged before the Send button existed (all six scored) count as sent."""
    with _lock:
        data = load_scores()
        changed = False
        for entry in data.values():
            if "v" not in entry and all(entry.get("scores", {}).get(c) for c in CATEGORIES):
                entry.setdefault("sent", entry.get("updated") or dt.datetime.now().isoformat(timespec="seconds"))
                entry["v"] = 2
                changed = True
            if entry.get("v") == 2:
                if entry.get("sent") and not entry.get("final_scores"):
                    entry["final_scores"] = dict(entry.get("scores") or {})
                entry["v"] = 3
                changed = True
        if changed:
            save_scores(data)


def bind_drop(window, api):
    """Files dropped anywhere on the window go to the drop area. The window's own page can't see a
    dropped file's full path; pywebview hands it to Python here."""
    from webview.dom import DOMEventHandler

    def on_drop(e):
        files = (e.get("dataTransfer") or {}).get("files") or []
        paths = [f.get("pywebviewFullPath") for f in files if f.get("pywebviewFullPath")]
        title = window.evaluate_js("document.getElementById('mkTitle').value") or ""
        result = api.add_files(paths, title) if paths else []
        window.evaluate_js(f"window.dropped && window.dropped({json.dumps(result)})")

    doc = window.dom.document
    doc.events.dragover += DOMEventHandler(lambda e: None, True, True)
    doc.events.drop += DOMEventHandler(on_drop, True, True)


def use_folder(out_dir):
    """Run against another shorts folder (for trying the app out): its scores live beside the shorts,
    so the real scores.json is never touched."""
    global SCORES, OLD_SCORES, DROPS, REEDITS, IDS, TRIAL, STYLE, SETTINGS
    TRIAL = True
    SETTINGS = os.path.join(os.path.abspath(out_dir), "settings.json")
    STYLE = os.path.join(os.path.abspath(out_dir), "style.json")
    IDS = os.path.join(os.path.abspath(out_dir), "ids.json")
    DROPS = os.path.join(os.path.abspath(out_dir), "drops.json")
    REEDITS = os.path.join(os.path.abspath(out_dir), "reedits.json")
    shorts.OUT_DIR = os.path.abspath(out_dir)
    SCORES = OLD_SCORES = os.path.join(shorts.OUT_DIR, "scores.json")  # never the real ones


def fresh_page_cache(storage):
    """After a release the window's built-in browser kept showing the old page from its cache
    (found 2026-11-29: new program, old screens). When the window's files have changed since the last
    start, its page cache is cleared once; what the page remembers (Local Storage) stays."""
    ui = os.path.join(HERE, "ui")
    stamp = hashlib.sha1(b"".join(open(os.path.join(ui, n), "rb").read() for n in sorted(os.listdir(ui)))).hexdigest()
    mark = os.path.join(storage, "ui.stamp")
    try:
        with open(mark, encoding="utf-8") as f:
            if f.read().strip() == stamp:
                return False
    except OSError:
        pass
    for folder in ("Cache", "Code Cache"):
        shutil.rmtree(os.path.join(storage, "EBWebView", "Default", folder), ignore_errors=True)
    os.makedirs(storage, exist_ok=True)
    with open(mark, "w", encoding="utf-8") as f:
        f.write(stamp)
    return True


def free_port():
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def main(title="Clips", window_size=(1380, 900), private=False, after_start=None, out=None):
    import webview
    if out:
        use_folder(out)
    migrate_scores()
    if shorts.INSTALLED and not TRIAL:
        tasks_run_this_copy()
        updates.start()
    start_video_server()
    api = Api()
    window = webview.create_window(title, os.path.join(HERE, "ui", "index.html"), js_api=api,
                                   width=window_size[0], height=window_size[1], min_size=(900, 600),
                                   background_color="#111214")
    api._window = window

    def closing():
        api.voice_stop(keep=False)  # a recording under way ends with the window
        # A short sent less than a minute ago would otherwise wait until Clips is opened again. Sent
        # from its own thread, which Python waits for after the window has gone, so a T3 that doesn't
        # answer never holds the window open.
        if not TRIAL:
            threading.Thread(target=api._send_due, kwargs={"all_waiting": True}, daemon=False).start()

    window.events.closing += closing

    def started(w):
        bind_drop(w, api)
        if after_start:
            after_start(w, api)

    # pywebview serves the page on one fixed port; a trial run takes its own, so it never shows the
    # page of a Clips window that is already open.
    fresh_page_cache(os.path.join(shorts.STATE, "webview"))
    webview.start(started, window, private_mode=private, http_port=free_port() if out else None,
                  storage_path=os.path.join(shorts.STATE, "webview"))


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", help="a shorts folder other than the usual one, for trying the app out")
    main(out=ap.parse_args().out)
