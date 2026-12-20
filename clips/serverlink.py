"""The PC's side of the Clips server: the person chose "Make new shorts on: my server", so the PC's
watcher fetches the shorts the server made instead of making them, and takes over when the server has
not answered for 30 minutes. Why it is built this way: decisions/2026-12-18-clips-server.md."""
import datetime as dt
import hashlib
import http.client
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass

import shorts
import style

API = 1
SERVICE = "stream-clips-server"  # Windows Credential Manager entry holding the pasted line
TAKE_OVER_AFTER = dt.timedelta(minutes=30)
TIMEOUT = 20
FETCH_TIMEOUT = 60
MAX_VIDEO = 2 << 30
MAX_TEXT = 256 << 10
MAX_ANSWER = 4 << 20
ASK_WAIT = 15 * 60
ASK_EVERY = 15
RECENT = dt.timedelta(days=30)  # the server only looks at a week of clips; older keys aren't sent
KEY = re.compile(r"[A-Za-z0-9_-]{1,100}")
SHA = re.compile(r"[0-9a-f]{64}")
LINE = re.compile(r"clips-server\s+(\S+)\s+([A-Za-z0-9_-]{32,128})")
LOCAL = ("127.0.0.1", "localhost", "::1")
_memory = {}  # a trial run keeps the pasted line for this run only


@dataclass
class Paths:
    state: str
    out_dir: str
    style: str
    names: str

    @property
    def mode(self):
        return os.path.join(self.state, "make-on.json")

    @property
    def link(self):
        return os.path.join(self.state, "server-link.json")

    @property
    def seen(self):
        return os.path.join(self.state, "seen.json")

    @property
    def elsewhere(self):
        return os.path.join(self.state, "made-elsewhere.json")


def pc_paths():
    return Paths(shorts.STATE, shorts.OUT_DIR, style.path_in(shorts.STATE), shorts.CAPTION_NAMES)


def read_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return default
    return data if isinstance(data, type(default)) else default


def write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1, ensure_ascii=False)
    os.replace(tmp, path)


def now():
    return dt.datetime.now().replace(microsecond=0)


def clock(when):
    return when.strftime("%I:%M %p").lstrip("0")


# ---------------------------------------------------------------- the pasted line

def parse_line(text):
    """(address, token) from the line the install printed. ValueError says what is wrong, plainly."""
    m = LINE.fullmatch((text or "").strip())
    if not m:
        raise ValueError("That isn't the line from your server. It is one line that starts with clips-server; "
                         "copy all of it from where the server's install printed it.")
    address, token = m.groups()
    parts = urllib.parse.urlsplit(address)
    host = parts.hostname or ""
    try:
        parts.port
    except ValueError:
        host = ""
    if (parts.scheme not in ("https", "http") or not host or parts.username or parts.password
            or parts.path not in ("", "/") or parts.query or parts.fragment):
        raise ValueError("The address in that line doesn't look right. Run the install on the server again "
                         "and paste the new line.")
    if parts.scheme == "http" and host not in LOCAL:
        raise ValueError("The address in that line isn't private (it must start with https://). Run the install "
                         "on the server again; it puts the server on your tailnet.")
    return address.rstrip("/"), token


def saved_line(trial=False):
    if trial:
        return _memory.get("line")
    try:
        import keyring
        return keyring.get_password(SERVICE, "line")
    except Exception:
        return None


def save_line(line, trial=False):
    if trial:
        _memory["line"] = line
        return
    import keyring
    keyring.set_password(SERVICE, "line", line)


def where(paths):
    return "server" if read_json(paths.mode, {}).get("where") == "server" else "pc"


def set_where(paths, place):
    write_json(paths.mode, {"where": place, "at": now().isoformat()})


# ---------------------------------------------------------------- talking to the server

class Unreachable(Exception):
    """The server could not be asked, or did not answer as it should. The message is for the person."""


class Damaged(Exception):
    """One short arrived with the wrong size or checksum, or didn't match its clip: it is not kept."""


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirects)


