"""The Clips server: a Linux server makes first cuts from new Twitch clips, and the window on the PC
fetches them. Why it is built this way: decisions/2026-12-18-clips-server.md.

    shorts.py server serve       the service the PC talks to, on 127.0.0.1 only
    shorts.py server update      put in the newest release, never during a make
    shorts.py server selftest    prove the pieces without making anything
    shorts.py server line        print the line to paste into the window
"""
import datetime as dt
import hashlib
import hmac
import http.server
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

import shorts
import style

API = 1
PORT = int(os.environ.get("CLIPS_SERVER_PORT") or 8742)
HOME = os.environ.get("CLIPS_SERVER_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share", "clips-server")
CONFIG = os.environ.get("CLIPS_SERVER_CONFIG") or os.path.join(
    os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config"), "clips-server")
REPO = "not-compromised/clips"
LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"
MEMORY_NEEDED = 5 * 1024**3
MAX_BODY = 1 << 20
MAX_NAMES = 64 << 10
MAX_HAVE = 5000
KEEP_DAYS = 7
UNCONFIRMED_DAYS = 30
SHOWN_FAILURES = 10
KEY = re.compile(r"[A-Za-z0-9_-]{1,100}")
SHA = re.compile(r"[0-9a-f]{64}")
VERSION = re.compile(r"v?(\d+)\.(\d+)\.(\d+)")
TIMEOUT = 30


class Place:
    """The server's folders, fixed when the service starts: its state and its shorts."""

    def __init__(self, state=None, out=None):
        self.state = state or shorts.STATE
        self.out = out or shorts.OUT_DIR

    def file(self, name):
        return os.path.join(self.state, name)


def read_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return default
    return data if isinstance(data, type(default)) else default


def write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.{os.getpid()}.{threading.get_ident()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1, ensure_ascii=False)
    os.replace(tmp, path)


def now():
    return dt.datetime.now().isoformat(timespec="seconds")


def version():
    """The release this server runs, as the install wrote it: "v1.0.9", or "checkout 1a2b3c4" when it
    was installed from a checkout that is not a release."""
    try:
        with open(os.path.join(os.path.dirname(shorts.HERE), "RELEASE"), encoding="utf-8") as f:
            return f.read().strip() or "unknown"
    except OSError:
        return "unknown"


def version_tuple(text):
    m = VERSION.fullmatch((text or "").strip())
    return tuple(int(x) for x in m.groups()) if m else None


def token():
    with open(os.path.join(CONFIG, "token"), encoding="utf-8") as f:
        value = f.read().strip()
    if len(value) < 32:
        raise RuntimeError("the server's token is missing or too short: run the install again")
    return value


# ---------------------------------------------------------------- memory

def memory():
    """(bytes available, whether a make may start)."""
    try:
        import compare
        free = compare.memory_available()
    except (OSError, ValueError, StopIteration):
        return None, False
    return free, free >= MEMORY_NEEDED


def gb(n):
    return f"{n / 1024**3:.1f} GB"


def memory_refusal(free):
    if free is None:
        return "waiting: this server's free memory can't be read, so no short is started"
    return (f"waiting: only {gb(free)} of memory is free and a short needs {gb(MEMORY_NEEDED)} "
            "(one peaks at about 4.7 GB); trying again at the next check")


# ---------------------------------------------------------------- what the PC sent

def take_style(place, sent):
    """Keep the PC's style as this server's saved style, with only the settings this Clips knows.
    Returns the settings left out, by name, so the window can say so. Never raises on what was sent."""
    if not isinstance(sent, dict) or not isinstance(sent.get("values"), dict):
        return ["the style could not be read"]
    revision = sent.get("revision")
    revision = revision if type(revision) is int and revision >= 0 else 0
    kept, left_out = {}, []
    for key, value in sent["values"].items():
        try:
            k, v = style.check(key, value)
        except (ValueError, TypeError, AttributeError):
            left_out.append(str(key)[:60])
            continue
        kept[k] = v
    schema = sent.get("schema")
    if type(schema) is int and schema > style.SCHEMA and not left_out:
        left_out.append(f"style format {schema}")
    path = style.path_in(place.state)
    have = style.read(path)
    values = style.merged(kept)
    if have["problem"] or have["values"] != values or have["revision"] != revision:
        style._write(path, revision, values, [])
    write_json(place.file("style-left-out.json"), left_out)
    return left_out


def take_names(place, text):
    if not isinstance(text, str) or len(text.encode("utf-8")) > MAX_NAMES or "\x00" in text:
        return False
    path = place.file("caption names.txt")
    try:
        with open(path, encoding="utf-8") as f:
            if f.read() == text:
                return True
    except OSError:
        pass
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)
    return True