class Server:
    def __init__(self, line):
        self.address, self.token = parse_line(line)

    def open(self, method, path, body=None, timeout=None):
        data = None if body is None else json.dumps(body).encode("utf-8")
        req = urllib.request.Request(self.address + path, data=data, method=method, headers={
            "Authorization": f"Bearer {self.token}", "Content-Type": "application/json", "User-Agent": "clips"})
        try:
            return _opener.open(req, timeout=timeout or TIMEOUT)
        except urllib.error.HTTPError as e:
            if e.code == 401:
                raise Unreachable("your server refused this PC's key: run the install on the server again "
                                  "and paste the line it prints") from e
            raise Unreachable(f"your server answered with an error ({e.code})") from e
        except (urllib.error.URLError, OSError) as e:
            raise Unreachable("your server didn't answer: is it on and on your tailnet?") from e

    def call(self, method, path, body=None):
        try:
            with self.open(method, path, body) as r:
                raw = r.read(MAX_ANSWER + 1)
        except (http.client.HTTPException, OSError) as e:
            raise Unreachable("your server stopped answering partway") from e
        if len(raw) > MAX_ANSWER:
            raise Unreachable("your server sent more than expected")
        try:
            answer = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError) as e:
            raise Unreachable("your server sent something this Clips can't read") from e
        if not isinstance(answer, dict):
            raise Unreachable("your server sent something this Clips can't read")
        return answer

    def fetch(self, path, size, sha, dest=None):
        """The file's bytes, or written to dest, refused unless its size and SHA-256 are what the server
        listed. A refused file is never kept."""
        h = hashlib.sha256()
        got = 0
        chunks = []
        out = open(dest, "wb") if dest else None
        try:
            with self.open("GET", path, timeout=FETCH_TIMEOUT) as r:
                while True:
                    try:
                        block = r.read(1 << 20)
                    except (http.client.HTTPException, OSError) as e:
                        raise Unreachable("your server stopped answering partway") from e
                    if not block:
                        break
                    got += len(block)
                    if got > size:
                        break
                    h.update(block)
                    (out.write if out else chunks.append)(block)
        except BaseException:
            if out:
                out.close()
                os.remove(dest)
            raise
        if out:
            out.close()
        if got != size or h.hexdigest() != sha:
            if dest:
                os.remove(dest)
            raise Damaged()
        return None if dest else b"".join(chunks)


# ---------------------------------------------------------------- what this PC has

def keys_here(paths):
    """Clips this PC already has a short of (or chose not to make), by the clip's key."""
    keys = set()
    since = now() - RECENT
    for key, e in read_json(paths.seen, {}).items():
        at = _when(e.get("at")) or since
        if e.get("making") and now() - at > dt.timedelta(minutes=30):
            continue
        if (e.get("done") or e.get("skipped") or e.get("making")) and at >= since:
            keys.add(key)
    for folder in (paths.out_dir, os.path.join(paths.out_dir, shorts.ASIDE), os.path.join(paths.out_dir, shorts.OTHER_VERSIONS)):
        try:
            names = os.listdir(folder)
        except OSError:
            continue
        for name in names:
            if not name.lower().endswith(".txt"):
                continue
            path = os.path.join(folder, name)
            try:
                recent = time.time() - os.path.getmtime(path) <= RECENT.total_seconds()
            except OSError:
                continue
            if recent:
                keys.add(shorts.short_key(name, shorts.read_txt(path)))
    return {k for k in keys if KEY.fullmatch(k)}


def mark_have(paths, key, entry):
    seen = read_json(paths.seen, {})
    seen[key] = entry
    write_json(paths.seen, seen)


def valid_short(s):
    return (isinstance(s, dict) and isinstance(s.get("id"), str) and SHA.fullmatch(s["id"])
            and s.get("sha256") == s["id"] and isinstance(s.get("txt_sha256"), str) and SHA.fullmatch(s["txt_sha256"])
            and isinstance(s.get("key"), str) and KEY.fullmatch(s["key"])
            and isinstance(s.get("name"), str) and s["name"].lower().endswith(".mp4")
            and type(s.get("size")) is int and 0 < s["size"] <= MAX_VIDEO
            and type(s.get("txt_size")) is int and 0 < s["txt_size"] <= MAX_TEXT)


def take_short(server, paths, s):
    """Download one short into the shorts folder: the video under a name the window ignores until its
    checksum matches, then its .txt, then the video under its own name."""
    base = shorts.safe_name(os.path.splitext(os.path.basename(s["name"].replace("\\", "/")))[0])
    final = shorts.unique_path(paths.out_dir, base, ".mp4")
    part = final + ".part.mp4"
    os.makedirs(paths.out_dir, exist_ok=True)
    server.fetch(f"/v1/shorts/{s['id']}/video", s["size"], s["sha256"], part)
    try:
        text = server.fetch(f"/v1/shorts/{s['id']}/text", s["txt_size"], s["txt_sha256"])
        if shorts.short_key("", shorts.txt_info(text.decode("utf-8", "replace"))) != s["key"]:
            raise Damaged()
        with open(os.path.splitext(final)[0] + ".txt", "wb") as f:
            f.write(text)
        os.replace(part, final)
    except BaseException:
        if os.path.exists(part):
            os.remove(part)
        raise
    return final


def report(paths, have, pc_version, chosen):
    """What the PC tells the server on each contact: My style, the caption names, the clips it has, and
    whether it chose the server or makes new shorts itself."""
    try:
        with open(paths.style, encoding="utf-8") as f:
            sent_style = json.load(f)
    except (OSError, ValueError):
        sent_style = {"schema": style.SCHEMA, "revision": 0, "values": {}}
    body = {"api": API, "version": pc_version, "style": sent_style, "style_schema": style.SCHEMA,
            "have": sorted(have), "chosen": chosen}
    try:
        with open(paths.names, encoding="utf-8") as f:
            body["names"] = f.read()
    except (OSError, UnicodeDecodeError):
        pass
    return body


def tell(paths, line, chosen, pc_version=""):
    """Tell the server which clips this PC has and which side makes new shorts, without fetching. Raises
    Unreachable."""
    answer = Server(line).call("POST", "/v1/sync", report(paths, keys_here(paths), pc_version, chosen))
    link = read_json(paths.link, {})
    write_json(paths.link, dict(link, told=chosen))
    return answer


def contact(paths, line, pc_version="", ask=False):
    """One contact: send the style, the caption names and the clips this PC has; take in the clips the
    server made; download the shorts this PC doesn't have yet and confirm every one listed. Returns
    {"new": [files], "already": n, "status": the server's status}. Raises Unreachable."""
    server = Server(line)
    if ask:
        server.call("POST", "/v1/sync", report(paths, keys_here(paths), pc_version, "server"))
        server.call("POST", "/v1/check", {})
        waited = time.monotonic()
        while time.monotonic() - waited < ASK_WAIT:
            time.sleep(ASK_EVERY)
            if not server.call("GET", "/v1/status").get("checking"):
                break
    have = keys_here(paths)
    answer = server.call("POST", "/v1/sync", report(paths, have, pc_version, "server"))
    made = answer.get("made") if isinstance(answer.get("made"), dict) else {}
    elsewhere = shorts_elsewhere(paths)
    seen = read_json(paths.seen, {})
    for key, what in made.items():
        if not (isinstance(key, str) and KEY.fullmatch(key)) or key in have:
            continue
        if what == "skipped" and key not in seen:
            mark_have(paths, key, {"skipped": "Twitch's subtitles (your server left it as it is)", "from_server": True,
                                   "at": now().isoformat()})
        if what == "failed":
            if key not in seen:
                mark_have(paths, key, {"failed": "your server couldn't make it", "tries": 0, "from_server": True,
                                       "at": now().isoformat()})
            continue
        if key not in elsewhere:
            elsewhere[key] = now().isoformat()
    write_json(paths.elsewhere, elsewhere)
    listed = answer.get("shorts") if isinstance(answer.get("shorts"), list) else []
    new, confirmed, already, damaged = [], [], 0, 0
    for s in listed:
        if not valid_short(s):
            damaged += 1
            continue
        if s["key"] in have:
            already += 1
        else:
            try:
                final = take_short(server, paths, s)
            except Damaged:
                damaged += 1
                continue
            mark_have(paths, s["key"], {"done": final, "from_server": True, "at": now().isoformat()})
            have.add(s["key"])
            new.append(final)
        confirmed.append(s["id"])
    if confirmed:
        server.call("POST", "/v1/confirm", {"ids": confirmed})
    return {"new": new, "already": already, "damaged": damaged, "status": answer}


def shorts_elsewhere(paths):
    keep_after = now() - dt.timedelta(days=30)
    out = {}
    for key, at in read_json(paths.elsewhere, {}).items():
        try:
            if dt.datetime.fromisoformat(at) >= keep_after:
                out[key] = at
        except (TypeError, ValueError):
            continue
    return out


def ask_status(line):
    """The server's status, for the paste box. Raises Unreachable."""
    return Server(line).call("GET", "/v1/status")


# ---------------------------------------------------------------- the PC's watcher, when the server is chosen