def take_have(place, keys):
    """Clips the PC already has a short of: this server's watcher leaves them alone from now on."""
    path = place.file("made-elsewhere.json")
    have = read_json(path, {})
    fresh = [k for k in keys if k not in have]
    for k in fresh:
        have[k] = now()
    if fresh:
        write_json(path, have)


# ---------------------------------------------------------------- the shorts this server made

_ledger_lock = threading.Lock()


def ledger(place):
    return read_json(place.file("handed.json"), {})


def file_sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def refresh(place):
    """Every finished short in the shorts folder, by its video's SHA-256. A short being made is still a
    .part.mp4 and is not listed."""
    out = place.out
    book = ledger(place)
    by_name = {e["name"]: sha for sha, e in book.items()}
    try:
        names = sorted(os.listdir(out))
    except OSError:
        names = []
    changed = False
    for name in names:
        if not name.lower().endswith(".mp4") or name.endswith(".part.mp4"):
            continue
        path = os.path.join(out, name)
        txt = os.path.splitext(path)[0] + ".txt"
        if not os.path.isfile(txt):
            continue
        st = os.stat(path)
        known = book.get(by_name.get(name, ""))
        if known and known["size"] == st.st_size and known["mtime"] == st.st_mtime_ns:
            continue
        if known:
            book.pop(by_name[name])
        info = shorts.read_txt(txt)
        key = shorts.short_key(name, info)
        sha = file_sha(path)
        book[sha] = {"name": name, "key": key, "size": st.st_size, "mtime": st.st_mtime_ns,
                     "txt_sha256": file_sha(txt), "txt_size": os.path.getsize(txt), "made": now()}
        changed = True
    for sha, e in list(book.items()):
        if not os.path.isfile(os.path.join(out, e["name"])):
            book.pop(sha)
            changed = True
    if changed:
        write_json(place.file("handed.json"), book)
    return book


def tidy(place, book, today=None):
    """Shorts the PC confirmed more than KEEP_DAYS ago are removed, so the disk can't fill. A short the
    PC has not confirmed stays UNCONFIRMED_DAYS, in case the PC is away that long."""
    today = today or dt.datetime.now()
    gone = []
    for sha, e in list(book.items()):
        since, days = (e["confirmed"], KEEP_DAYS) if e.get("confirmed") else (e["made"], UNCONFIRMED_DAYS)
        if today - dt.datetime.fromisoformat(since) < dt.timedelta(days=days):
            continue
        base = os.path.join(place.out, e["name"])
        for path in (base, os.path.splitext(base)[0] + ".txt"):
            try:
                os.remove(path)
            except FileNotFoundError:
                pass
        book.pop(sha)
        gone.append(e["name"])
    if gone:
        write_json(place.file("handed.json"), book)
        shorts.log(f"server: removed {len(gone)} old short{'' if len(gone) == 1 else 's'}: kept {KEEP_DAYS} days "
                   f"once the PC has one, {UNCONFIRMED_DAYS} days if it never fetched it")
    return gone


def confirm(place, shas):
    with _ledger_lock:
        book = refresh(place)
        for sha in shas:
            if sha in book and not book[sha].get("confirmed"):
                book[sha]["confirmed"] = now()
        write_json(place.file("handed.json"), book)
        tidy(place, book)