def remember(paths, answer):
    keep = {k: answer.get(k) for k in ("version", "style_schema", "last", "making", "failed", "memory",
                                       "style_left_out", "update", "checking", "now")}
    write_json(paths.link, {"ok_at": now().isoformat(), "down_since": None, "took_over": False, "error": None,
                            "status": keep, "told": "server"})


def give_back(paths):
    """While this PC makes new shorts, every clip the server made but this PC never received (a damaged
    download, say) is this PC's to make again, so none is left unmade."""
    have = keys_here(paths)
    write_json(paths.elsewhere, {k: v for k, v in shorts_elsewhere(paths).items() if k in have})


def on_server(quiet=False, ask=False, paths=None, line=None, pc_version=None, log=None, last_check=None):
    """Called by the PC's watcher under its check lock. "server": the server is in charge, nothing is made
    here. "pc": this PC makes new shorts (it was chosen, or the server has been away 30 minutes)."""
    paths = paths or pc_paths()
    log = log or shorts.log
    last_check = last_check or shorts.last_check
    if where(paths) != "server":
        give_back(paths)
        if read_json(paths.link, {}).get("told", "pc") != "pc":
            try:
                line = line if line is not None else saved_line()
                if line:
                    tell(paths, line, "pc", pc_version if pc_version is not None else installed_version())
            except (Unreachable, ValueError):
                pass
        return "pc"
    line = line if line is not None else saved_line()
    link = read_json(paths.link, {})
    try:
        if not line:
            raise Unreachable("the line from your server isn't saved on this PC: paste it again under Make new shorts on")
        done = contact(paths, line, pc_version if pc_version is not None else installed_version(), ask)
    except (Unreachable, ValueError) as e:
        since = _when(link.get("down_since")) or now()
        took_over = now() - since >= TAKE_OVER_AFTER
        if took_over and not link.get("took_over"):
            log(f"your server has not answered since {clock(since)}: this PC makes new shorts until it is back")
        elif not took_over and not link.get("down_since"):
            log(f"can't reach your server: {e}")
        write_json(paths.link, dict(link, down_since=since.isoformat(), took_over=took_over, error=str(e)))
        if took_over:
            return "pc"
        last_check(f"can't reach your server since {clock(since)}; this PC takes over at "
                   f"{clock(since + TAKE_OVER_AFTER)} if it is still away")
        return "server"
    if link.get("took_over"):
        log("your server answers again: it makes new shorts from now on")
    remember(paths, done["status"])
    for f in done["new"]:
        log(f"  from your server: {os.path.basename(f)}")
    n, bad = len(done["new"]), done["damaged"]
    last = done["status"].get("last") or {}
    checked = _when(last.get("at"))
    said = (f"it last checked {clock(checked)}: {last.get('text', '')}" if checked else "it hasn't checked Twitch yet")
    parts = [f"{n} new short{'' if n == 1 else 's'} from your server"] if n else []
    if bad:
        log(f"  {bad} short{'' if bad == 1 else 's'} from your server arrived damaged and {'was' if bad == 1 else 'were'} not kept")
        parts.append(f"{bad} short{'' if bad == 1 else 's'} from your server arrived damaged and {'was' if bad == 1 else 'were'} "
                     "not kept; it is fetched again at the next check")
    last_check(", ".join(parts) if parts else f"nothing new from your server; {said}")
    return "server"


def installed_version():
    if not shorts.INSTALLED:
        return ""
    try:
        import updates
        return str(updates.current() or "")
    except Exception:
        return ""


def _when(text):
    try:
        return dt.datetime.fromisoformat(text) if text else None
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------- what the window shows

def version_tuple(text):
    m = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", (text or "").strip())
    return tuple(int(x) for x in m.groups()) if m else None