def listed(book):
    return [{"id": sha, "key": e["key"], "name": e["name"], "size": e["size"], "sha256": sha,
             "txt_size": e["txt_size"], "txt_sha256": e["txt_sha256"]}
            for sha, e in sorted(book.items(), key=lambda x: x[1]["made"]) if not e.get("confirmed")]


def made(place):
    """{clip key: "done" | "skipped" | "failed"} for every clip this server made, chose not to make, or
    gave up on after its last try."""
    out = {}
    for key, e in read_json(place.file("seen.json"), {}).items():
        if e.get("done"):
            out[key] = "done"
        elif e.get("skipped"):
            out[key] = "skipped"
        elif e.get("failed") and e.get("tries", 0) >= shorts.MAX_TRIES:
            out[key] = "failed"
    return out


def status(place):
    seen = read_json(place.file("seen.json"), {})
    failed = sorted(({"key": k, "why": str(e["failed"])[:300], "tries": e.get("tries", 0), "at": e.get("at", "")}
                     for k, e in seen.items() if e.get("failed")), key=lambda f: f["at"], reverse=True)
    free, enough = memory()
    checking = shorts.checking(place.file("running.lock"))
    making = read_json(place.file("making.json"), {}) if checking else {}
    return {
        "api": API, "version": version(), "style_schema": style.SCHEMA, "now": now(),
        "last": read_json(place.file("last.json"), {}),
        "making": making or None,
        "failed": failed[:SHOWN_FAILURES],
        "memory": {"available": free, "needed": MEMORY_NEEDED, "enough": enough},
        "style_left_out": read_json(place.file("style-left-out.json"), []),
        "update": read_json(place.file("update.json"), {}),
        "checking": checking,
    }


def waiting_for_pc(place):
    """Why the server makes nothing now, or None. It makes only once a PC has told it which clips it has
    (else it would make the past week again), and not while that PC chose to make new shorts itself."""
    told = read_json(place.file("pc.json"), {})
    if not told:
        return "waiting: no PC has connected yet, so it doesn't know which clips already have shorts"
    if told.get("chosen") == "pc":
        return "waiting: the PC makes new shorts itself (chosen in its window)"
    return None


def sync(place, body):
    """One contact from the PC: what it sent is taken in, and what it needs is sent back."""
    if not isinstance(body, dict):
        raise ValueError("expected an object")
    have = body.get("have", [])
    if not isinstance(have, list) or len(have) > MAX_HAVE or not all(isinstance(k, str) and KEY.fullmatch(k) for k in have):
        raise ValueError("have: a list of clip keys")
    if "names" in body and not take_names(place, body["names"]):
        raise ValueError(f"names: text of at most {MAX_NAMES} bytes")
    chosen = body.get("chosen", "server")
    if chosen not in ("server", "pc"):
        raise ValueError("chosen: server or pc")
    left_out = take_style(place, body["style"]) if body.get("style") is not None else []
    with _ledger_lock:
        take_have(place, have)
        write_json(place.file("pc.json"), {"chosen": chosen, "at": now()})
        book = refresh(place)
        tidy(place, book)
    out = status(place)
    out.update(made=made(place), shorts=listed(book), style_left_out=left_out)
    return out


def check_now(place):
    """Start one check of Twitch, as the timer does, unless one is running."""
    if shorts.checking(place.file("running.lock")):
        return {"started": False, "why": "a check is already running"}
    unit = os.environ.get("CLIPS_WATCH_UNIT")
    if unit:
        try:
            subprocess.run(["systemctl", "--user", "start", "--no-block", unit], check=True, timeout=30,
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except (OSError, subprocess.SubprocessError):
            return {"started": False, "why": "the server couldn't start a check; its timer checks within 15 minutes"}
        return {"started": True}
    subprocess.Popen([sys.executable, os.path.join(shorts.HERE, "shorts.py"), "watch", "--once"],
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True, close_fds=True)
    return {"started": True}


# ---------------------------------------------------------------- the service

class Handler(http.server.BaseHTTPRequestHandler):
    server_version = "clips-server"
    sys_version = ""
    timeout = TIMEOUT
    expected = None
    place = None

    def log_message(self, *args):
        pass

    def reply(self, code, data):
        raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def allowed(self):
        given = self.headers.get("Authorization", "")
        if not given.startswith("Bearer "):
            given = ""
        ok = hmac.compare_digest(given[7:].encode("utf-8", "replace"), self.expected.encode("utf-8"))
        if not ok:
            self.reply(401, {"error": "wrong or missing token"})
        return ok

    def body(self):
        try:
            size = int(self.headers.get("Content-Length", ""))
        except ValueError:
            self.reply(411, {"error": "a length is needed"})
            return None
        if size < 0 or size > MAX_BODY:
            self.reply(413, {"error": f"at most {MAX_BODY} bytes"})
            return None
        try:
            return json.loads(self.rfile.read(size).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            self.reply(400, {"error": "not JSON"})
            return None

    def route(self):
        return urllib.parse.urlsplit(self.path).path

    def do_GET(self):
        if not self.allowed():
            return
        path = self.route()
        if path == "/v1/status":
            return self.reply(200, status(self.place))
        m = re.fullmatch(r"/v1/shorts/([^/]+)/(video|text)", path)
        if m and SHA.fullmatch(m.group(1)):
            return self.send_short(m.group(1), m.group(2))
        self.reply(404, {"error": "no such thing"})

    def do_POST(self):
        if not self.allowed():
            return
        path = self.route()
        if path not in ("/v1/sync", "/v1/confirm", "/v1/check"):
            return self.reply(404, {"error": "no such thing"})
        body = self.body()
        if body is None:
            return
        try:
            if path == "/v1/sync":
                return self.reply(200, sync(self.place, body))
            if path == "/v1/confirm":
                ids = body.get("ids") if isinstance(body, dict) else None
                if not isinstance(ids, list) or len(ids) > MAX_HAVE or not all(isinstance(i, str) and SHA.fullmatch(i) for i in ids):
                    raise ValueError("ids: a list of SHA-256 values")
                confirm(self.place, ids)
                return self.reply(200, {"ok": True})
            return self.reply(200, check_now(self.place))
        except ValueError as e:
            return self.reply(400, {"error": str(e)})

    def do_PUT(self):
        self.reply(405, {"error": "not allowed"})

    do_DELETE = do_PATCH = do_PUT

    def send_short(self, sha, which):
        with _ledger_lock:
            e = ledger(self.place).get(sha)
        if not e:
            return self.reply(404, {"error": "no such short"})
        folder = os.path.realpath(self.place.out)
        path = os.path.join(folder, e["name"])
        if which == "text":
            path = os.path.splitext(path)[0] + ".txt"
        path = os.path.realpath(path)
        if os.path.dirname(path) != folder or not os.path.isfile(path):
            return self.reply(404, {"error": "no such short"})
        size = os.path.getsize(path)
        self.send_response(200)
        self.send_header("Content-Type", "video/mp4" if which == "video" else "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(size))
        self.end_headers()
        with open(path, "rb") as f:
            for block in iter(lambda: f.read(1 << 20), b""):
                self.wfile.write(block)


class Service(http.server.ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 16


def serve(port=PORT, expected=None, place=None):
    """The service, on 127.0.0.1 only: `tailscale serve` puts it on the person's private network."""
    handler = type("Bound", (Handler,), {"expected": expected or token(), "place": place or Place()})
    service = Service(("127.0.0.1", port), handler)
    shorts.log(f"server: answering on 127.0.0.1:{service.server_address[1]}, version {version()}")
    return service


# ---------------------------------------------------------------- keeping itself up to date

def git(*args, cwd=None):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()


def latest_release():
    req = urllib.request.Request(LATEST, headers={"Accept": "application/vnd.github+json", "User-Agent": "clips-server"})
    with urllib.request.urlopen(req, timeout=30) as r:
        tag = json.load(r).get("tag_name", "")
    if not version_tuple(tag) or not tag.startswith("v"):
        raise RuntimeError(f"the newest release has a tag that is not vX.Y.Z: {tag[:40]!r}")
    return tag


def record_update(text, ok=True):
    write_json(Place().file("update.json"), {"at": now(), "text": text, "ok": ok})
    shorts.log(f"server update: {text}")


def update():
    """Put in the newest release, if it is newer and has the server. Never while a check is running: the
    check lock is held for the whole swap, so no make can start meanwhile."""
    mine = version()
    if not version_tuple(mine):
        record_update(f"installed from a checkout ({mine}); does not update itself")
        return 0
    try:
        tag = latest_release()
    except Exception as e:
        record_update(f"could not ask GitHub for the newest release ({e.__class__.__name__}); trying again later", False)
        return 1
    if version_tuple(tag) <= version_tuple(mine):
        record_update(f"up to date ({mine})")
        return 0
    if not shorts.take_lock():
        record_update(f"{tag} is out; a short is being made, so it goes in at the next update check")
        return 0
    try:
        repo = os.path.join(HOME, "repo")
        if not os.path.isdir(repo):
            git("clone", "--bare", "--quiet", f"https://github.com/{REPO}.git", repo)
        git("fetch", "--quiet", "--force", "origin", "+refs/heads/main:refs/heads/main",
            f"+refs/tags/{tag}:refs/tags/{tag}", cwd=repo)
        commit = git("rev-parse", "--verify", f"refs/tags/{tag}^{{commit}}", cwd=repo)
        try:
            git("merge-base", "--is-ancestor", commit, "refs/heads/main", cwd=repo)
        except subprocess.CalledProcessError:
            record_update(f"{tag} is not on main; not put in", False)
            return 1
        try:
            git("cat-file", "-e", f"{commit}:tools/server/install.sh", cwd=repo)
        except subprocess.CalledProcessError:
            record_update(f"{tag} has no server install; staying on {mine}", False)
            return 1
        unpack = os.path.join(HOME, "unpack")
        subprocess.run(["rm", "-rf", unpack], check=True)
        os.makedirs(unpack)
        archive = subprocess.Popen(["git", "archive", "--format=tar", commit], cwd=repo, stdout=subprocess.PIPE)
        subprocess.run(["tar", "-x", "-C", unpack], stdin=archive.stdout, check=True)
        if archive.wait() != 0:
            raise RuntimeError("git archive failed")
        p = subprocess.run(["bash", os.path.join(unpack, "tools", "server", "install.sh"), "--update", "--version", tag],
                           capture_output=True, text=True)
        subprocess.run(["rm", "-rf", unpack])
        if p.returncode != 0:
            tail = (p.stdout + p.stderr).strip().splitlines()[-3:]
            record_update(f"{tag} failed its self-test and was taken out again; still on {mine}: {' / '.join(tail)}", False)
            return 1
        record_update(f"updated from {mine} to {tag}")
        return 0
    except Exception as e:
        record_update(f"{tag} could not be put in ({e.__class__.__name__}: {str(e)[:200]}); still on {mine}", False)
        return 1
    finally:
        try:
            os.remove(shorts.LOCK)
        except OSError:
            pass


# ---------------------------------------------------------------- self-test and the line

MODELS = {  # what faster-whisper downloads for each model, pinned by revision, with model.bin's size
    "Systran/faster-whisper-large-v3": ("edaa852ec7e145841d8ffdb056a99866b5f0a478", 3087284237),
    "mobiuslabsgmbh/faster-whisper-large-v3-turbo": ("0a363e9161cbc7ed1431c9597a8ceaf0c4f78fcf", 1617884929),
}


def model_file(repo):
    revision, _ = MODELS[repo]
    return os.path.join(shorts.MODELS, "models--" + repo.replace("/", "--"), "snapshots", revision, "model.bin")


def selftest(address=None):
    """Prove every piece a make needs, without making anything. Returns the failures."""
    import numpy as np
    import gametext
    failures = []

    def say(ok, what, why=""):
        print(f"{'ok    ' if ok else 'FAILED'}  {what}{'' if ok else ': ' + why}", flush=True)
        if not ok:
            failures.append(what)

    say(sys.version_info >= (3, 12), f"Python {sys.version.split()[0]}", "needs 3.12 or newer")
    try:
        ffmpeg = shorts.tool("ffmpeg")
        filters = subprocess.run([ffmpeg, "-hide_banner", "-filters"], capture_output=True, text=True).stdout
        encoders = subprocess.run([ffmpeg, "-hide_banner", "-encoders"], capture_output=True, text=True).stdout
        say(re.search(r"^\s*\S+\s+ass\s", filters, re.M) is not None, "FFmpeg draws captions (libass)", "this FFmpeg has no ass filter")
        say("libx264" in encoders, "FFmpeg encodes H.264 (x264)", "this FFmpeg has no libx264")
        say(bool(shorts.tool("ffprobe")), "FFprobe")
    except Exception as e:
        say(False, "FFmpeg", str(e))
    try:
        ytdlp = shorts.tool("yt-dlp")
        out = subprocess.run([ytdlp, "--version"], capture_output=True, text=True, timeout=60).stdout.strip()
        say(bool(out), f"yt-dlp {out}", "did not answer")
    except Exception as e:
        say(False, "yt-dlp", str(e))
    try:
        reader = gametext.OnnxReader()
        reader.line(np.full((48, 200), 255, np.uint8))
        say(True, "the text reader for the game's subtitles")
    except Exception as e:
        say(False, "the text reader for the game's subtitles", str(e))
    for repo, (revision, size) in MODELS.items():
        path = model_file(repo)
        got = os.path.getsize(path) if os.path.isfile(path) else None
        say(got == size, f"speech model {repo.split('/')[-1]}", f"expected {size} bytes at {path}, found {got}")
    free, enough = memory()
    print(f"note    {gb(free) if free is not None else 'unknown'} of memory free now; a short needs {gb(MEMORY_NEEDED)}"
          + ("" if enough else ": makes wait until there is"), flush=True)
    base = address or f"http://127.0.0.1:{PORT}"
    try:
        expected = token()
        refused = ask(base, "/v1/status", None)
        say(refused == 401, "the service refuses a request without the token", f"answered {refused}")
        answered = ask(base, "/v1/status", expected)
        say(isinstance(answered, dict) and answered.get("api") == API, f"the service answers with the token at {base}",
            f"answered {answered!r:.80}")
    except Exception as e:
        say(False, "the service", f"{e.__class__.__name__}: {e}")
    return failures


def ask(base, path, secret):
    req = urllib.request.Request(base.rstrip("/") + path, headers={"Authorization": f"Bearer {secret}"} if secret else {})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        return e.code


def line(address):
    return f"clips-server {address.rstrip('/')} {token()}"


def cli(args):
    import argparse
    ap = argparse.ArgumentParser(prog="shorts.py server")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("serve")
    s.add_argument("--port", type=int, default=PORT)
    sub.add_parser("update")
    t = sub.add_parser("selftest")
    t.add_argument("--address")
    ln = sub.add_parser("line")
    ln.add_argument("address", nargs="?")
    a = ap.parse_args(args)
    if a.cmd == "serve":
        service = serve(a.port)
        try:
            service.serve_forever()
        finally:
            service.server_close()
        return 0
    if a.cmd == "update":
        return update()
    if a.cmd == "selftest":
        failed = selftest(a.address)
        print("Self-test passed." if not failed else f"Self-test FAILED: {', '.join(failed)}", flush=True)
        return 1 if failed else 0
    address = a.address
    if not address:
        try:
            with open(os.path.join(CONFIG, "address"), encoding="utf-8") as f:
                address = f.read().strip()
        except OSError:
            print("No address yet: run the install, or give the address.", file=sys.stderr)
            return 2
    print(line(address))
    return 0