def warnings(status, pc_version=""):
    out = []
    theirs, mine = status.get("version") or "", pc_version or ""
    if version_tuple(theirs) and version_tuple(mine) and version_tuple(theirs) < version_tuple(mine):
        out.append(f"Your server runs Clips {theirs.lstrip('v')}, older than this Clips ({mine.lstrip('v')}). "
                   "It puts in the newest release by itself within 6 hours.")
    elif theirs and not version_tuple(theirs):
        out.append(f"Your server was installed from a test copy ({theirs}) and doesn't update itself.")
    left = status.get("style_left_out") or []
    schema = status.get("style_schema")
    if left or (type(schema) is int and schema < style.SCHEMA):
        out.append("Your server is too old for all of My style" + (f" (it leaves out {', '.join(map(str, left[:6]))})" if left else "")
                   + ". Its shorts use the rest until it updates.")
    update = status.get("update") or {}
    if update.get("ok") is False:
        out.append(f"Your server couldn't update itself: {update.get('text', '')}")
    memory = status.get("memory") or {}
    last = (status.get("last") or {}).get("text", "")
    if last.startswith("waiting:"):
        out.append("Your server is " + last + ".")
    for f in (status.get("failed") or [])[:3]:
        out.append(f"Your server couldn't make a clip (try {f.get('tries', 0)} of 3): {str(f.get('why', ''))[:160]}")
    if memory and memory.get("enough") is False and not last.startswith("waiting:"):
        out.append("Your server is short of memory just now; it waits before starting a short.")
    return out


def summary(paths, trial=False, pc_version=""):
    """{"where", "configured", "state", "line", "warnings"} for the window."""
    place = where(paths)
    link = read_json(paths.link, {})
    out = {"where": place, "configured": bool(saved_line(trial)), "state": "never", "line": "", "warnings": []}
    if place != "server":
        return out
    status = link.get("status") or {}
    ok_at = _when(link.get("ok_at"))
    down = _when(link.get("down_since"))
    if down:
        out["state"] = "took_over" if link.get("took_over") else "down"
        out["line"] = (f"Can't reach your server since {clock(down)}: this PC is making new shorts until it is back."
                       if link.get("took_over") else
                       f"Can't reach your server since {clock(down)} ({link.get('error') or 'no answer'}). "
                       f"This PC makes new shorts from {clock(down + TAKE_OVER_AFTER)} if it is still away.")
    elif ok_at:
        out["state"] = "ok"
        out["line"] = connected_line(status, ok_at)
    else:
        out["line"] = "Your server hasn't been reached yet: press Check now."
    out["warnings"] = warnings(status, pc_version) if status and out["state"] == "ok" else []
    return out


def connected_line(status, ok_at=None):
    last = status.get("last") or {}
    checked = _when(last.get("at"))
    making = status.get("making") or {}
    text = (f"Your server last checked {clock(checked)}" if checked else "Your server hasn't checked Twitch yet")
    if making.get("title"):
        text += f"; making “{making['title']}” now"
    elif last.get("text") and not str(last["text"]).startswith("waiting:"):
        text += f": {last['text']}"
    return text + "."


def connect(paths, text, trial=False, pc_version=""):
    """The paste box: check the line against the server, then keep it and choose the server."""
    try:
        line = " ".join((text or "").split())
        parse_line(line)
        status = ask_status(line)
        if status.get("api") == API:
            status = tell(paths, line, "server", pc_version)
    except ValueError as e:
        return {"ok": False, "error": str(e)}
    except Unreachable as e:
        return {"ok": False, "error": "Not connected: " + str(e) + "."}
    if status.get("api") != API:
        return {"ok": False, "error": "Not connected: your server runs a Clips this one can't talk to. "
                                      "Update both, then paste the line again."}
    try:
        save_line(line, trial)
    except Exception:
        return {"ok": False, "error": "Windows wouldn't keep the line in Credential Manager. Try once more."}
    set_where(paths, "server")
    remember(paths, status)
    checked = _when((status.get("last") or {}).get("at"))
    message = (f"Connected: my server last checked {clock(checked)}" if checked
               else "Connected: my server hasn't checked Twitch yet")
    return {"ok": True, "message": message, "warnings": warnings(status, pc_version)}


def choose(paths, place, trial=False):
    if place not in ("pc", "server"):
        return {"ok": False, "error": "Choose this PC or my server."}
    if place == "server" and not saved_line(trial):
        return {"ok": False, "error": "Paste the line from your server first."}
    set_where(paths, place)
    line = saved_line(trial)
    if place == "server":
        try:
            tell(paths, line, "server")
        except (Unreachable, ValueError):
            pass
        return {"ok": True}
    link = read_json(paths.link, {})
    write_json(paths.link, dict(link, down_since=None, took_over=False))
    give_back(paths)
    if line and link.get("told", "pc") != "pc":
        try:
            tell(paths, line, "pc")
        except (Unreachable, ValueError):
            return {"ok": True, "note": "Your server couldn't be told just now, so it may make new shorts too until "
                                        "this PC reaches it: the watcher, when on, tries at each check."}
    return {"ok": True}
