"""Turn Twitch clips into vertical shorts in Inviser's look.

    shorts.py watch          check for new clips of the last 7 days and make shorts from them; while live,
                             check again every minute until the stream ends (--once: one check only)
    shorts.py make <clip>    make one short from a Twitch clip link or a video file
                             (--title "..." puts a title on it, --out <folder> to save elsewhere)
    shorts.py reedit <short> --plan <plan.json> --version N [--label A]
                             a new version of a judged short, from an edit plan (an A/B pair is two runs)
    shorts.py source <short> <out.mp4>    the clip or moment a short was made from
    shorts.py words <video> <out.json>    the caption words the program would use, with times
    shorts.py style show | set <setting> <value> | reset | undo
                             My style: what every new short starts from (see style.py)
    shorts.py video list | make <broadcast> --out <folder>
                             a saved broadcast's best moments as one horizontal video (see videos.py)

Finished shorts go to Videos\\shorts to post, each with a .txt beside it.
Nothing is posted anywhere. See ..\\notes\\clips.md.
"""
import argparse
import collections
import ctypes
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
import time
import traceback
import urllib.request
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import cv2  # noqa: E402
import numpy as np  # noqa: E402
import camfind  # noqa: E402
import compare  # noqa: E402
import editor  # noqa: E402
import emphasis  # noqa: E402
import gametext  # noqa: E402
import style  # noqa: E402

CHANNEL = "inviserlive"
WINDOWS = sys.platform == "win32"
INSTALLED = getattr(sys, "frozen", False)  # the installed app: its code folder is replaced by each update
if WINDOWS or INSTALLED:  # the installed Clips is the Windows one
    OUT_DIR = os.path.join(os.path.expanduser("~"), "Videos", "shorts to post")
    DATA = os.path.join(os.environ.get("LOCALAPPDATA", HERE), "Clips data") if INSTALLED else HERE
else:  # the engine on a Linux server (decisions/2026-12-18-engine-runs-on-linux.md)
    DATA = os.path.abspath(os.environ.get("CLIPS_DATA") or os.path.join(
        os.environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share"), "clips"))
    OUT_DIR = os.path.join(DATA, "shorts to post")
WORK = os.path.join(DATA, "work")
STATE = os.path.join(DATA, "state")
ASSETS = os.path.join(HERE, "assets")
MODELS = os.path.join(DATA, "models")
OLD_COPY = os.path.join(os.path.expanduser("~"), "apps", "clips")  # where tools/release-clips.ps1 put Clips
SEEN = os.path.join(STATE, "seen.json")
ELSEWHERE = os.path.join(STATE, "made-elsewhere.json")  # clips the other side (the PC or the server) has a short of
SERVER = os.environ.get("CLIPS_ROLE") == "server"  # the Clips server (decisions/2026-12-18-clips-server.md)
LOG = os.path.join(STATE, "log.txt")
LOCK = os.path.join(STATE, "running.lock")
WHISPER_MODEL = "large-v3-turbo"  # long recordings: scanned quickly for moments worth a short
CAPTION_MODEL = "large-v3"        # a clip's captions: slower, but hears names and fast talk better
# Names and words the person's streams use (friends, games), one per line, given to speech-to-text as
# hints. Kept on the PC only: they are the person's own, never in this public repository.
CAPTION_NAMES = os.path.join(STATE, "caption names.txt")
MAX_TRIES = 3
LIVE_EVERY = 60  # seconds between checks while live: "if you're live, check for clips every one minute"
RETRY_AFTER = dt.timedelta(minutes=10)  # a clip that failed waits this long before its next try, so the
                                        # minute checks don't spend its three tries on one short hiccup
TASK = "Inviser clip watcher"  # the Windows scheduled task the app's switch turns on and off
MAX_CLIP_SECONDS = 180

# Twitch's own public web client id, the one twitch.tv and yt-dlp use. No login involved.
GQL_CLIENT_ID = "kimne78kx3ncx6brgo4mv6wki5h1ko"

# Layout of the 1080x1920 short: cam on top, game below. Positions copied from Inviser's CapCut edits.
W, H = 1080, 1920
CAM_H = 608
BODY_CAM_H = 840  # the cam's height while a big body moment is shown bigger
GAME_H = H - CAM_H
# Clips carrying the stream's live captions (Twitch's subtitles) are skipped (the person's rule,
# decisions/0009), so the game part uses the picture's full height.
GAME_SRC_ROWS = 1.0
TAG_X, TAG_Y = W // 2, CAM_H
TITLE_Y = 928
TITLE_SECONDS = 3.0
CAPTION_Y = 1500
YELLOW = "&H0000EBF0&"  # CapCut's caption yellow, #F0EB00
WHITE = "&H00FFFFFF&"
# ASS colours are BGR. Each design keeps a solid outline against bright gameplay.
CAPTION_FONTS = {
    # family, active word, ink, shadow, outline width, shadow depth
    "Classic": ("Montserrat Black", YELLOW, "&H00000000", "&H96000000", 8, 4),
    "Apex": ("Clips Apex", "&H0032FAE9&", "&H00130D14", "&H003226DD", 8, 7),
    "Mochi": ("Clips Mochi", "&H004FC6FF&", "&H002A1028", "&H00833CBA", 9, 6),
    "Respawn": ("Clips Respawn", "&H00BAFF49&", "&H001D1012", "&H00F95744", 7, 6),
}


def caption_font(info):
    font = info.get("caption_font")
    return font if font in CAPTION_FONTS else "Classic"


def caption_size(chunk, widths, big, scale=1.0):
    size = round((150 if big else 128) * scale)
    if not widths:
        letters = sum(len(w["text"]) for w in chunk)
        return min(size, int(1190 / max(1, letters)))
    # Advances in thousandths of an em, including the largest word at peak emphasis.
    advances = [sum(widths.get(c, 1100) for c in w["text"]) for w in chunk]
    width = sum(advances) + max(advances) * .12 + (len(chunk) - 1) * widths[" "]
    return min(size, max(1, int(900000 / width)))


NO_WINDOW = 0x08000000 if WINDOWS else 0  # CREATE_NO_WINDOW: never flash a console window (MON2 may be on stream)
BELOW_NORMAL = 0x00004000   # BELOW_NORMAL_PRIORITY_CLASS
LOWEST = 0x00000040         # IDLE_PRIORITY_CLASS: only what the game and everything else leave over
NICENESS = {BELOW_NORMAL: 10, LOWEST: 19}  # the same two levels off Windows


# ---------------------------------------------------------------- helpers

def log(msg):
    os.makedirs(STATE, exist_ok=True)
    line = f"{dt.datetime.now():%Y-%m-%d %H:%M:%S}  {msg}"
    if os.path.exists(LOG) and os.path.getsize(LOG) > 1_000_000:
        os.replace(LOG, LOG + ".old")
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(line + "\n")
    try:
        print(line, flush=True)
    except OSError:  # the Clips window that started this was closed: a video, minutes of work, goes on without it
        if KEEP_GOING is None:
            raise
        sys.stdout = open(os.devnull, "w", encoding="utf-8")


# Not brought in from the old copy: its locks, and the backup's log, which says what was backed up from
# the old copy's state; brought in, it would tell the installed backup that today's copy is already done.
NOT_BROUGHT = {"running.lock", "backup.lock", "backup.log"}


def bring_in_old_copy(old=OLD_COPY, data=DATA):
    """Once, before the installed Clips first does anything: every file of the old copy's judging, log
    and speech model that the new place doesn't have yet is copied in, so nothing is judged twice or
    downloaded again. The old copy is left as it was, and nothing already in the new place is replaced."""
    mark = os.path.join(data, "brought in.txt")
    if os.path.exists(mark) or not os.path.isdir(old):
        return []
    brought = []
    for part in ("state", "models"):
        src = os.path.join(old, part)
        for folder, _dirs, files in os.walk(src):
            for name in files:
                if name in NOT_BROUGHT:
                    continue
                dst = os.path.join(data, part, os.path.relpath(os.path.join(folder, name), src))
                if os.path.exists(dst):
                    continue
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                copying = f"{dst}.{os.getpid()}.copying"
                shutil.copy2(os.path.join(folder, name), copying)
                try:
                    os.link(copying, dst)  # never replaces: the window or watcher may have written it meanwhile
                    brought.append(os.path.relpath(dst, data))
                except FileExistsError:
                    pass
                finally:
                    os.remove(copying)
    os.makedirs(data, exist_ok=True)
    with open(mark, "w", encoding="utf-8") as f:
        f.write(f"{dt.datetime.now().isoformat(timespec='seconds')}  {len(brought)} files from {old}\n")
    return brought


def tool(name):
    exe = name + ".exe" if WINDOWS else name
    bundled = os.path.join(HERE, "bin", exe)  # the installed app carries the versions it was tested with
    if os.path.isfile(bundled):
        return bundled
    found = shutil.which(name)
    if found:
        return found
    if not WINDOWS:
        beside = os.path.join(os.path.dirname(sys.executable), exe)  # yt-dlp installed into the engine's own Python
        if os.path.isfile(beside):
            return beside
        raise RuntimeError(f"{name} is not installed")
    # Scheduled tasks may start without the winget folders on PATH.
    pkgs = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "WinGet", "Packages")
    for root, _dirs, files in os.walk(pkgs):
        if name + ".exe" in files:
            return os.path.join(root, name + ".exe")
    raise RuntimeError(f"{name} is not installed")


KEEP_GOING = None  # while a video is made: called as a tool starts and every few seconds it runs, and raises to stop it


def run(args, limit=None, **kw):
    """limit: seconds the tool may take, for one that fetches: a connection that stalls never ends it."""
    kw.setdefault("capture_output", True)
    if KEEP_GOING:
        KEEP_GOING()  # many short tools in a row are never running long enough to be asked about
    p = (run_watched(args, KEEP_GOING, limit, **kw) if KEEP_GOING or limit
         else subprocess.run(args, creationflags=NO_WINDOW, **kw))
    if p.returncode != 0:
        err = p.stderr.decode("utf-8", "replace") if isinstance(p.stderr, bytes) else (p.stderr or "")
        raise RuntimeError(f"{os.path.basename(args[0])} failed: {err.strip()[-800:]}")
    return p


def run_watched(args, keep_going=None, limit=None, capture_output=True, every=5, **kw):
    """subprocess.run, asking keep_going every few seconds, for at most `limit` seconds. When it raises, or the
    time is up, the tool is stopped with everything it started: ending yt-dlp alone leaves its FFmpeg running."""
    pipe = subprocess.PIPE if capture_output else None
    p = subprocess.Popen(args, stdout=pipe, stderr=pipe, creationflags=NO_WINDOW, start_new_session=not WINDOWS, **kw)
    ends = time.monotonic() + limit if limit else None
    try:
        while True:
            try:
                out, err = p.communicate(timeout=min(every, max(0.0, ends - time.monotonic())) if ends else every)
                return subprocess.CompletedProcess(args, p.returncode, out, err)
            except subprocess.TimeoutExpired:
                if ends and time.monotonic() >= ends:
                    raise RuntimeError(f"{os.path.basename(args[0])} was stopped: not done after {limit:.0f} s") from None
                if keep_going:
                    keep_going()
    except BaseException:
        stop_tree(p)
        raise


def stop_tree(p):
    """End a tool and what it started."""
    if WINDOWS:
        subprocess.run(["taskkill", "/pid", str(p.pid), "/t", "/f"], capture_output=True, creationflags=NO_WINDOW)
    else:
        try:
            os.killpg(p.pid, 9)
        except OSError:
            pass
    p.kill()
    p.communicate()


def set_priority(level):
    """This process's priority; the tools it starts (yt-dlp, FFmpeg) start with the same one."""
    if not WINDOWS:
        set_niceness(NICENESS[level])
        return
    try:
        # The handle is pointer-sized. Left to ctypes' defaults it was cut short and the call failed
        # without a word, so nothing ever ran at lower priority (found 2026-11-28 by measuring).
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.GetCurrentProcess.restype = ctypes.c_void_p
        k.SetPriorityClass.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        if not k.SetPriorityClass(k.GetCurrentProcess(), level):
            log(f"could not set the priority (Windows error {ctypes.get_last_error()})")
    except Exception as e:
        log(f"could not set the priority ({e})")


def set_niceness(wanted):
    """Off Windows: nice 10 or 19, for every thread (on Linux each thread has its own). A process may
    not raise its own priority again, so after a live stretch at 19 it stays at 19 until it ends; that
    only ever errs towards leaving the computer alone."""
    try:
        threads = [int(t) for t in os.listdir("/proc/self/task")]
    except OSError:
        threads = [0]
    for thread in threads:
        try:
            if wanted > os.getpriority(os.PRIO_PROCESS, thread):
                os.setpriority(os.PRIO_PROCESS, thread, wanted)
        except ProcessLookupError:
            pass
        except OSError as e:
            log(f"could not set the priority ({e})")
            return


def lower_priority():
    set_priority(BELOW_NORMAL)


def match_priority_to_stream():
    """The watcher works while live too, at the lowest priority, so the game keeps the PC (decision
    2026-11-28-clip-watcher-works-while-live). If Twitch can't be asked, it is treated as live."""
    try:
        live = "live" if is_live() else "offline"
    except Exception:
        live = "unknown"
    set_priority(BELOW_NORMAL if live == "offline" else LOWEST)
    # In Full quality (the default) a short made while live gets the same work as one made offline,
    # only slower (decisions/2026-12-12-second-listen-while-live.md). Performance and Balanced are the
    # opt-in exceptions (decisions/2026-12-17-optional-light-pass-while-live.md).
    return live


def safe_name(text, limit=80):
    text = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", text).strip().rstrip(".")
    return text[:limit].strip() or "short"


ASIDE = "set aside"  # folder inside the shorts folder, for shorts the person put away in the app


def name_taken(folder, name):
    """True when anything belongs to this video name here: the video, its text, or a half-made one."""
    stem = os.path.splitext(name)[0]
    return any(os.path.exists(os.path.join(folder, x)) for x in (name, stem + ".txt", name + ".part.mp4"))


def unique_path(folder, base, ext):
    """A file name for a new short that nothing else has, the set-aside ones included, so a new short
    can never land on top of one that might be brought back."""
    name = base + ext
    n = 2
    while name_taken(folder, name) or name_taken(os.path.join(folder, ASIDE), name):
        name = f"{base} ({n}){ext}"
        n += 1
    return os.path.join(folder, name)


def read_txt(path):
    """What the .txt beside a short says about it."""
    try:
        with open(path, encoding="utf-8") as f:
            return txt_info(f.read())
    except OSError:
        return {}


def txt_info(text):
    info = {}
    for key, field in (("Title", "title"), ("Game", "game"), ("Twitch clip", "url"), ("Said in it", "said"),
                       ("Source file", "source"), ("Moment", "moment"), ("Trimmed", "trimmed"),
                       ("Version", "version"), ("Style", "style"), ("Made from", "made_from"),
                       ("Changes", "changes"), ("Caption font", "caption_font"), ("Look", "look"), ("Hook", "hook"), ("Opening", "opening"),
                       ("Timeline", "timeline"), ("Preview", "preview"), ("Edit profile", "profile"),
                       ("Cuts", "cuts"), ("My style", "my_style"), ("Footage", "footage")):
        m = re.search(rf"^{key}: (.*)$", text, re.M)
        if m:
            info[field] = m.group(1).strip()
    m = re.search(r"^Clipped by: (\S+) on (\S*)$", text, re.M)
    if m:
        info["clipped_by"], info["date"] = m.group(1), m.group(2)
    if info.get("title", "").startswith("none yet"):
        info["title"] = ""
    if info.get("game") == "not known":  # a moment from a long video has no game
        info["game"] = ""
    m = re.search(r"^Caption to paste:\n(.*)", text, re.M | re.S)
    if m:
        info["caption"] = m.group(1).strip()
    return info


# ---------------------------------------------------------------- Twitch

def gql(query, strict=False):
    """strict: an answer with an error in it raises, for a question where "nothing there" decides something."""
    req = urllib.request.Request(
        "https://gql.twitch.tv/gql",
        data=json.dumps({"query": query}).encode(),
        headers={"Client-Id": GQL_CLIENT_ID, "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=20) as r:
        answer = json.load(r)
    if strict and answer.get("errors"):
        raise RuntimeError(f"Twitch answered with an error: {str(answer['errors'])[:200]}")
    return answer["data"]


def is_live():
    return gql('query{ user(login:"%s"){ stream{ id } } }' % CHANNEL)["user"]["stream"] is not None


def last_stream_title():
    d = gql('query{ user(login:"%s"){ lastBroadcast{ title } } }' % CHANNEL)
    return ((d["user"] or {}).get("lastBroadcast") or {}).get("title") or ""


def clip_details(slug):
    q = ('query{ clip(slug:"%s"){ title createdAt durationSeconds videoOffsetSeconds video{ id } '
         'curator{ login } game{ name } } }' % slug.replace('"', ""))
    return gql(q)["clip"] or {}


def recent_clips(days=7):
    """The channel's clips from the last `days` days.

    Twitch's clip lists are unreliable: each of its two lists (the one twitch.tv's clip page uses,
    read here through yt-dlp, and the plain one) leaves out a few clips on any given ask, and the
    page-by-page one can repeat a clip. Both are read and merged, and every check reads them again,
    so a clip missed once is found on a later check.
    """
    clips, errors = {}, []
    period = {1: "LAST_DAY", 7: "LAST_WEEK", 30: "LAST_MONTH"}.get(days, "LAST_WEEK")
    try:
        d = gql('query{ user(login:"%s"){ clips(first:100, criteria:{period:%s}){ edges{ node{ slug title createdAt } } } } }'
                % (CHANNEL, period))
        for e in ((d["user"] or {}).get("clips") or {}).get("edges") or []:
            n = e["node"]
            ts = int(dt.datetime.fromisoformat(n["createdAt"].replace("Z", "+00:00")).timestamp())
            clips[n["slug"]] = {"url": f"https://www.twitch.tv/{CHANNEL}/clip/{n['slug']}",
                                "slug": n["slug"], "title": n["title"], "ts": ts}
    except Exception as e:
        errors.append(f"Twitch list: {e}")
    rng = {1: "24hr", 7: "7d", 30: "30d"}.get(days, "7d")
    try:
        p = run([tool("yt-dlp"), "--flat-playlist", "--no-warnings", "--print",
                 "%(url)s\t%(title)s\t%(timestamp)s",
                 f"https://www.twitch.tv/{CHANNEL}/clips?filter=clips&range={rng}"])
        for line in p.stdout.decode("utf-8", "replace").splitlines():
            parts = line.split("\t")
            if len(parts) == 3 and "/clip/" in parts[0]:
                slug = parts[0].rsplit("/", 1)[-1]
                ts = int(parts[2]) if parts[2].isdigit() else 0
                clips.setdefault(slug, {"url": parts[0], "slug": slug, "title": parts[1], "ts": ts})
    except Exception as e:
        errors.append(f"yt-dlp list: {e}")
    if errors and not clips:
        raise RuntimeError("; ".join(errors))
    for err in errors:
        log(f"  one clip list failed ({err[:200]}); using the other")
    return sorted(clips.values(), key=lambda c: c["ts"])


def clip_is_named(title, all_titles, stream_title):
    """Twitch gives an unnamed clip the stream's title. Those don't make good on-screen titles."""
    t = (title or "").strip()
    if not t or t == stream_title.strip():
        return False
    if all_titles.get(t, 0) > 1:      # several clips sharing one title: it's the stream title
        return False
    if len(t) > 40 and " - " in t:    # stream titles here look like "GAME - thing - chatting with viewers"
        return False
    return True


def download(url, slug):
    os.makedirs(WORK, exist_ok=True)
    out = os.path.join(WORK, f"{slug}.{os.getpid()}.mp4")  # per process: the app and the watcher never share one
    if os.path.exists(out):
        os.remove(out)
    # The horizontal clip, best quality. Twitch's "portrait" copies use a crop that is often wrong.
    # Never a live stream or anything long: only clips (Twitch clips are at most 60 seconds).
    run([tool("yt-dlp"), "--no-warnings", "--no-part", "--match-filter", f"!is_live & duration <= {MAX_CLIP_SECONDS}",
         "-f", "b[format_id!^=portrait]", "-S", "res,fps", "-o", out, url])
    if not os.path.exists(out):
        raise RuntimeError("Twitch gave no clip to download (not a clip, live, or longer than a clip)")
    return out


# twitch.tv/<channel>/clip/<id>, m.twitch.tv/clip/<id>, clips.twitch.tv/<id>; with or without https://
CLIP_LINK = re.compile(r"^(?:https?://)?(?:(?:www\.|m\.)?twitch\.tv/(?:[^/?#]+/)?clip/|clips\.twitch\.tv/(?!embed\b))([\w-]+)",
                       re.I)


def clip_slug(link):
    """The clip's id from a Twitch clip link, or None if the link isn't a clip."""
    m = CLIP_LINK.match((link or "").strip())
    return m.group(1) if m else None


# ---------------------------------------------------------------- more of the stream than the clip
# The person, 2026-12-22: a Twitch clip is 30 s, but Twitch's editor can drag it out to a minute or
# more; make every short from the longest footage there is, for its context, but leave nothing boring
# in. The channel's past broadcasts are saved on Twitch, and each clip says which broadcast it is from
# and where (videoOffsetSeconds: where the clip ends, about a second either way, on three clips measured
# 2026-12-22). So the stream around the clip is fetched from its broadcast, which needs no login, and the
# clip is found in it by its sound, which places it to the frame. Without a broadcast (not saved, gone
# after Twitch's days, subscribers only, muted) the short is made from the clip alone, as before.
# What of the footage a short keeps: plan_span.
FOOTAGE_BEFORE = 60.0  # seconds of the stream fetched before the clip, for the lead-up
FOOTAGE_AFTER = 30.0   # and after it, for the reaction the clip cut off
FOOTAGE_SLACK = 8.0    # more either side, as Twitch's place for the clip is about a second off
FOOTAGE_MATCH = 0.5    # how alike the clip and the stream must sound: 0.86-0.94 measured, wrong places 0.02-0.06
FOOTAGE_WAIT = 90      # seconds after a clip is made before the watcher makes it: the stream after the
                       # clip has to be on Twitch first (a live broadcast was about 7 s behind, 2026-12-22)
FOOTAGE_PACE_LIVE = 4  # while live, footage is read at 4 times its own speed (about 3 MB/s, 2 min of it in about
                       # 35 s instead of 6) so it never floods the connection the game and the stream share.
                       # yt-dlp's --limit-rate does nothing for a stretch, which FFmpeg fetches (tried 2026-12-22)
FOOTAGE_LINE = re.compile(r"Twitch broadcast (\d+) from (\d+(?:\.\d+)?) to (\d+(?:\.\d+)?) s; "
                          r"the clip is (\d+(?:\.\d+)?)-(\d+(?:\.\d+)?) s of it")
FOOTAGE_KEPT = re.compile(r"this short keeps (\d+(?:\.\d+)?)-(\d+(?:\.\d+)?) s")
FOOTAGE_LIMIT = 300.0  # seconds fetching a stretch may take (twice its length when that is more), then it is
                       # stopped: a connection that stalled held the watcher's lock for good (review, 2026-12-25)
FOOTAGE_HOLE = 0.5     # seconds without picture or sound in it that mean a piece never came. yt-dlp calls that a
                       # success, and the short then started 10 s early with its captions out of step (same review)
MUTED_LEAST = 3.0      # seconds of no sound at all that mean Twitch muted it: a mic and a game are never at zero
FOOTAGE_LATER = ("The stream around this clip couldn't be fetched from Twitch just now, so nothing was changed. "
                 "Try again in a few minutes.")
FOOTAGE_LOST = ("Twitch no longer has the stream around this clip, or has muted it. This short shows some of it, "
                "and a new one couldn't, so nothing was changed.")
FOOTAGE_GONE = "the broadcast is gone from Twitch or muted now, so only the clip is in it: the rest is a still picture with no sound"


def footage_text(place, kept=None):
    """The .txt's Footage line: which stretch of which broadcast a short's source is, and where in it the
    clip is. Remakes and re-edits fetch exactly that stretch again, so its times stay the same."""
    text = (f"Twitch broadcast {place['video']} from {place['a']:.3f} to {place['b']:.3f} s; "
            f"the clip is {place['cs']:.3f}-{place['ce']:.3f} s of it")
    if kept:
        before, after = max(0.0, place["cs"] - kept[0]), max(0.0, kept[1] - place["ce"])
        text += (f", this short keeps {kept[0]:.3f}-{kept[1]:.3f} s "
                 f"({before:.1f} s from before the clip, {after:.1f} s from after it)")
    if place.get("gone"):
        text += f". This copy: {FOOTAGE_GONE}"
    return text


def footage_of(info):
    """Where a short's footage is, from its .txt (info["footage"]), or None for a short of a clip alone."""
    m = FOOTAGE_LINE.search(info.get("footage") or "")
    if not m:
        return None
    a, b, cs, ce = (float(v) for v in m.groups()[1:])
    if not (0 <= a < b and 0 <= cs < ce <= b - a + 0.5):
        return None
    return {"video": m.group(1), "a": a, "b": b, "cs": cs, "ce": ce, "gone": FOOTAGE_GONE in info["footage"]}


def footage_kept(info):
    """(start, end) of the footage a first cut kept, or None."""
    m = FOOTAGE_KEPT.search(info.get("footage") or "")
    return (float(m.group(1)), float(m.group(2))) if m else None


def shows_around(info):
    """Whether a short shows any of the stream around its clip."""
    place, kept = footage_of(info), footage_kept(info)
    return bool(place and kept and (kept[0] < place["cs"] - 0.5 or kept[1] > place["ce"] + 0.5))


def footage_whole(info):
    """What a version of a short keeps when its plan names nothing: what the first cut kept, and no more than
    the clip when the rest is only a still picture. None for a short of a clip alone."""
    place, kept = footage_of(info), footage_kept(info)
    if place and place["gone"]:
        a, b = kept or (place["cs"], place["ce"])
        a, b = max(a, place["cs"]), min(b, place["ce"])
        return (a, b) if b - a >= FINAL_MIN else (place["cs"], place["ce"])
    return kept if place else None


class Damaged(RuntimeError):
    """A stretch of a broadcast came with a piece missing, twice."""


def remove(path):
    try:
        os.remove(path)
    except OSError:
        pass


def hole(video):
    """The longest stretch of a file, in seconds, with no picture or no sound in it. From the times its
    packets carry, so nothing is decoded."""
    j = json.loads(run([tool("ffprobe"), "-v", "error", "-show_entries", "packet=codec_type,pts_time:format=duration",
                        "-of", "json", video]).stdout)
    end = float(j["format"]["duration"])
    worst = 0.0
    for kind in ("video", "audio"):
        times = sorted(max(0.0, float(k["pts_time"])) for k in j.get("packets") or []
                       if k.get("codec_type") == kind and k.get("pts_time") not in (None, "N/A"))
        times = [0.0] + times + [end]
        worst = max(worst, max(b - a for a, b in zip(times, times[1:])))
    return worst


def longest_silence(sound, rate=16000):
    """The longest stretch, in seconds, with nothing in it at all: what Twitch leaves where it muted."""
    step = rate // 10
    n = len(sound) // step
    if not n:
        return 0.0
    dead = np.abs(sound[:n * step]).reshape(n, step).max(axis=1) < 1e-4
    longest = count = 0
    for d in dead:
        count = count + 1 if d else 0
        longest = max(longest, count)
    return longest / 10


def broadcast_gone(video):
    """Whether Twitch says it no longer has a broadcast. Raises when it can't be asked."""
    return gql('query{ video(id:"%s"){ id } }' % video, strict=True)["video"] is None


def download_stream(video, a, b, name):
    """Seconds a to b of a saved Twitch broadcast, whole: with a piece missing it is fetched once more, and
    refused if one is missing again (Damaged)."""
    for _ in range(2):
        out = download_stretch(video, a, b, name)
        try:
            missing = hole(out)
        except Exception:
            remove(out)
            raise
        if missing <= FOOTAGE_HOLE:
            return out
        remove(out)
    raise Damaged(f"Twitch gave the broadcast with {missing:.1f} s missing")


def download_stretch(video, a, b, name):
    """Seconds a to b of a saved Twitch broadcast, the stream's own quality. Exact to the frame and the same
    every time (checked 2026-12-22); a broadcast still being streamed gives what it has so far."""
    os.makedirs(WORK, exist_ok=True)
    out = os.path.join(WORK, f"{name}.stream.{os.getpid()}.mp4")
    if os.path.exists(out):
        os.remove(out)
    try:
        live = is_live()
    except Exception:
        live = True  # as everywhere: when Twitch can't be asked, as if live
    try:
        run([tool("yt-dlp"), "--no-warnings", "--no-part", "--ffmpeg-location", os.path.dirname(tool("ffmpeg")),
             *(["--downloader-args", f"ffmpeg_i:-readrate {FOOTAGE_PACE_LIVE}"] if live else []),
             "-f", "b[format_id!^=portrait]", "-S", "res,fps", "--download-sections", f"*{a:.3f}-{b:.3f}",
             "-o", out, f"https://www.twitch.tv/videos/{video}"], limit=max(FOOTAGE_LIMIT, 2 * (b - a)))
    except BaseException:
        remove(out)
        raise
    if not os.path.exists(out):
        raise RuntimeError("Twitch gave none of the broadcast")
    return out


def find_in(long_sound, short_sound, rate=16000, every=8):
    """(seconds, likeness) where the short sound best fits in the long one: likeness 1 is the same sound."""
    def low(x):  # 2 kHz is plenty to line up voices and game sound, and eight times less to work through
        n = len(x) // every * every
        return x[:n].reshape(-1, every).mean(axis=1).astype(np.float64)
    big, small = low(long_sound), low(short_sound)
    if not len(small) or len(small) > len(big):
        return 0.0, 0.0
    size = 1 << int(np.ceil(np.log2(len(big) + len(small))))
    fit = np.fft.irfft(np.fft.rfft(big, size) * np.conj(np.fft.rfft(small, size)), size)[:len(big) - len(small) + 1]
    at = int(np.argmax(fit))
    there = big[at:at + len(small)]
    likeness = float(np.dot(there, small) / (np.linalg.norm(there) * np.linalg.norm(small) + 1e-9))
    return at * every / rate, likeness


def frozen_around(clip, before, total, name):
    """The clip where it sits in footage that is gone: a still of its first and last picture, with no
    sound, before and after it, so a re-edit's times still point at the same moments."""
    out = os.path.join(WORK, f"{name}.held.{os.getpid()}.mp4")
    _, _, length = probe(clip)
    after = max(0.0, total - before - length)
    try:  # two channels: from one, FFmpeg 9.1 never finished the sound at some places (2026-12-25)
        run([tool("ffmpeg"), "-v", "error", "-y", "-i", clip, "-vf",
             f"tpad=start_mode=clone:start_duration={before:.3f}:stop_mode=clone:stop_duration={after:.3f}",
             "-af", f"adelay={int(round(before * 1000))}:all=1,apad", "-t", f"{total:.3f}",
             "-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-c:a", "aac", "-ac", "2", "-b:a", "192k", out],
            limit=FOOTAGE_LIMIT)
    except BaseException:
        remove(out)
        raise
    return out


def fetch_again(url, slug, place, kept, whole):
    """fetch_clip for a short made before: the same stretch of the broadcast. Only when that is gone from
    Twitch, or muted since, is the clip held at its place in it; and with `whole` (the new short replaces one
    that shows some of the stream around its clip) not even then. A fetch that failed for any other reason
    fails the remake, so the short there is stays."""
    src = None
    try:
        src = download_stream(place["video"], place["a"], place["b"], slug)
        if abs(probe(src)[2] - (place["b"] - place["a"])) >= 1.0:
            raise RuntimeError("it came back a different length")
        a, b = kept or (place["cs"], place["ce"])
        silent = longest_silence(decode_audio(src)[int(a * 16000):int(b * 16000)])
    except Exception as e:
        if src:
            remove(src)
        log(f"  the stream around the clip could not be fetched again ({str(e)[-200:]})")
        try:
            gone = broadcast_gone(place["video"])
        except Exception as asked:
            log(f"  and Twitch could not be asked whether it still has it ({str(asked)[-200:]})")
            gone = False
        if not gone:
            raise RuntimeError(FOOTAGE_LATER)
        src = None
    if src and silent < MUTED_LEAST:
        return src, place
    log("  the stream around the clip is " + (f"silent for {silent:.0f} s now" if src else "gone from Twitch"))
    clip = None
    try:
        clip = download(url, slug)
        if src and longest_silence(decode_audio(clip)) >= silent - 1.0:
            whole_stretch, src = src, None  # the clip is just as silent there: nothing was muted since
            return whole_stretch, place
        if whole:
            raise RuntimeError(FOOTAGE_LOST)
        return frozen_around(clip, place["cs"], place["b"] - place["a"], slug), dict(place, gone=True)
    finally:
        for path in (src, clip):
            if path:
                remove(path)


def fetch_clip(slug, details=None, place=None, alone=False, kept=None, whole=False):
    """The video a short of this clip is made from, and its place in the broadcast (None: the clip alone).

    place: the Footage of a short made before (footage_of), fetched again exactly, so its times hold, with
    what of it that short `kept` (fetch_again says what happens when it is gone). alone: the clip by itself,
    for a short made before shorts had footage. Otherwise the stream around the clip is fetched and the
    clip found in it; a clip with Twitch's subtitles is refused, as ever (decision 0009)."""
    url = f"https://clips.twitch.tv/{slug}"
    if alone:
        return download(url, slug), None
    if place:
        return fetch_again(url, slug, place, kept, whole)
    clip = download(url, slug)
    try:
        if camfind.has_live_captions(clip):
            raise SkipClip("it has Twitch's subtitles in it")
    except BaseException:
        remove(clip)
        raise
    try:
        details = details if details is not None else clip_details(slug)
    except Exception as e:
        log(f"  only the clip: Twitch could not be asked where it is in the stream ({str(e)[-200:]})")
        return clip, None
    video, end = (details.get("video") or {}).get("id"), details.get("videoOffsetSeconds")
    if not video or end is None:
        log("  only the clip: its stream was not saved on Twitch")
        return clip, None
    length = probe(clip)[2]
    a = max(0.0, float(end) - length - FOOTAGE_BEFORE - FOOTAGE_SLACK)
    try:
        stream = download_stream(video, a, float(end) + FOOTAGE_AFTER + FOOTAGE_SLACK, slug)
    except Exception as e:
        log(f"  only the clip: the stream around it could not be fetched ({str(e)[-200:]})")
        return clip, None
    try:
        got = probe(stream)[2]
        heard, clip_heard = decode_audio(stream), decode_audio(clip)
        at, likeness = find_in(heard, clip_heard)
        there = heard[int(at * 16000):int(at * 16000) + len(clip_heard)]
        if longest_silence(there) >= max(MUTED_LEAST, longest_silence(clip_heard) + 1.0):
            log("  only the clip: Twitch muted part of it in the stream")  # half of it muted still sounded alike
            remove(stream)
            return clip, None
        if likeness < FOOTAGE_MATCH or got > MAX_CLIP_SECONDS:
            log(f"  only the clip: it could not be found in the stream around it (likeness {likeness:.2f})")
            remove(stream)
            return clip, None
    except Exception as e:  # the clip alone is better than no short
        log(f"  only the clip: it could not be looked for in the stream around it ({e.__class__.__name__}: {str(e)[-200:]})")
        remove(stream)
        return clip, None
    remove(clip)
    place = {"video": str(video), "a": round(a, 3), "b": round(a + got, 3),
             "cs": round(at, 3), "ce": round(min(got, at + length), 3)}
    log(f"  footage: {place['cs']:.1f} s of the stream before the clip and {got - place['ce']:.1f} s after it"
        f" (likeness {likeness:.2f})")
    return stream, place


# ---------------------------------------------------------------- captions

SWEARS = [
    (re.compile(r"fuck", re.I), lambda m: m.group(0)[0] + "**" + m.group(0)[-1]),
    (re.compile(r"shit", re.I), lambda m: m.group(0)[0] + "**" + m.group(0)[-1]),
    (re.compile(r"bitch", re.I), lambda m: m.group(0)[0] + "***" + m.group(0)[-1]),
    (re.compile(r"nigg\w*", re.I), lambda m: m.group(0)[0] + "*" * (len(m.group(0)) - 1)),
    (re.compile(r"fag\w*", re.I), lambda m: m.group(0)[0] + "*" * (len(m.group(0)) - 1)),
    (re.compile(r"retard\w*", re.I), lambda m: m.group(0)[0] + "*" * (len(m.group(0)) - 1)),
]


def censor(word):
    for rx, fn in SWEARS:
        word = rx.sub(fn, word)
    return word


def decode_audio(video):
    """The video's sound as 16 kHz mono samples."""
    raw = run([tool("ffmpeg"), "-v", "error", "-i", video, "-vn", "-ac", "1", "-ar", "16000",
               "-f", "f32le", "-"]).stdout
    return np.frombuffer(raw, np.float32)


# Lines speech-to-text likes to invent over music or silence.
MADE_UP = re.compile(r"see you (next time|in the next)|thanks? (you )?for watching|subscribe", re.I)


def fill_gaps(first, lines, sure=0.5):
    """The first listen's words, with a line of the second listen put in where the first heard (almost)
    nothing of it: "Did y'all see that?" where the first heard only "that" (2026-11-28). lines: the
    second listen, a list of words per line. Elsewhere the first listen stands, so the second only adds
    what was missed, and adds less game talk than taking it whole would (decision 0010).
    Returns (words, the words added)."""
    out, added = list(first), []
    for line in lines:
        if not line:
            continue
        a, b = line[0]["start"], line[-1]["end"]
        inside = [w for w in out if w["end"] > a + 0.05 and w["start"] < b - 0.05]
        heard = [w for w in line if w.get("p", 0.0) >= sure]
        if len(heard) >= 2 * len(inside) + 2:
            out = [w for w in out if w not in inside] + line
            added += line
    return sorted(out, key=lambda w: w["start"]), added


def caption_names(path=None):
    """The person's hint words for speech-to-text, as one line, or None."""
    try:
        with open(path or CAPTION_NAMES, encoding="utf-8") as f:
            names = [n.strip() for n in f.read().splitlines() if n.strip() and not n.lstrip().startswith("#")]
    except OSError:
        return None
    return ", ".join(dict.fromkeys(names))[:400] or None


def doubtful(segment, names=""):
    """A stretch speech-to-text likely made up: a sign-off over music, a loop of the same words,
    something it is itself unsure was speech (on 2026-12-15 it wrote song lyrics under a gunfight), or
    the hint names read back over a quiet stretch ("Skippy, Migneato, Skippy, Cal", 2026-12-15)."""
    def tokens(text):
        return tuple(re.findall(r"[\w']+", text.lower()))

    remaining = tokens(segment.text or "")
    hints = sorted(filter(None, map(tokens, names.split(","))), key=len, reverse=True)
    matched = []
    while remaining:
        name = next((hint for hint in hints if remaining[:len(hint)] == hint), None)
        if not name:
            break
        matched.append(name)
        remaining = remaining[len(name):]
    if not remaining and len(matched) >= 3 and (
            len(set(matched)) < len(matched) or segment.no_speech_prob > 0.6):
        return True
    return (MADE_UP.search(segment.text or "") is not None
            or getattr(segment, "compression_ratio", 1.0) > 2.4
            or (segment.no_speech_prob > 0.6 and segment.avg_logprob < -0.7)
            or segment.avg_logprob < -1.0)


CHUNK = 8.0  # seconds a piece, when speech-to-text cannot time a whole clip's words at once


def in_chunks(listen, audio, seconds=CHUNK, audit=None):
    """`listen` over short pieces of the audio, times moved back into place. faster-whisper sometimes
    fails to time the words of one stretch (IndexError in find_alignment); on 2026-12-15 that threw
    away a whole second listen on three clips of eight, and their captions only started halfway."""
    step, out = int(16000 * seconds), []
    for i in range(0, audio.size, step):
        part = audio[i:i + step]
        if part.size < 1600 or not part.any():
            continue
        try:
            got = listen(part)
        except IndexError:
            if audit is not None:
                audit["warnings"].append(f"Could not time words at {i / 16000:.1f} s. Check this stretch.")
            continue  # only this piece goes without captions
        at = i / 16000
        for item in got:
            for w in (item if isinstance(item, list) else [item]):
                w["start"] += at
                w["end"] += at
            out.append(item)
    return out


def speech_threads():
    """Processor threads for speech-to-text. Four on Windows, where the game needs the rest of the
    gaming PC. Elsewhere one per core this process may use, counting two threads a core as one."""
    if WINDOWS:
        return 4
    try:
        usable = len(os.sched_getaffinity(0))
    except (AttributeError, OSError):
        usable = os.cpu_count() or 4
    return max(4, min(usable, cpu_quota() or usable) // 2)


def cpu_quota():
    """Whole processors a container's limit allows (cgroup v2 cpu.max), or None when unlimited."""
    try:
        with open("/sys/fs/cgroup/cpu.max") as f:
            quota, period = f.read().split()[:2]
        return None if quota == "max" else max(1, int(int(quota) / int(period)))
    except (OSError, ValueError):
        return None


def transcribe(video, audio=None, model_name=None, audit=None, quick=False, names_path=None, language="en"):
    """The words heard, with times. language: My style's, or None to let speech-to-text work it out."""
    from faster_whisper import WhisperModel
    if audio is None:
        audio = decode_audio(video)
    if audio.size == 0:
        return []
    long = audio.size > 16000 * (MAX_CLIP_SECONDS + 1)
    name = model_name or (WHISPER_MODEL if long else CAPTION_MODEL)
    try:
        model = WhisperModel(name, device="cpu", compute_type="int8", cpu_threads=speech_threads(),
                             download_root=MODELS)
    except Exception as e:  # not downloaded and no internet: the faster model still makes captions
        if name == WHISPER_MODEL:
            raise
        if audit is not None:
            audit["warnings"].append("The careful speech model was unavailable. Used the faster model.")
        log(f"  could not load {name} ({e.__class__.__name__}), using {WHISPER_MODEL}")
        model = WhisperModel(WHISPER_MODEL, device="cpu", compute_type="int8", cpu_threads=speech_threads(),
                             download_root=MODELS)
    names = None if long else (caption_names(names_path) if names_path else caption_names())
    hints = {"hotwords": names} if names else {}
    careful = {} if long else {"beam_size": 5}

    def words_from(vad, part=None):
        segments, _ = model.transcribe(audio if part is None else part, language=language, word_timestamps=True,
                                       vad_filter=vad, condition_on_previous_text=False, **careful, **hints)
        out = []
        for s in segments:
            if not long and doubtful(s, hints.get("hotwords") or ""):
                continue
            for w in s.words or []:
                if w.probability >= 0.2:
                    out.append({"start": float(w.start), "end": float(w.end), "raw": w.word.strip(),
                                "p": float(w.probability)})
        return out

    def without_filter(part=None):
        # Without the voice filter it can hear lines the filter swallows ("Did y'all see that?",
        # 2026-11-28), and it can also make things up on quiet audio, so doubtful parts are dropped.
        segments, _ = model.transcribe(audio if part is None else part, language=language, word_timestamps=True,
                                       vad_filter=False, condition_on_previous_text=False, **careful, **hints)
        lines = []
        for s in segments:
            if doubtful(s, hints.get("hotwords") or ""):
                continue
            lines.append([{"start": float(w.start), "end": float(w.end), "raw": w.word.strip(), "p": float(w.probability)}
                          for w in s.words or [] if w.probability >= 0.2])
        return lines

    def words_spread(part=None):
        # Last resort: segment timings only, words spread evenly across each segment.
        segments, _ = model.transcribe(audio if part is None else part, language=language, vad_filter=True,
                                       condition_on_previous_text=False, **careful, **hints)
        out = []
        for s in segments:
            if not long and doubtful(s, names or ""):
                continue
            parts = s.text.split()
            step = (s.end - s.start) / max(len(parts), 1)
            for i, p in enumerate(parts):
                out.append({"start": s.start + i * step, "end": s.start + (i + 1) * step, "raw": p})
        return out

    def recover_piece(part):
        try:
            return words_from(True, part)
        except IndexError:
            return words_spread(part)

    tries = [lambda: words_from(True), lambda: words_from(False), words_spread] if long else [
        lambda: words_from(True), lambda: in_chunks(recover_piece, audio, audit=audit)]
    for attempt in tries:
        try:
            heard = attempt()
            break
        except IndexError as e:
            log(f"  speech-to-text hiccup ({e.__class__.__name__}), trying another way")
    else:
        heard = []
    # Long recordings are scanned once for candidate moments. Recheck only the selected clips.
    if long or quick or not audio.any():
        return heard
    try:
        try:
            other = without_filter()
        except IndexError:
            other = in_chunks(without_filter, audio, audit=audit)
    except (IndexError, RuntimeError) as exc:
        if audit is not None:
            audit["warnings"].append("Second listen failed. Check the full transcript.")
        log(f"  second listen failed ({type(exc).__name__}), keeping the first captions")
        return heard
    if audit is not None:
        audit["other"] = [word for line in other for word in line]
    merged, added = fill_gaps(heard, other)
    if added:
        log(f"  captions: the second listen added {len(added)} missed words")
    return merged


# ---------------------------------------------------------------- trimming slow starts
# The person's first judging note: "we need a better hook at the beginning ... too much time where
# nothing happened", and "some clips there is context with no audio cues ... keep an eye on what
# parts are still relevant". A silent event (a car through barrels) can look no different from quiet
# driving, so the program cannot be trusted with big cuts: only the start is trimmed, never the end,
# and never by more than a few seconds.
STEP = 0.25            # seconds per measurement
TRIM_LEAD = 3.0        # kept before the first thing that happens
TRIM_MIN = 2.0         # a start shorter than this isn't worth cutting
TRIM_MAX_SECONDS = 5.0  # never cut more than this
MIN_LEFT = 10          # and always leave at least this much


def motion_profile(video, window=None):
    """How much the whole picture (game and cam) changes, every STEP seconds; with `window` (start, end),
    measured only there and 0 before it, so the k-th value is still at k * STEP seconds."""
    cap = cv2.VideoCapture(video)
    fps = cap.get(cv2.CAP_PROP_FPS) or 60
    every = max(1, round(fps * STEP))
    out, prev, i, last = [], None, 0, None
    if window:
        skip = int(window[0] / STEP)
        out, i, last = [0.0] * skip, skip * every, window[1] * fps
        cap.set(cv2.CAP_PROP_POS_FRAMES, i)
    while (last is None or i <= last) and cap.grab():
        if i % every == 0:
            ok, fr = cap.retrieve()
            if not ok:
                break
            small = cv2.cvtColor(cv2.resize(fr, (160, 90), interpolation=cv2.INTER_AREA),
                                 cv2.COLOR_BGR2GRAY).astype(np.int16)
            out.append(0.0 if prev is None else float(np.abs(small - prev).mean()))
            prev = small
        i += 1
    cap.release()
    return out


def plan_trim(audio, words, motion, duration, most=TRIM_MAX_SECONDS):
    """(start, end) of the part to keep. The end is always the clip's own end. most: the longest start
    cut, from My style."""
    n = int(np.ceil(duration / STEP))
    if n < 4:
        return 0.0, duration
    active = np.zeros(n, bool)
    for w in words:  # someone talking
        active[max(0, int(w["start"] / STEP)):min(n, int(w["end"] / STEP) + 1)] = True
    win = int(16000 * STEP)
    if audio.size >= win:  # a louder moment: a shot, a shout, a crash
        db = np.array([20 * np.log10(np.sqrt(np.mean(audio[k * win:(k + 1) * win] ** 2)) + 1e-9)
                       if k * win < audio.size else -120.0 for k in range(n)])
        active |= (db > np.median(db) + 6) & (db > -40)
    if len(motion) > 4:  # something happening on screen: clearly more change than usual
        m = np.array(motion[:n] + [0.0] * max(0, n - len(motion)))
        base = float(np.median(m[1:]))
        active |= m > max(2 * base, base + 6)
    if not active.any():
        return 0.0, duration
    start = min(max(0.0, int(np.argmax(active)) * STEP - TRIM_LEAD), most, duration - MIN_LEFT)
    if start < TRIM_MIN:
        return 0.0, duration
    return round(start, 2), duration


CONTEXT_GAP = 1.5         # seconds with nothing said that end the aftermath. Chat about something else
                          # after a reaction came 1.8 s after it (2026-12-22)
CONTEXT_GAP_BEFORE = 2.5  # and that start the lead-up: longer, as the person wants every short to make sense
                          # to a viewer who wasn't there (2026-12-22), and a setup has its pauses. Talk that
                          # ends this close before the clip leads into it too (a setup, then quiet action)
CONTEXT_LEAD = 0.4  # kept before the first word of the lead-up, and after the last of the aftermath
SPAN_MOST = 90.0    # the most a short keeps: "drag it to like 60 seconds or a minute 30" (the person, 2026-12-22).
                    # Talk that never stops could otherwise bring 40 s of lead-up to a 60 s clip (seen 2026-12-22)


def speech_parts(audio):
    """(start, end) seconds where someone talks in 16 kHz sound, by the speech detector speech-to-text uses.
    Not the words' own times: speech-to-text stretches a word over the pause after it ("damn" lasting 2.4 s,
    2026-12-22), so the pauses between sentences vanish from them."""
    from faster_whisper.vad import VadOptions, get_speech_timestamps
    options = VadOptions(min_silence_duration_ms=300, speech_pad_ms=100)
    return [(p["start"] / 16000, p["end"] / 16000) for p in get_speech_timestamps(audio, options)]


def plan_span(audio, speech, motion, duration, clip, most=TRIM_MAX_SECONDS, trim=True):
    """(start, end) of the footage a short keeps (fetch_clip): all of the clip, then the stream before it
    while what is said runs on into the clip or ends just before it (its setup), back to the first
    CONTEXT_GAP_BEFORE with nothing said, and after it while it carries on, up to the first CONTEXT_GAP with
    nothing said, so a quiet stretch never comes along. A loud sound (a laugh, a
    shout) right before or after the talk comes along with it, but never links two stretches of talk: in a
    game, explosions between sentences would carry chat about something else along (found 2026-12-22). With
    nothing running into the clip, its own dull start is trimmed as plan_trim does (`trim`).
    speech: (start, end) of all the talking (speech_parts; the game's voices too), in footage seconds.
    clip: (start, end) of the clip in it."""
    cs, ce = clip
    n = int(np.ceil(duration / STEP))
    talking = np.zeros(n, bool)
    for a, b in speech:
        talking[max(0, int(a / STEP)):min(n, int(np.ceil(b / STEP)))] = True
    loud = np.zeros(n, bool)
    win = int(16000 * STEP)
    if audio.size >= win:  # a laugh, a shout, a crash: louder than the stream usually is
        db = np.array([20 * np.log10(np.sqrt(np.mean(audio[k * win:(k + 1) * win] ** 2)) + 1e-9)
                       if k * win < audio.size else -120.0 for k in range(n)])
        loud = (db > np.median(db) + 6) & (db > -40)
    busy = talking | loud
    gap, gap_before = int(round(CONTEXT_GAP / STEP)), int(round(CONTEXT_GAP_BEFORE / STEP))

    def reach(k, way, stop, gap):
        """From busy step k going `way` (-1 or 1): the last step of talk linked to it by gaps shorter than
        `gap`, then on through a loud sound right after that, never past `stop`."""
        inside = lambda j: 0 <= j < n and (j >= stop if way < 0 else j <= stop)  # noqa: E731
        while inside(k + way) and loud[k + way] and not talking[k]:  # a sound into the talk
            k += way
        last, quiet = k, 0
        j = k + way
        while inside(j):
            if talking[j]:
                last, quiet = j, 0
            else:
                quiet += 1
                if quiet >= gap:
                    break
            j += way
        while inside(last + way) and loud[last + way]:  # a laugh or a shout as it ends
            last += way
        return last

    first_in, last_in = int(cs / STEP), min(n, int(np.ceil(ce / STEP))) - 1
    start, end = cs, ce
    setup = [k for k in range(max(0, first_in - gap_before), min(n, first_in + 1)) if talking[k]]
    opening = [k for k in range(first_in, min(n, first_in + gap_before)) if busy[k]]
    if setup or opening:  # talk running into the clip, or ending just before it
        k = reach(setup[-1] if setup else opening[0], -1, int(max(0.0, cs - FOOTAGE_BEFORE) / STEP), gap_before)
        start = min(cs, max(0.0, cs - FOOTAGE_BEFORE, k * STEP - CONTEXT_LEAD))
    closing = [k for k in range(last_in, max(-1, last_in - gap), -1) if busy[k]]
    if closing:
        k = reach(closing[0], 1, int(min(duration, ce + FOOTAGE_AFTER) / STEP) - 1, gap)
        end = max(ce, min(duration, ce + FOOTAGE_AFTER, (k + 1) * STEP + CONTEXT_LEAD))
    if start < min(cs, end - SPAN_MOST):  # too long: the lead-up gives way, from a sentence's start
        starts = [a for a, _ in speech if end - SPAN_MOST <= a - CONTEXT_LEAD < cs]
        start = min(starts) - CONTEXT_LEAD if starts else cs
    if start >= cs - STEP and trim:  # no lead-up: the clip's own start, trimmed as ever
        start = cs
        inside = [{"start": a - cs, "end": b - cs} for a, b in speech if b > cs]
        cut, _ = plan_trim(audio[int(cs * 16000):int(ce * 16000)], inside, (motion or [])[int(cs / STEP):],
                           ce - cs, most)
        start = cs + cut
    elif start >= cs - STEP:
        start = cs
    return round(start, 3), round(end, 3)


def clean_word(raw):
    # A hyphen inside a word stays ("UH-OH", not "UHOH"); one at either end is the speech model's
    # leftover and goes.
    w = re.sub(r"[^\w'*-]", "", raw.replace("’", "'"))
    w = re.sub(r"-{2,}", "-", w).strip("-")
    return censor(w).upper()


GLUED = {"'ALL", "'S", "'RE", "'VE", "'LL", "'D", "'T", "'M"}


def chunk_words(words, most_words=3, most_letters=13):
    """Groups of up to 3 words, split on pauses and sentence ends, the way CapCut shows them; at most 13
    letters, so a caption stays big (since 2026-12-15: 18 letters drew three words small). My style
    can change both."""
    chunks, cur = [], []
    for w in words:
        text = clean_word(w["raw"])
        if not text:
            continue
        item = dict(w, text=text)
        if cur:
            gap = w["start"] - cur[-1]["end"]
            ended = cur[-1]["raw"].rstrip().endswith((".", "?", "!"))
            cut = (w.get("piece", 0) != cur[-1].get("piece", 0)
                   or w.get("speaker") != cur[-1].get("speaker"))
            hyphen = w["raw"].strip().startswith("-")
            if not (cut or ended or gap > 0.6) and (hyphen or text in GLUED):
                previous = cur.pop()
                text = previous["text"] + ("-" if hyphen else "") + text
                item = dict(previous, text=text, raw=previous["raw"] + w["raw"], end=w["end"])
            chars = sum(len(x["text"]) + 1 for x in cur) + len(text)
            if cur and (len(cur) >= most_words or gap > 0.6 or ended or cut or w["end"] - cur[0]["start"] > 1.8
                        or chars > most_letters):
                chunks.append(cur)
                cur = []
        cur.append(item)
    if cur:
        chunks.append(cur)
    return chunks


def ass_time(t):
    t = max(0.0, t)
    cs = int(round(t * 100))
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def ass_escape(text):
    return text.replace("\\", "").replace("{", "(").replace("}", ")")


def wrap_title(title, width=12):
    """Split a title into at most 3 lines, never dropping a word: long titles get wider lines
    (and are drawn smaller to fit)."""
    words = title.upper().split()
    while True:
        lines, cur = [], ""
        for w in words:
            if cur and len(cur) + 1 + len(w) > width:
                lines.append(cur)
                cur = w
            else:
                cur = f"{cur} {w}".strip()
        if cur:
            lines.append(cur)
        if len(lines) <= 3:
            # Avoid a single short word hanging below a much longer line.
            for i in reversed(range(1, len(lines))):
                left, _, last = lines[i - 1].rpartition(" ")
                right = last + " " + lines[i]
                if left and len(right) < len(lines[i - 1]) and len(left) >= len(lines[i]):
                    lines[i - 1], lines[i] = left, right
            return lines
        width += 2


# ---------------------------------------------------------------- title and name looks
# The person picked these on 2026-12-15 (decisions/2026-12-15-captions-looks-and-zooms.md): titles in Anton with
# a hard coloured shadow, never the same look on every short. Each look comes in three colourways; the
# program picks one per clip, or an edit plan names one. ASS colours are BGR.
DARK = "&H00140F10&"
COLOURWAYS = {
    # name: (pop colour: shadows, tabs, glow; accent: the title's key word and the lit caption word)
    "red-yellow": ("&H003A2BE8&", "&H0000EBF0&"),
    "purple-gold": ("&H00FF4691&", "&H003BD4FF&"),
    "pink-cyan": ("&H00872DFF&", "&H00FFE629&"),
}
TITLE_LOOKS = ("Shadow", "Stack", "Outline", "Slam", "Fill", "Neon")
TITLE_FONT = "Anton"
TITLE_SIZE = 172
TITLE_ROOM = 960     # widest a title line may be, in pixels
TAG_TEXT = "TWITCH.TV/INVISERLIVE"
TAG_SIZE = 54
TAG_H = 68           # the name tab's height; it sits on the seam between cam and game
_title_widths = None


def text_width(text, size):
    """How wide Anton draws `text` at `size`, in pixels: its letters' advances, plus the 2 px spacing.
    libass fits Anton's whole height (tall accents included) into the size, so its letters come out at
    0.575 of their em width (measured on 2026-12-15)."""
    global _title_widths
    if _title_widths is None:
        with open(os.path.join(ASSETS, "title-widths.json"), encoding="utf-8") as f:
            _title_widths = json.load(f)[TITLE_FONT]
    return sum(_title_widths.get(c, 500) for c in text) * size * 0.575 / 1000 + 2 * max(0, len(text) - 1)


def title_lines(title):
    """(lines, size): the title in one to three lines as big as fit the width, split where the lines
    come out most even. A short title stays on one big line, like the look the person picked."""
    import itertools
    words = title.upper().split()
    best = None
    for n, biggest in ((1, 180), (2, 172), (3, 160)):
        if n > len(words):
            break
        options = []
        for cuts in itertools.combinations(range(1, len(words)), n - 1):
            edges = (0,) + cuts + (len(words),)
            lines = [" ".join(words[i:j]) for i, j in zip(edges, edges[1:])]
            widest = max(text_width(line, biggest) for line in lines)
            size = min(biggest, int(biggest * TITLE_ROOM / widest))
            while size > 40 and max(text_width(line, size) for line in lines) > TITLE_ROOM:
                size -= 2  # the letter spacing does not shrink with the size
            options.append((size, -widest, lines))
        size, _, lines = max(options)
        if best is None or size > best[1]:
            best = (lines, size)
        if best[1] >= 150:
            break
    return best


def look_key(info, fallback):
    if info.get("url"):
        return info["url"]
    start = f"{info['from']:.1f}" if "from" in info else info.get("moment", "").partition(" ")[0]
    return f"{info.get('source') or fallback}@{start}"


def pick_look(key, title=None, looks=TITLE_LOOKS, colours=tuple(COLOURWAYS)):
    """A look and colourway for a short, the same every time for the same clip, varied across clips
    (among the looks and colours My style uses). Outline and Neon draw hollow letters, which a long
    title makes hard to read, so those go to short ones; a long title with only those gets Stack."""
    import hashlib
    n = int(hashlib.sha1(str(key).encode("utf-8")).hexdigest(), 16)
    if title and len(title) > 22:
        looks = tuple(look for look in looks if look not in style.HOLLOW) or ("Stack",)
    return looks[n % len(looks)], colours[(n // 7) % len(colours)]


def check_look(look):
    """(look, colourway) from a plan's or the window's choice, refused when it is not one of the picked."""
    style, colours = look
    if style not in TITLE_LOOKS:
        raise ValueError(f"the look is one of: {', '.join(TITLE_LOOKS)}")
    if colours not in COLOURWAYS:
        raise ValueError(f"the colours are one of: {', '.join(COLOURWAYS)}")
    return style, colours


def parse_look(text):
    """(look, colourway) from a .txt's "Look: Slam, purple-gold", or None."""
    parts = [p.strip() for p in str(text or "").split(",")]
    if len(parts) == 2 and parts[0] in TITLE_LOOKS and parts[1] in COLOURWAYS:
        return parts[0], parts[1]
    return None


def look_text(look):
    return f"{look[0]}, {look[1]}"


def title_events(title, look, ev):
    """The title for the short's first seconds, in the given look."""
    style, colours = look
    pop, accent = COLOURWAYS[colours]
    lines, size = title_lines(ass_escape(title))
    pitch = size * 0.66
    last = len(lines) - 1
    end = TITLE_SECONDS
    out_fade = r"\fad(0,120)"
    for i, line in enumerate(lines):
        y = round(TITLE_Y + (i - last / 2) * pitch)
        # The key word, coloured: the title's last word (its punchline).
        head, _, key = line.rpartition(" ") if i == last else (line, "", "")

        def marked(fill=r"\1c"):
            """The line with its key word in the accent colour (hollow looks also fill it in)."""
            return head + (" " if head and key else "") + (r"{%s%s}%s" % (fill, accent, key) if key else "")

        base = r"{\fs%d\q2\pos(540,%d)" % (size, y)
        pop_in = r"\fscx86\fscy86\t(0,120,\fscx100\fscy100)" + out_fade
        if style in ("Shadow", "Stack"):
            if style == "Shadow":
                ev(2, 0, end, "TitleOff", r"{\fs%d\q2\pos(549,%d)\1c%s\3c%s%s}%s" % (size, y + 11, pop, pop, pop_in, line))
            else:
                ev(1, 0, end, "TitleOff", r"{\fs%d\q2\pos(554,%d)\1c%s\3c%s%s}%s" % (size, y + 15, DARK, DARK, pop_in, line))
                ev(2, 0, end, "TitleOff", r"{\fs%d\q2\pos(547,%d)\1c%s\3c%s%s}%s" % (size, y + 7, pop, pop, pop_in, line))
            ev(3, 0, end, "Title", base + pop_in + "}" + marked())
        elif style == "Slam":
            # Each word slams in big and settles with a jolt, one after another, on the stacked shadow.
            words = line.split(" ")
            space = text_width(" ", size)
            widths = [text_width(w, size) for w in words]
            x = 540 - (sum(widths) + space * (len(words) - 1)) / 2
            for j, (w, wd) in enumerate(zip(words, widths)):
                n = sum(len(l.split(" ")) for l in lines[:i]) + j
                at = min(0.12 + 0.2 * n, 1.2)
                cx = round(x + wd / 2)
                x += wd + space
                jolt = (r"\fscx190\fscy190\t(0,90,\fscx100\fscy100)\t(90,140,\frz-4)\t(140,200,\frz0)" + out_fade)
                ink = accent if (i == last and j == len(words) - 1 and (len(words) > 1 or last > 0)) else "&H00FFFFFF&"
                ev(1, at, end, "TitleOff", r"{\fs%d\q2\pos(%d,%d)\1c%s\3c%s%s}%s" % (size, cx + 14, y + 15, DARK, DARK, jolt, w))
                ev(2, at, end, "TitleOff", r"{\fs%d\q2\pos(%d,%d)\1c%s\3c%s%s}%s" % (size, cx + 7, y + 7, pop, pop, jolt, w))
                ev(3, at, end, "Title", r"{\fs%d\q2\pos(%d,%d)\1c%s%s}%s" % (size, cx, y, ink, jolt, w))
        elif style == "Outline":
            # Hollow white letters on a soft dark edge; only the key word is filled.
            ev(2, 0, end, "Hollow", base + r"\bord9\3c%s\alpha&H60&\blur6%s}%s" % (DARK, pop_in, line))
            ev(3, 0, end, "Hollow", base + pop_in + "}" + marked(r"\1a&H00&\1c"))
        elif style == "Fill":
            # Hollow letters that fill with colour, left to right; the key word fills in the accent.
            top, bottom = y - size, y + size
            text = marked()
            ev(2, 0, end, "Hollow", base + r"\bord9\3c%s\alpha&H60&\blur6%s}%s" % (DARK, out_fade, line))
            wipe = r"\clip(0,%d,0,%d)\t(%d,%d,\clip(0,%d,%d,%d))" % (top, bottom, 150 + 250 * i, 950 + 250 * i, top, W, bottom)
            ev(3, 0, end, "Title", base + r"\1c%s\3c&H00FFFFFF&\bord5%s%s}%s" % (pop, wipe, out_fade, text))
            ev(4, 0, end, "Hollow", base + out_fade + "}" + line)
        else:  # Neon: a glowing outline that flickers on like a sign
            text = marked(r"\1a&H00&\1c")
            for on, off in ((0.0, 0.09), (0.16, 0.24), (0.32, end)):
                fade = out_fade if off == end else ""
                ev(1, on, off, "Hollow", base + r"\bord14\3c%s\blur14%s}%s" % (pop, fade, line))
                ev(2, on, off, "Hollow", base + fade + "}" + text)


def tag_events(marks, look, ev, slide_at=None, text=TAG_TEXT):
    """The name on its tab, on the seam between cam and game. It slides in once, when it first shows."""
    kind, colours = look
    pop, _ = COLOURWAYS[colours]
    dark_tab = kind in ("Stack", "Slam", "Neon")
    # The tabs of the picked looks 5c and 5a, wider for a longer name.
    tab_w = max(540 if dark_tab else 460, int(text_width(text, TAG_SIZE)) // 2 * 2 + 80)
    x0 = (W - tab_w) // 2
    for a, b, y in marks:
        top = y - TAG_H // 2
        slide = a == slide_at
        move = (r"\move(%d,%d,%d,%d,0,220)" % (-tab_w - 20, top, x0, top)) if slide else (r"\pos(%d,%d)" % (x0, top))
        tab = DARK if dark_tab else pop
        ev(0, a, b, "Bar", r"{\an7%s\1c%s\p1}m 0 0 l %d 0 %d %d 0 %d{\p0}" % (move, tab, tab_w, tab_w, TAG_H, TAG_H))
        if dark_tab:  # a block of the colour on its left end
            ev(1, a, b, "Bar", r"{\an7%s\1c%s\p1}m 0 0 l 16 0 16 %d 0 %d{\p0}" % (move, pop, TAG_H, TAG_H))
        fade = r"\fad(120,0)" if slide else ""
        text_at = a + 0.18 if slide else a
        ev(2, text_at, b, "Tag", r"{\q2\pos(%d,%d)%s}%s" % (W // 2 + (8 if dark_tab else 0), y, fade, ass_escape(text)))


def build_ass(words, duration, title, big=(), bodies=(), font="Classic", look=None, seam=TAG_Y, tune=None):
    """tune: My style's numbers (style.engine); the built-in style when left out."""
    tune = tune or style.engine()
    look = check_look(look) if look else ("Shadow", "red-yellow")
    family, highlight, ink, shadow, border, depth = CAPTION_FONTS[font]
    if tune["spoken"]:
        highlight = tune["spoken"]
    elif font == "Classic":  # the lit word takes the short's accent colour
        highlight = COLOURWAYS[look[1]][1]
    widths = None
    if font != "Classic":
        with open(os.path.join(ASSETS, "caption-widths.json"), encoding="utf-8") as f:
            widths = json.load(f)[font]
    styles = [
        # name, font, size, primary, outline colour, back colour, outline, shadow, alignment
        ("Cap", family, 128, "&H00FFFFFF", ink, shadow, border, depth, 5),
        ("Title", TITLE_FONT, TITLE_SIZE, "&H00FFFFFF", DARK, "&H00000000", 5, 0, 5),
        ("TitleOff", TITLE_FONT, TITLE_SIZE, DARK, DARK, "&H00000000", 5, 0, 5),
        ("Hollow", TITLE_FONT, TITLE_SIZE, "&HFF000000", "&H00FFFFFF", "&H00000000", 5, 0, 5),
        ("Tag", TITLE_FONT, TAG_SIZE, "&H00FFFFFF", DARK, "&H00000000", 0, 0, 5),
        ("Bar", "Arial", 20, "&H00000060", "&H00000000", "&H00000000", 0, 0, 7),
    ]
    out = [
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {W}", f"PlayResY: {H}",
        "WrapStyle: 0", "ScaledBorderAndShadow: yes", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, "
        "Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding",
    ]
    for n, f_, size, prim, outl, back, o, s, al in styles:
        spacing = 2 if f_ == TITLE_FONT else 1
        out.append(f"Style: {n},{f_},{size},{prim},{prim},{outl},{back},0,0,0,0,100,100,{spacing},0,1,{o},{s},{al},60,60,0,1")
    out += ["", "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"]

    def ev(layer, a, b, style, text):
        out.append(f"Dialogue: {layer},{ass_time(a)},{ass_time(b)},{style},,0,0,0,,{text}")

    end = duration + 1
    tag_from = TITLE_SECONDS if title and title.strip() else 0.0
    # The name follows the seam when the camera grows for a reaction.
    marks, at = [], tag_from
    for a, b in sorted(bodies):
        a, b = max(a, tag_from), min(b, end)
        if b <= a:
            continue
        if a > at:
            marks.append((at, a, seam))
        marks.append((a, b, BODY_CAM_H))
        at = b
    if at < end:
        marks.append((at, end, seam))
    if tune["tag"]:
        tag_events(marks, look, ev, slide_at=marks[0][0] if marks else None, text=tune["tag"])
    if title and title.strip():
        title_events(title, look, ev)

    chunks = chunk_words(words, tune["caption_words"], tune["caption_letters"])
    scale = tune["caption_scale"]
    spans = []  # (from, to, chunk, which word is lit)
    for ci, chunk in enumerate(chunks):
        nxt = chunks[ci + 1][0]["start"] if ci + 1 < len(chunks) else duration
        chunk_end = chunk[-1]["end"]
        if nxt - chunk_end < 0.4:
            chunk_end = nxt
        chunk_end = min(max(chunk_end, chunk[-1]["start"] + 0.3), duration)
        for wi, w in enumerate(chunk):
            spans.append((w["start"], chunk[wi + 1]["start"] if wi + 1 < len(chunk) else chunk_end, chunk, wi))
    # Only one caption on screen at a time: each ends no later than the next one begins. (Speech-to-text
    # times overlap now and then, and the last word's minimum time could run into the next line.)
    for i, (a, b, chunk, wi) in enumerate(spans):
        if i + 1 < len(spans):
            b = min(b, spans[i + 1][0])
        if b - a < 0.02:
            continue
        parts = []
        for wj, other in enumerate(chunk):
            text = ass_escape(other["text"])
            if wj == wi:
                colour = {"Chat": "&H00FFE579&", "Me": "&H005AEAFF&"}.get(other.get("speaker"), highlight)
                peak = 128 if other.get("accent") else 112
                parts.append(r"{\c%s\fscx%d\fscy%d\t(0,120,\fscx100\fscy100)}%s{\c%s\fscx100\fscy100}" %
                             (colour, peak, peak, text, WHITE))
            else:
                parts.append(text)
        size = caption_size(chunk, widths, any(x - 0.1 <= a < y for x, y in big), scale)
        # Accented words need the bundled Latin font even on a PC with no matching system font.
        fallback = r"\fnMontserrat Black" if widths and any(
            c not in widths for word in chunk for c in word["text"]) else ""
        if fallback:
            size = min(size, caption_size(chunk, None, True, scale))
        if any(w.get("accent") for w in chunk):
            size = min(round(154 * scale), int(size * 112 / 128))
        y = 1220 if any(w.get("lift") for w in chunk) else CAPTION_Y
        ev(5, a, b, "Cap", r"{\q2\pos(540,%d)\fs%d%s}" % (y, size, fallback) + " ".join(parts))
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------- rendering

def probe(video):
    p = run([tool("ffprobe"), "-v", "error", "-select_streams", "v:0", "-show_entries",
             "stream=width,height:format=duration", "-of", "json", video])
    j = json.loads(p.stdout)
    s = j["streams"][0]
    return int(s["width"]), int(s["height"]), float(j["format"]["duration"])


def zoom_graph(label, out, width, height, centre, windows, z=None):
    """[label] with hard punch-ins toward centre during the windows [(start, end)], as [out]."""
    z = z or emphasis.ZOOM
    w, h = int(width / z) // 2 * 2, int(height / z) // 2 * 2
    x = int(min(max(centre[0] - w / 2, 0), width - w))
    y = int(min(max(centre[1] - h / 2, 0), height - h))
    return (f"[{label}]split=2[{label}1][{label}2];"
            f"[{label}2]crop={w}:{h}:{x}:{y},scale={width}:{height}:flags=lanczos,setsar=1[{label}z];"
            f"[{label}1][{label}z]overlay=0:0:enable='{during(windows)}'[{out}];")


def gradual_zoom(width, height, centre, windows, z=1.12):
    """Ease into a reaction and back, on a 60 fps clock matching the final output."""
    x, y = centre
    ramps = "+".join(f"max(0,min(1,min((it-{a:.3f})/0.45,({b:.3f}-it)/0.3)))" for a,b in windows)
    return (f"[cam0]fps=60,zoompan=z='1+{z - 1:.2f}*({ramps})':"
            f"x='max(0,min(iw-iw/zoom,{x:.1f}-iw/zoom/2))':"
            f"y='max(0,min(ih-ih/zoom,{y:.1f}-ih/zoom/2))':d=1:s={width}x{height}:fps=60,setsar=1[cam];")


def during(windows):
    """FFmpeg's test for "now is inside one of these windows"."""
    return "+".join(f"between(t,{a:.2f},{b:.2f})" for a, b in windows)


def windows_of(emphasis_list, kind):
    """The (from, to) of the moments of one kind; "game" takes in every "game@x,y" too."""
    return [(a, b) for a, b, k in emphasis_list if k == kind or k.startswith(kind + "@")]


def game_centres(emphasis_list):
    """{(x, y) as parts of the game panel: [(from, to)]} for the punch-ins on the game. A plain "game"
    punches into the middle; "game@0.30,0.65" toward that point (from the left and from the top)."""
    out = {}
    for a, b, k in emphasis_list:
        if k == "game" or k.startswith("game@"):
            x, y = (float(v) for v in k[5:].split(",")) if "@" in k else (0.5, 0.5)
            out.setdefault((min(1.0, max(0.0, x)), min(1.0, max(0.0, y))), []).append((a, b))
    return out


def moment_name(kind):
    return {"body": "whole person", "face": "face"}.get(kind, "game")


def render(src, ass_file, cam, out_file, start=0.0, end=None, level=False, plan=None):
    src, out_file = os.path.abspath(src), os.path.abspath(out_file)  # FFmpeg runs in WORK
    sw, sh, duration = probe(src)
    end = duration if end is None else end
    cut = ["-ss", f"{start:.3f}", "-t", f"{end - start:.3f}"] if (start > 0 or end < duration) else []
    plan = plan or {}
    pieces = plan.get("pieces")  # [(from, to)] in the clip's own seconds, in the order shown
    stressed = plan.get("emphasis") or []  # [(from, to, "face" or "body")] on the short's own timeline
    if pieces:
        inputs = [x for a, b in pieces for x in ("-ss", f"{a:.3f}", "-t", f"{b - a:.3f}", "-i", src)]
    else:
        inputs = cut + ["-i", src]
    several = len(pieces or []) > 1
    source = "[vin]" if several else "[0:v]"
    joined = "".join(f"[{i}:v]" for i in range(len(pieces or []))) + f"concat=n={len(pieces or [])}:v=1:a=0[vin];"
    if cam:
        cx, cy, cw, ch = cam
        camera_height = plan.get("seam", CAM_H)
        game_height = H - camera_height
        if camera_height != CAM_H and plan.get("face"):
            _, fy, _, fh = plan["face"]
            height = int(ch * camera_height / CAM_H) // 2 * 2
            cy = int(min(max(fy + fh / 2 - height / 2, cy), cy + ch - height))
            ch = height
        gh = int(sh * GAME_SRC_ROWS) // 2 * 2
        gw = int(round(gh * W / game_height / 2)) * 2
        face = plan.get("face")
        faces, bodies = windows_of(stressed, "face"), windows_of(stressed, "body")
        game_zooms = sorted(game_centres(stressed).items())
        fx_mid = (face[0] + face[2] / 2) if face else cx + cw / 2
        zoom = ""
        camera = "cam"
        if faces and face:
            fx, fy, fw, fh = face
            centre = ((fx_mid - cx) / cw * W, (fy + fh / 2 - cy) / ch * camera_height)
            camera = "cam0"
            zoom = (gradual_zoom(W, camera_height, centre, faces, plan.get("face_zoom") or 1.12) if plan.get("gradual")
                    else zoom_graph("cam0", "cam", W, camera_height, centre, faces, plan.get("face_zoom")))
        graph = (
            f"{source}split={3 if bodies else 2}[a][b]{'[c]' if bodies else ''};"
            f"[a]crop={cw}:{ch}:{cx}:{cy},scale={W}:{camera_height}:flags=lanczos,unsharp=5:5:0.5,setsar=1[{camera}];"
            f"{zoom}"
            f"[b]crop={gw}:{gh}:{(sw - gw) // 2}:0,scale={W}:{game_height}:flags=lanczos,setsar=1[{'game0' if game_zooms else 'game'}];"
        )
        # Punch-ins on the game, one chain step per point zoomed toward.
        for i, ((x, y), wins) in enumerate(game_zooms):
            last = i == len(game_zooms) - 1
            graph += zoom_graph(f"game{i}", "game" if last else f"game{i + 1}", W, game_height, (x * W, y * game_height), wins,
                                emphasis.GAME_ZOOM)
        if bodies:
            # The whole person bigger: the cam panel grows down over the game, keeping the cam's full
            # height (hands on the head stay in) and centred on the person; the game shows less, smaller.
            bw = min(cw, int(round(ch * W / BODY_CAM_H / 2)) * 2)
            bx = int(min(max(fx_mid - bw / 2, cx), cx + cw - bw))
            game_h = H - BODY_CAM_H
            gw2 = min(gw, int(round(gh * W / game_h / 2)) * 2)
            graph += (
                f"[c]split=2[c1][c2];"
                f"[c1]crop={bw}:{ch}:{bx}:{cy},scale={W}:{BODY_CAM_H}:flags=lanczos,unsharp=5:5:0.5,setsar=1[bcam];"
                f"[c2]crop={gw2}:{gh}:{(sw - gw2) // 2}:0,scale={W}:{game_h}:flags=lanczos,setsar=1[bgame];"
                f"[bcam][bgame]vstack=2[bodyview];"
                f"[cam][game]vstack=2[stack];"
                f"[stack][bodyview]overlay=0:0:enable='{during(bodies)}',"
            )
        else:
            graph += "[cam][game]vstack=2,"
    else:
        # No face found: the whole picture in the middle, a blurred copy behind it.
        graph = (
            f"{source}split=2[a][b];"
            f"[a]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},boxblur=20:2,"
            f"eq=brightness=-0.08,setsar=1[bg];"
            f"[b]scale={W}:-2:flags=lanczos,setsar=1[fg];"
            f"[bg][fg]overlay=0:(H-h)/2,"
        )
    rel_ass = os.path.relpath(ass_file, WORK).replace("\\", "/")
    rel_fonts = os.path.relpath(ASSETS, WORK).replace("\\", "/")
    graph += f"ass={rel_ass}:fontsdir={rel_fonts},format=yuv420p[v]"
    if several:
        graph = joined + graph
    sound = ["-map", "0:a?"]
    if plan.get("audio"):  # the evened sound, already cut and joined the same way as the picture
        sound_index = len(pieces) if pieces else 1
        inputs += ["-f", "f32le", "-ar", str(emphasis.RATE), "-ac", "2", "-i", plan["audio"]]
        sound = ["-map", f"{sound_index}:a", "-af", plan["loudness"]]
    else:
        if several and has_sound(src):  # the pieces' own sound, joined like the picture
            graph = "".join(f"[{i}:a]" for i in range(len(pieces))) + f"concat=n={len(pieces)}:v=0:a=1[aout];" + graph
            sound = ["-map", "[aout]"]
        if level:
            sound += ["-af", LEVEL_AUDIO]
    common = ["-filter_complex", graph, "-map", "[v]"] + sound + [
        "-r", "60", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-movflags", "+faststart"]
    tmp = out_file + ".part.mp4"
    last = None
    for enc in encoders():
        try:
            run([tool("ffmpeg"), "-v", "error", "-y"] + inputs + common + enc + [tmp], cwd=WORK)
            os.replace(tmp, out_file)
            return
        except RuntimeError as e:
            last = e
            if os.path.exists(tmp):
                os.remove(tmp)
    raise last


def has_nvidia():
    """Whether NVENC is worth a try: always on Windows (the gaming PC), elsewhere only with NVIDIA's driver."""
    return WINDOWS or os.path.exists("/dev/nvidiactl")


def encoders():
    """FFmpeg's picture settings to try in turn, for a short or a video: the graphics card first where
    there is one, then the processor."""
    both = [
        ["-c:v", "h264_nvenc", "-preset", "p6", "-tune", "hq", "-rc", "vbr", "-cq", "19", "-b:v", "0",
         "-maxrate", "25M", "-bufsize", "50M", "-profile:v", "high", "-g", "120"],
        ["-c:v", "libx264", "-preset", "medium", "-crf", "18", "-profile:v", "high", "-g", "120"],
    ]
    return both if has_nvidia() else both[1:]


def sound_track(src, start, end):
    """The kept part's sound as (n, 2) samples, or None when the video has none."""
    raw = run([tool("ffmpeg"), "-v", "error", "-ss", f"{start:.3f}", "-t", f"{end - start:.3f}", "-i", src,
               "-vn", "-ac", "2", "-ar", str(emphasis.RATE), "-f", "f32le", "-"]).stdout
    return np.frombuffer(raw, np.float32).reshape(-1, 2) if raw else None


def loudness_of(path):
    """Integrated loudness (LUFS) of a raw sound file."""
    p = run([tool("ffmpeg"), "-hide_banner", "-nostats", "-f", "f32le", "-ar", str(emphasis.RATE), "-ac", "2",
             "-i", path, "-af", "ebur128", "-f", "null", "-"])
    found = re.findall(r"I:\s+(-?[\d.]+) LUFS", p.stderr.decode("utf-8", "replace") if isinstance(p.stderr, bytes) else p.stderr)
    if not found:
        raise RuntimeError("FFmpeg did not report loudness")
    return float(found[-1])


def find_emphasis(src, start, end, words, cam, tune=None):
    """The person's big moments in src between start and end, as [(from, to, strength, kind)] in
    seconds of src. words: timed from start. Nothing without a cam (no face to emphasise). tune: My
    style's numbers, for how many zooms and how often on the game."""
    if not cam:
        return []
    tune = tune or style.engine()
    detector = cv2.FaceDetectorYN.create(camfind.MODEL, "", (480, 270), 0.6, 0.3, 20)
    track = emphasis.cam_track(src, cam, detector, start, end)
    heard = decode_audio(src)[int(start * 16000):int(end * 16000)]
    score, body, talking = emphasis.score_moments(heard, words, track, end - start)
    person = emphasis.find_moments(score, body, talking, end - start, words, **tune["zooms"])
    # The game's own big moments, where the person shows no reaction (that would be theirs to show).
    every = tune["game_every"]
    game = emphasis.game_moments(heard, words, end - start, quiet_face=score < emphasis.SURE, every=every) if every else []
    game = [g for g in game if all(g[1] + 0.5 <= p[0] or p[1] + 0.5 <= g[0] for p in person)]
    return [(a + start, b + start, strength, kind)
            for a, b, strength, kind in sorted(person + game)]


def emphasis_through(moments, pieces):
    """Moments [(from, to, ..., kind)] in seconds of the clip, moved to where they land in the short
    made of pieces (like the words: one in the hook shows there and again later)."""
    out, at = [], 0.0
    for a, b in pieces:
        for m in moments:
            x, y, kind = max(a, m[0]), min(b, m[1]), m[-1]
            if y - x >= 0.3:
                out.append((round(x - a + at, 2), round(y - a + at, 2), kind))
        at += b - a
    return emphasis.join_close(sorted(out))


def sound_plan(even):
    """The evened sound (n, 2) saved for render(), and the gain to YouTube's and TikTok's loudness.
    The caller removes plan["audio"] afterwards."""
    os.makedirs(WORK, exist_ok=True)
    path = os.path.join(WORK, f"sound.{os.getpid()}.{uuid.uuid4().hex[:8]}.f32")
    try:
        even.astype(np.float32, copy=False).tofile(path)
        gain = float(np.clip(emphasis.TARGET_LUFS - loudness_of(path), -20, 20))
    except Exception:
        if os.path.exists(path):
            os.remove(path)
        raise
    return {"audio": path, "loudness": f"volume={gain:.2f}dB,alimiter=limit=0.89:level=false"}


def plan_emphasis(src, start, end, words, cam, face, hook=True, zoom=True, level=True, hook_at=None, tune=None,
                  still=None, hook_from=0.0):
    """Plan the opening, zooms, pauses cut and sound. words: the captions' words, timed from the kept
    part's start. hook_from: the automatic teaser comes from here on (the clip itself, in a short with a
    lead-up from the stream: the clip is where the moment is). tune: My style's numbers. still: (16 kHz sound, motion_profile) of the whole clip, to
    shorten still, quiet stretches when the style asks. Returns the plan render() follows, the captions
    on the short's own timeline, and its length."""
    tune = tune or style.engine()
    length = end - start
    seconds = tune["hook_seconds"]
    try:
        moments = find_emphasis(src, start, end, words, cam, tune) if (zoom or hook) and face else []
    except Exception as exc:
        log(f"  could not look for reactions ({type(exc).__name__})")
        moments = []
    found = [(a - start, b - start, strength, kind) for a, b, strength, kind in moments]
    if hook_at is not None:
        # A manual choice is in source seconds, so it survives putting a trimmed start back.
        at = hook_at - start
        if not 0.5 <= at < length:
            raise ValueError("Choose a moment after the opening and before the end.")
        stop = min(length, at + seconds)
        teaser = (max(0.0, stop - seconds), stop)
        if length + stop - teaser[0] > MAX_CLIP_SECONDS or teaser[0] < 0.5:
            raise ValueError("There isn't room for a teaser on this short.")
    else:
        teaser = (emphasis.pick_hook([m for m in found if m[0] >= hook_from], words, length, seconds)
                  if hook and tune["hook"] else None)
    if teaser and length + teaser[1] - teaser[0] > MAX_CLIP_SECONDS:
        teaser = None  # keep the payoff, even at the length limit
    in_src = [dict(w, start=w["start"] + start, end=w["end"] + start) for w in words]
    keep = [(start, end)]
    if still and tune["tighten"]:
        busy = in_src + [{"start": a, "end": b} for a, b, _, _ in moments]
        pauses = editor.still_stretches(still[0], in_src, still[1], start, end, STEP, busy)
        hook_src = (start + teaser[0], start + teaser[1]) if teaser else None
        keep = [tuple(p) for p in editor.without_pauses(start, end, pauses, hook_src, busy)]
    pieces = ([(start + teaser[0], start + teaser[1])] if teaser else []) + keep
    shown = words_through(in_src, pieces)
    plan = {"pieces": pieces, "emphasis": emphasis_through(moments, pieces) if zoom else [], "face": face,
            "teaser": teaser, "cuts": [(a[1], b[0]) for a, b in zip(keep, keep[1:])],
            "face_zoom": tune["face_zoom"], "gradual": tune["gradual"]}
    plan["moments"] = [(a, kind) for a, _, kind in plan["emphasis"]]
    try:
        samples = sound_track(src, start, end) if level else None
    except RuntimeError as exc:
        log(f"  keeping original sound: {exc}")
        samples = None
    if samples is not None and len(samples):
        even = emphasis.level_audio(samples, words)
        parts = [even] if len(keep) == 1 else [even[int((a - start) * emphasis.RATE):int((b - start) * emphasis.RATE)]
                                               for a, b in keep]
        if teaser:
            parts.insert(0, even[int(teaser[0] * emphasis.RATE):int(teaser[1] * emphasis.RATE)])
        even = np.concatenate(parts)
        at = 0
        for first, after in zip(parts, parts[1:]):
            at += len(first)
            # A short fade either side of each cut avoids a click without shifting captions.
            n = min(len(first), int(FADE * emphasis.RATE), len(after))
            if n:
                ramp = np.linspace(0, 1, n, dtype=np.float32)[:, None]
                even[at - n:at] *= ramp[::-1]
                even[at:at + n] *= ramp
        try:
            plan.update(sound_plan(even))
        except (OSError, RuntimeError) as exc:
            log(f"  keeping original sound: {exc}")
    cut = sum(b - a for a, b in plan["cuts"])
    return plan, shown, length + (teaser[1] - teaser[0] if teaser else 0.0) - cut


GAME_VOICES_KEPT = ("Game voices: NOT left out. This computer could not read the game's subtitles, "
                    "so the captions may have the game's lines in them.")


def without_game_voices(video, words, notes=None, window=None):
    """Captions carry only the person and people in their Discord or game chat (decision 0010).
    Returns (people's words, the game's words). Without a reader, `notes` gets a line for the .txt.
    window: (start, end) seconds of the video the words are from, so only that part is read."""
    if not words:
        return words, []
    try:
        screen = gametext.read_screen_text(video, window=window) if window else gametext.read_screen_text(video)
    except Exception as e:  # without the reader, caption everything and say so
        if WINDOWS:
            log(f"  could not read the game's subtitles ({e.__class__.__name__}): game voices not left out")
            return words, []
        log(f"  WARNING: could not read the game's subtitles ({e.__class__.__name__}: {str(e)[:200]}): "
            "game voices NOT left out of the captions")
        if notes is not None:
            notes.append(GAME_VOICES_KEPT)
        return words, []
    return gametext.drop_game_lines(words, screen)


class SkipClip(Exception):
    """A clip the person doesn't want made into a short."""


def my_style():
    """(revision, values) of the saved style (My style); the built-in one when there is none, or when
    it can't be read (which is logged, and the file is left as it is)."""
    now = style.read(style.path_in(STATE))
    if now["problem"]:
        log("  " + now["problem"])
    return now["revision"], now["values"]


def make_short(src, title=None, info=None, out_dir=None, trim=True, hook=True, zoom=True, level=True, hook_at=None, font=None,
               look=None, quick=False, made_with=None):
    """Make one short from a horizontal video file. Returns the finished file's path. made_with:
    (revision, values) of the style to use, as a remake keeps the one its short was made with;
    the saved style when left out. Choices for this short (font, look, hook...) win over the style."""
    info = info or {}
    revision, values = made_with or my_style()
    tune = style.engine(values)
    font = font or tune["font"]
    # The same clip keeps its look when it is made again; different clips get different looks.
    look = check_look(look) if look else pick_look(look_key(info, os.path.basename(src)), title, tune["looks"], tune["colours"])
    out_dir = out_dir or OUT_DIR
    os.makedirs(out_dir, exist_ok=True)
    os.makedirs(WORK, exist_ok=True)
    width, height, duration = probe(src)
    if height > width:
        raise SkipClip("it's a vertical (portrait) copy. Use the normal wide clip, or paste the clip's link")
    place = footage_of(info)
    if not place and camfind.has_live_captions(src):  # a clip in its footage was checked by itself (fetch_clip)
        raise SkipClip("it has Twitch's subtitles in it")
    audio = decode_audio(src)
    window = None
    if place:
        # More of the stream than the clip: what to keep is decided first, from the sound alone, and the
        # heavy work (the cam, both listens, the game's subtitles) then looks at that part only. On the
        # whole stream it took 2.5 times as long, and the cam was looked for in the minute before the clip.
        cs, ce = place["cs"], place["ce"]
        try:
            speech = speech_parts(audio)
        except Exception as e:
            log(f"  could not find the talking by sound ({e.__class__.__name__}): the clip only, no lead-up or after")
            speech = []
        clip_motion = motion_profile(src, (cs, ce)) if trim else None
        start, end = plan_span(audio, speech, clip_motion, duration, (cs, ce), tune["trim_max"], trim)
        if place["gone"]:  # around the clip there is only a still picture
            start, end = max(start, cs), min(end, ce)
        window = (start, end)
        trimmed = max(0.0, start - cs)
        log(f"  kept: {max(0.0, cs - start):.1f} s of the stream before the clip, {end - ce:.1f} s after it"
            + (f", {trimmed:.1f} s off the clip's start" if trimmed else ""))
    found = camfind.find_cam(src, window=window) if window else camfind.find_cam(src)
    cam = found["crop"]
    log(f"  cam: {'face at %s, crop %s' % (tuple(int(v) for v in found['face']), cam) if cam else 'no face found, blurred-background layout'}")
    # The .txt records the opening that was asked for: a light pass leaves it out only for now.
    wanted_hook = hook
    a = window[0] if window else 0.0
    sound = audio[int(a * 16000):int(window[1] * 16000)] if window else audio
    if quick:
        hook = zoom = level = False
        heard = transcribe(src, sound, model_name=WHISPER_MODEL, quick=True, language=tune["language"])
    else:
        heard = transcribe(src, sound, language=tune["language"])
    if a:
        heard = [dict(w, start=w["start"] + a, end=w["end"] + a) for w in heard]
    notes = []
    words, game_words = (without_game_voices(src, heard, notes, window=window) if window
                         else without_game_voices(src, heard, notes))
    log(f"  captions: {len(words)} words" + (f", {len(game_words)} of the game's left out" if game_words else ""))
    # The game talking still counts as something happening, so the trim looks at everything heard.
    motion = (motion_profile(src, window) if window else motion_profile(src)) if trim else None
    if not place:
        start, end = plan_trim(audio, heard, motion, duration, tune["trim_max"]) if trim else (0.0, duration)
        trimmed = start
        if start > 0 or end < duration:
            log(f"  trimmed: {start:.1f} s off the start, {max(0.0, duration - end):.1f} s off the end")
    # Captions follow the cut: times from the start of the short, words outside it dropped.
    kept = [dict(w, start=w["start"] - start, end=min(w["end"], end) - start)
            for w in words if w["end"] > start + 0.05 and w["start"] < end - 0.05]
    for w in kept:
        w["start"] = max(0.0, w["start"])
    try:
        plan, shown, total = plan_emphasis(src, start, end, kept, cam, found.get("face"),
                                            hook, zoom, level, hook_at, tune, (audio, motion) if trim else None,
                                            max(0.0, place["cs"] - start) if place else 0.0)
        if plan["teaser"]:
            log(f"  hook: {plan['teaser'][0]:.1f}-{plan['teaser'][1]:.1f} s shown first")
        if plan["emphasis"]:
            log(f"  big moments: {', '.join(f'{t:.1f} s ({k})' for t, k in plan['moments'])}")
    except Exception as e:  # a plain short is better than none
        if hook_at is not None:
            raise  # never replace a short if its requested opening could not be made
        log(f"  could not plan the hook, zooms or sound ({e.__class__.__name__}: {e}): made plain")
        plan, shown, total = None, kept, end - start
    stem = os.path.basename(src).split(".")[0]
    # This name goes inside FFmpeg's filter text, so nothing from the video's own name may be in it.
    ass_file = os.path.join(WORK, f"captions.{os.getpid()}.{uuid.uuid4().hex[:8]}.ass")
    words = kept

    if title:
        base = safe_name(title)
    elif info.get("source"):
        # A dropped file: its own name, and where in it the moment is.
        src_stem = os.path.splitext(os.path.basename(info["source"]))[0]
        at = f" at {int(info['from'] // 60)}m{int(info['from'] % 60):02d}s" if "from" in info else ""
        base = safe_name(f"{src_stem}{at}")
    else:
        game = info.get("game") or "clip"
        when = info.get("date") or dt.date.today().isoformat()
        base = safe_name(f"{game} {when} {stem[:12]}")
    out_file = unique_path(out_dir, base, ".mp4")

    said = " ".join(censor(w["raw"]) for w in words).strip()
    tags = " ".join(["#" + re.sub(r"[^a-z0-9]", "", (info.get("game") or "").lower())] if info.get("game") else [])
    lines = [
        f"Title: {title}" if title else "Title: none yet. The clip had no name of its own, so the short has no title card.",
        f"Game: {info.get('game', 'not known')}",
    ]
    if info.get("url"):
        lines.append(f"Twitch clip: {info['url']}")
    if info.get("curator"):
        lines.append(f"Clipped by: {info['curator']} on {info.get('date', '')}")
    if info.get("source"):
        lines.append(f"Source file: {info['source']}")
    if "from" in info:
        lines.append(f"Moment: {info['from']:.1f} s to {info['to']:.1f} s")
    if place:
        lines.append(f"Footage: {footage_text(place, (start, end))}")
    cut = [f"{trimmed:.1f} s off the start" if trimmed > 0 else "",
           f"{duration - end:.1f} s off the end" if end < duration and not place else ""]
    cut = " and ".join(c for c in cut if c)
    if not trim:
        lines.append("Trimmed: off (the whole clip is kept).")
    else:
        lines.append(f"Trimmed: {cut} (nothing said, no loud sound, little moving there). "
                     "The app can put it back." if cut else "Trimmed: nothing.")
    cuts = (plan or {}).get("cuts") or []
    if cuts:
        lines.append(f"Shortened: {len(cuts)} still, quiet stretch{'es' if len(cuts) > 1 else ''} "
                     f"({sum(b - a for a, b in cuts):.1f} s) in the middle.")
    if quick:
        lines.append("Preview: Lightweight first pass. A full cut will be offered after the stream.")
    if game_words:
        lines.append(f"Game voices left out of the captions: {len(game_words)} words")
    lines += notes
    opening = f"{hook_at:.3f}" if hook_at is not None else ("auto" if wanted_hook else "off")
    intro = total - (end - start) + sum(b - a for a, b in cuts)
    lines += [f"Caption font: {font}", f"Look: {look_text(look)}", f"Opening: {opening}",
              f"Timeline: {start:.3f} {intro:.3f}"]
    if cuts:
        lines.append("Cuts: " + ", ".join(f"{a:.3f}-{b:.3f}" for a, b in cuts))
    lines.append(f"My style: {style.snapshot(revision, values)}")
    if plan and plan["teaser"]:
        a, b = plan["pieces"][0]
        lines.append(f"Hook: Opens with {a:.1f}–{b:.1f} s of the source, then plays from the start.")
    if plan and plan["emphasis"]:
        lines.append("Big moments shown bigger: " + ", ".join(
            f"{t:.1f} s ({moment_name(k)})" for t, k in plan["moments"]))
    if plan and plan.get("audio"):
        lines.append("Sound: talking evened out, set to the loudness YouTube and TikTok play at.")
    lines += [f"Said in it: {said or '(no speech found)'}", "",
              "Caption to paste:", f"{title or ''} {tags} #twitch #gaming".strip()]
    # The .txt goes in first, so the app never sees the short without its clip link.
    txt_file = os.path.splitext(out_file)[0] + ".txt"
    try:
        stressed = plan["emphasis"] if plan else []
        with open(ass_file, "w", encoding="utf-8") as f:
            f.write(build_ass(shown, total, title, [(a, b) for a, b, _ in stressed],
                              windows_of(stressed, "body"), font, look, tune=tune))
        with open(txt_file, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
        try:
            render(src, ass_file, cam, out_file, start, end, plan=plan)
        except Exception:
            os.remove(txt_file)
            raise
    finally:
        for path in (ass_file, (plan or {}).get("audio")):
            if path:
                try:
                    os.remove(path)
                except OSError:
                    pass
    if quick:
        try:
            compare.enqueue(out_file)
        except (ValueError, OSError) as exc:
            log(f"  Could not queue the full offline edit ({type(exc).__name__}). Use Try another cut.")
    return out_file


# ---------------------------------------------------------------- watching

def load_seen():
    try:
        with open(SEEN, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save_seen(seen):
    os.makedirs(STATE, exist_ok=True)
    tmp = f"{SEEN}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(seen, f, indent=1)
    os.replace(tmp, SEEN)


def mark_seen(slug, entry):
    """Record one clip, re-reading the list first so the watcher and the app don't undo each other."""
    seen = load_seen()
    seen[slug] = entry
    save_seen(seen)


def load_elsewhere():
    """{clip key: when it was heard of} for clips the other side has a short of; the watcher leaves them be."""
    try:
        with open(ELSEWHERE, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def making(entry=None):
    """What the server is making now, for its status; nothing on the PC."""
    if not SERVER:
        return
    path = os.path.join(STATE, "making.json")
    if entry:
        with open(path + ".tmp", "w", encoding="utf-8") as f:
            json.dump(entry, f)
        os.replace(path + ".tmp", path)
    else:
        try:
            os.remove(path)
        except OSError:
            pass


def alive(pid):
    """Off Windows: whether another check is running as this process id. A killed check leaves its lock,
    and the id can come round again for this run or another program."""
    if pid <= 0 or pid == os.getpid():
        return False
    try:
        with open(f"/proc/{pid}/cmdline", "rb") as f:
            return b"shorts.py" in f.read()
    except OSError:
        return False


def checking(lock=None):
    """True while a check of Twitch (the watcher's or Check now) is running."""
    try:
        with open(lock or LOCK) as f:
            pid = int(f.read().strip() or 0)
        if not WINDOWS:
            return alive(pid)
        h = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)
        if h:
            code = ctypes.c_ulong()
            ctypes.windll.kernel32.GetExitCodeProcess(h, ctypes.byref(code))
            ctypes.windll.kernel32.CloseHandle(h)
            return code.value == 259  # STILL_ACTIVE
    except (ValueError, OSError):
        pass
    return False


def take_lock():
    os.makedirs(STATE, exist_ok=True)
    if checking():
        return False
    with open(LOCK, "w") as f:
        f.write(str(os.getpid()))
    return True


def clear_old_work(hours=24):
    """Stretches of a stream (about 100 MB each) left by a short that was cut off, a day or more ago."""
    for name in os.listdir(WORK) if os.path.isdir(WORK) else []:
        path = os.path.join(WORK, name)
        if re.search(r"\.(?:stream|held)\.\d+\.", name):
            try:
                if time.time() - os.path.getmtime(path) > hours * 3600:
                    os.remove(path)
            except OSError:
                pass


def last_check(text):
    """One plain line about the last check, which the app shows."""
    os.makedirs(STATE, exist_ok=True)
    tmp = os.path.join(STATE, f"last.{os.getpid()}.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"at": dt.datetime.now().isoformat(timespec="seconds"), "text": text}, f)
    os.replace(tmp, os.path.join(STATE, "last.json"))


def watch_once(days=7, quiet=False, ask=False):
    """One check. `quiet`: the every-minute checks while live write to the log only when there is a
    clip to make, so the app's list of what happened isn't filled with "nothing new". `ask` (Check now):
    when the server makes new shorts, it is asked to check now and its new shorts are waited for."""
    if not take_lock():
        if not quiet:
            log("another check is still running; skipped")
        return
    try:
        clear_old_work()
        if not SERVER:
            import serverlink
            if serverlink.on_server(quiet, ask) == "server":
                if match_priority_to_stream() == "offline":
                    try:
                        compare.recover(sys.modules[__name__])
                    except (OSError, ValueError) as exc:
                        log(f"  Offline comparison unavailable ({type(exc).__name__}).")
                return
        stream = match_priority_to_stream()
        if stream != "offline" and not quiet:
            why = "live on Twitch" if stream == "live" else "could not ask Twitch whether you're live"
            log(f"{why}: working at lowest priority")
        if stream == "offline":
            try:
                compare.recover(sys.modules[__name__])
            except (OSError, ValueError) as exc:
                log(f"  Offline comparison unavailable ({type(exc).__name__}). Continuing the Twitch check.")
        if SERVER:
            import server
            why = server.waiting_for_pc(server.Place())
            if why:
                if not quiet:
                    log(why)
                last_check(why)
                return
        clips = recent_clips(days)

        def wanted(c, seen):
            if c["slug"] in load_elsewhere():
                return False
            e = seen.get(c["slug"])
            if e is None:
                return True
            if e.get("making"):  # the app is making it; if that was over 30 minutes ago, it died
                return dt.datetime.now() - dt.datetime.fromisoformat(e["at"]) > dt.timedelta(minutes=30)
            if not e.get("failed") or e.get("tries", 0) >= MAX_TRIES:
                return False
            try:
                return dt.datetime.now() - dt.datetime.fromisoformat(e["at"]) >= RETRY_AFTER
            except (KeyError, ValueError):
                return True

        todo = [c for c in clips if wanted(c, load_seen())]
        # A clip made a moment ago waits for the stream after it to be on Twitch (FOOTAGE_WAIT).
        fresh = [c for c in todo if 0 <= time.time() - (c.get("ts") or 0) < FOOTAGE_WAIT]  # not by a slow clock
        todo = [c for c in todo if c not in fresh]
        if todo or not quiet:
            log(f"{len(clips)} clips in the last {days} days, {len(todo)} to make"
                + (f", {len(fresh)} made just now that wait for the stream after them" if fresh else ""))
        while_live = " (you were live: lowest priority)" if stream == "live" else ""
        if not todo:
            last_check(("a new clip waits a minute for the stream after it" if fresh else "no new clips")
                       + (" (you're live: checking every minute)" if stream == "live" else ""))
            return bool(fresh)
        made = skipped = failed = 0
        titles = collections.Counter(c["title"].strip() for c in clips)
        try:
            stream_title = last_stream_title()
        except Exception:
            stream_title = ""
        for c in todo:
            now = match_priority_to_stream()
            if now == "live" and stream == "offline":
                log("you went live: carrying on at lowest priority")
            stream = now
            # Read the list again: the app may have made this clip meanwhile.
            seen = load_seen()
            if not wanted(c, seen):
                continue
            entry = seen.get(c["slug"], {})
            if SERVER:
                import server
                free, enough = server.memory()
                if not enough:
                    why = server.memory_refusal(free)
                    log(f"  {why}")
                    last_check(why)
                    return
            try:
                details = clip_details(c["slug"])
                info = {
                    "url": c["url"],
                    "game": (details.get("game") or {}).get("name") or "",
                    "curator": (details.get("curator") or {}).get("login") or "",
                    "date": (details.get("createdAt") or "")[:10],
                }
                title = c["title"] if clip_is_named(c["title"], titles, stream_title) else None
                log(f"making: {c['title']!r} ({c['slug']})")
                making({"key": c["slug"], "title": c["title"], "since": dt.datetime.now().isoformat(timespec="seconds")})
                src, place = fetch_clip(c["slug"], details)
                if place:
                    info["footage"] = footage_text(place)
                try:
                    light = not SERVER and compare.light(STATE, now)
                    out = make_short(src, title, info, **({"quick": True} if light else {}))
                finally:
                    os.remove(src)
                mark_seen(c["slug"], {"done": out, "at": dt.datetime.now().isoformat(timespec="seconds")})
                log(f"  ready: {out}")
                made += 1
            except SkipClip as e:
                skipped += 1
                mark_seen(c["slug"], {"skipped": str(e), "at": dt.datetime.now().isoformat(timespec="seconds")})
                log(f"  skipped: {e}")
            except Exception as e:
                failed += 1
                tries = entry.get("tries", 0) + 1
                mark_seen(c["slug"], {"failed": str(e)[:500], "tries": tries,
                                      "at": dt.datetime.now().isoformat(timespec="seconds")})
                log(f"  failed (try {tries} of {MAX_TRIES}): {e}")
                log(traceback.format_exc().strip().splitlines()[-1])
        parts = [f"{made} new short{'' if made == 1 else 's'}"]
        parts += [f"{skipped} skipped (Twitch's subtitles)"] if skipped else []
        parts += [f"{failed} failed"] if failed else []
        last_check(", ".join(parts) + while_live)
        return bool(fresh)
    finally:
        making()
        try:
            os.remove(LOCK)
        except OSError:
            pass


def switched_off():
    """True when the app's watcher switch is off (its scheduled task disabled). The minute checks
    stop then, the same as the 15-minute ones."""
    try:
        p = subprocess.run(["schtasks", "/query", "/tn", TASK, "/fo", "csv", "/nh"], capture_output=True,
                           text=True, creationflags=NO_WINDOW)
    except OSError:
        return False
    return p.returncode == 0 and '"Disabled"' in p.stdout


def videos_from_now_on():
    """At the watcher's start, also while live: which streams get a video by themselves (videos.begin)."""
    if SERVER:
        return
    try:
        import videos
        videos.begin()
    except Exception as e:  # the shorts never wait on it
        log(f"the streams' videos could not be looked at: {e}")


def videos_after_stream():
    """Offline, with the new shorts made: the video of a stream that ended (videos.after_stream). "live" when
    the person went live meanwhile, so the minute checks start again."""
    if SERVER:
        return None
    try:
        import videos
        return videos.after_stream()
    except Exception as e:  # the shorts never wait on it
        log(f"the stream's video could not be looked at: {e}")
        return None


def watch(days=7, sleep=time.sleep):
    """What the scheduled run does every 15 minutes: one check, then, while live, another every
    minute until the stream ends, so a clip made on stream is a short within a few minutes. Only one
    of these runs at a time (the task starts no second copy while one is running). A clip made in the last
    minute of a stream was too new for the last check: up to two more follow, a minute apart, for it."""
    first, failed, more = True, False, 2
    videos_from_now_on()
    while True:
        waits = False
        try:
            waits = watch_once(days, quiet=not first)
            failed = False
        except Exception as e:
            log(f"check failed: {e}")
            failed = True
        try:
            live = is_live()
        except Exception:
            live = False  # can't tell: the next scheduled run, at most 15 minutes away, tries again
        if not live and not (waits and more):
            if videos_after_stream() != "live":
                return not failed
            live = True
        if switched_off():
            log("watcher switched off: no more checks every minute")
            return not failed
        if not live:
            more -= 1
        elif first:
            log("live: checking for new clips every minute until the stream ends")
        first = False
        sleep(LIVE_EVERY)


def cut_segment(video, start, end):
    """A frame-exact copy of part of a long video, to work on like a clip."""
    os.makedirs(WORK, exist_ok=True)
    stem = re.sub(r"[^\w-]", "_", os.path.splitext(os.path.basename(video))[0])[:40]
    out = os.path.join(WORK, f"{stem}-{int(start)}-{int(end)}.{os.getpid()}.mp4")
    run([tool("ffmpeg"), "-v", "error", "-y", "-ss", f"{start:.3f}", "-t", f"{end - start:.3f}", "-i", video,
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "14", "-c:a", "aac", "-b:a", "192k", out])
    return out


def make_one(target, title=None, out_dir=None, trim=True, start=None, end=None, footage=None, alone=False, **extras):
    """footage: a remade short's Footage line, to make it from the same stretch of the stream; alone: make
    it from the clip by itself, as a short made before shorts had footage was."""
    out_dir = out_dir or OUT_DIR
    if start is not None or end is not None:
        # A moment from a long video, picked by hand or by an agent: cut it out, make it as it is.
        video = os.path.abspath(target)
        _, _, duration = probe(video)
        s, e = max(0.0, start or 0.0), min(duration, end if end is not None else duration)
        if e - s < 3 or e - s > MAX_CLIP_SECONDS:
            raise RuntimeError(f"a moment must be 3 s to {MAX_CLIP_SECONDS} s long (asked for {e - s:.1f} s)")
        piece = cut_segment(video, s, e)
        try:
            return make_short(piece, title, {"source": video, "from": s, "to": e}, out_dir, trim=False, **extras)
        finally:
            os.remove(piece)
    slug = clip_slug(target)
    if slug or re.match(r"https?://|(www\.)?[\w.-]+\.(tv|com)/", target, re.I):
        if not slug:
            raise RuntimeError("only Twitch clip links can be made into shorts")
        details = clip_details(slug)
        if not details:
            raise RuntimeError("Twitch has no clip at that link")
        target = f"https://clips.twitch.tv/{slug}"
        info = {"url": target, "game": (details.get("game") or {}).get("name") or "",
                "curator": (details.get("curator") or {}).get("login") or "",
                "date": (details.get("createdAt") or "")[:10]}
        # Into the real folder: mark the clip first, so the watcher doesn't start the same clip meanwhile
        # or make it again later. A failure is marked as one, so the watcher retries it.
        real = os.path.normcase(os.path.abspath(out_dir)) == os.path.normcase(os.path.abspath(OUT_DIR))
        now = lambda: dt.datetime.now().isoformat(timespec="seconds")  # noqa: E731
        had = load_seen().get(slug) or {}
        if real:
            mark_seen(slug, {"making": True, "at": now(), "by": "make"})
        before = {"footage": footage}
        try:
            src, place = fetch_clip(slug, details, footage_of(before), alone, footage_kept(before), shows_around(before))
            if place:
                info["footage"] = footage_text(place)
            try:
                out = make_short(src, title, info, out_dir, trim, **extras)
            finally:
                os.remove(src)
        except SkipClip as e:
            if real:
                mark_seen(slug, {"skipped": str(e), "at": now(), "by": "make"})
            raise
        except Exception as e:
            if real:  # a remake that failed leaves the short there was, and no reason for the watcher to make another
                mark_seen(slug, had if had.get("done") else {"failed": str(e)[:500], "tries": 0, "at": now(), "by": "make"})
            raise
        if real:
            mark_seen(slug, {"done": out, "at": now(), "by": "make"})
        return out
    return make_short(os.path.abspath(target), title, {"source": os.path.abspath(target)}, out_dir, trim, **extras)


# ---------------------------------------------------------------- re-editing: new versions of a judged short
# The person judges a short and sends it for changes; an agent reads the scores and the note and
# writes two edit plans in two styles, and this makes each version from its plan, in the same look
# (decisions/2026-11-29-judging-rounds-ab-versions-and-finished). Version 1 is the first short; a
# re-edit makes "<name> v2 A" and "<name> v2 B", and so on, until the person presses Finished.
# A plan, in seconds of the clip the short was made from (`shorts.py source` gives that clip):
#   keep    [[start, end], ...]  the parts to keep, in order: a later start, a cut end, dead parts cut out
#   hook    [start, end]         at most 4 s shown first, before the clip: the best moment as a teaser
#   title   "..."                the big text for the first 3 s; "" for none; left out: the short's own
#   words   [{start, end, text}] the captions, when they needed fixing (`shorts.py words` gives the
#                                program's own); left out: heard again
#   level_audio  true            even out the voices (a loud mic, a quiet friend); on unless false
#   emphasis [{start, end, kind}] the person's big reactions, shown bigger: kind "body" (arms up, hands
#                                on the head, waving: the cam grows to show the whole person bigger) or
#                                "face" (a big laugh, a shocked face, a shout: a punch-in on the face);
#                                0.5 to 6 s each; left out: the program finds them; false: none
#   changes ["...", ...]         one plain sentence for each change, shown to the person
#   style   "Teaser first"       which of STYLES this version is, so the app can count which style wins
HOOK_MAX = 4.0
PIECE_MIN = 0.5
FINAL_MIN = 5.0
# The editing styles an A/B pair is made in, two different ones a pair. The app counts which wins.
STYLES = {
    "Teaser first": "opens on the best moment for 1.5-3 s, then plays from the build-up",
    "Straight in": "no teaser: starts right where the action starts",
    "Tight": "every pause and dead stretch cut out, quick jump cuts",
    "Full story": "keeps the build-up and context; only dead air at the start and end goes",
}
FADE = 0.02  # seconds of sound faded at each join, so a cut never clicks
# Quiet voices up, loud ones down, then the whole short to the loudness YouTube and TikTok play at.
LEVEL_AUDIO = "dynaudnorm=f=200:g=11:p=0.9:m=8,loudnorm=I=-14:TP=-1.5:LRA=11"


def short_files(target, folder=None):
    """(video, its .txt) for a short given by name or path."""
    folder = folder or OUT_DIR
    path = target if os.path.isabs(target) else os.path.join(folder, target)
    txt = os.path.splitext(path)[0] + ".txt"
    if not os.path.isfile(path) or not os.path.isfile(txt):
        raise RuntimeError(f"no short called {os.path.basename(target)!r} with its .txt in {folder}")
    return path, txt


def source_of(info, out=None):
    """The clip or moment a short was made from, as a file in WORK (the caller removes it). info's
    Footage line says so when only the clip was left of its stream."""
    slug = clip_slug(info.get("url", ""))
    if slug:
        place, kept = footage_of(info), footage_kept(info)
        src, got = fetch_clip(slug, place=place, alone=not place, kept=kept)
        if got and got.get("gone"):  # what is made from it knows, and says so
            info["footage"] = footage_text(got, kept)
    elif info.get("source") and os.path.isfile(info["source"]):
        m = re.match(r"([\d.]+) s to ([\d.]+) s", info.get("moment", ""))
        if m:
            src = cut_segment(info["source"], float(m.group(1)), float(m.group(2)))
        else:  # a whole short video
            os.makedirs(WORK, exist_ok=True)
            src = os.path.join(WORK, f"source.{os.getpid()}.{uuid.uuid4().hex[:6]}{os.path.splitext(info['source'])[1]}")
            shutil.copyfile(info["source"], src)
    else:
        raise RuntimeError("this short has no Twitch link or source file left to make it from")
    if out:
        os.replace(src, out)
        return out
    return src


def plan_pieces(plan, duration, whole=None):
    """The parts of the clip in the order they are shown: the hook, then what is kept. Checked, so a
    plan that would make something broken is refused before anything is made. whole: what a plan with
    no `keep` keeps; for a short from the stream around its clip, what the first cut kept."""
    def piece(p, what):
        try:
            a, b = float(p[0]), float(p[1])
        except (TypeError, ValueError, IndexError, KeyError):
            raise ValueError(f"{what} must be [start, end] in seconds")
        a, b = max(0.0, a), min(duration, b)
        if b - a < PIECE_MIN:
            raise ValueError(f"{what} is too short or outside the clip ({p[0]}-{p[1]} s of {duration:.1f} s)")
        return [round(a, 3), round(b, 3)]
    keep = [piece(p, "a kept part") for p in (plan.get("keep") or [list(whole or (0, duration))])]
    for x, y in zip(keep, keep[1:]):
        if y[0] < x[1] - 0.01:
            raise ValueError("the kept parts must be in order and must not overlap")
    pieces = keep
    if plan.get("hook"):
        hook = piece(plan["hook"], "the hook")
        if hook[1] - hook[0] > HOOK_MAX + 0.01:
            raise ValueError(f"the hook is at most {HOOK_MAX:.0f} s")
        pieces = [hook] + keep
    total = sum(b - a for a, b in pieces)
    if total < FINAL_MIN or total > MAX_CLIP_SECONDS:
        raise ValueError(f"the new version would be {total:.1f} s; it must be {FINAL_MIN:.0f} s to {MAX_CLIP_SECONDS} s")
    return pieces


def words_through(words, pieces):
    """Caption words moved to where their part lands in the new version. A word in the hook shows there
    and again later in the clip; a word in a cut part is gone."""
    out, at = [], 0.0
    for i, (a, b) in enumerate(pieces):
        for w in words:
            if w["end"] > a + 0.05 and w["start"] < b - 0.05:
                out.append(dict(w, start=max(a, w["start"]) - a + at, end=min(b, w["end"]) - a + at, piece=i))
        at += b - a
    return sorted(out, key=lambda w: w["start"])


def has_sound(video):
    p = run([tool("ffprobe"), "-v", "error", "-select_streams", "a", "-show_entries", "stream=index",
             "-of", "csv=p=0", video])
    return bool(p.stdout.strip())


def join_pieces(src, pieces):
    """The parts of the clip, one after another, as one video in WORK, in its own size and frame rate."""
    os.makedirs(WORK, exist_ok=True)
    out = os.path.join(WORK, f"joined.{os.getpid()}.{uuid.uuid4().hex[:6]}.mp4")
    sound = has_sound(src)
    graph, ins = [], []
    for i, (a, b) in enumerate(pieces):
        graph.append(f"[0:v]trim={a:.3f}:{b:.3f},setpts=PTS-STARTPTS[v{i}]")
        ins.append(f"[v{i}]")
        if sound:
            fade_out = max(0.0, b - a - FADE)
            graph.append(f"[0:a]atrim={a:.3f}:{b:.3f},asetpts=PTS-STARTPTS,"
                         f"afade=t=in:d={FADE},afade=t=out:st={fade_out:.3f}:d={FADE}[a{i}]")
            ins.append(f"[a{i}]")
    graph.append("".join(ins) + f"concat=n={len(pieces)}:v=1:a={1 if sound else 0}[v]" + ("[a]" if sound else ""))
    run([tool("ffmpeg"), "-v", "error", "-y", "-i", src, "-filter_complex", ";".join(graph), "-map", "[v]"]
        + (["-map", "[a]", "-c:a", "aac", "-b:a", "256k"] if sound else [])
        + ["-c:v", "libx264", "-preset", "veryfast", "-crf", "14", out])
    return out


def plan_words(plan):
    words = []
    for w in plan.get("words") or []:
        text = str(w.get("text", w.get("raw", ""))).strip()
        if text:
            word = {"start": float(w["start"]), "end": float(w["end"]), "raw": text}
            if w.get("speaker") in ("Me", "Chat"):
                word["speaker"] = w["speaker"]
            for flag in ("accent", "lift"):
                if w.get(flag) is True:
                    word[flag] = True
            words.append(word)
    return words


def caption_words(src, language="en", window=None):
    """The words the program captions: everything heard, less what the game says (decision 0010).
    window: (start, end) seconds of src, so a long stretch of stream is heard only where it is used."""
    if not window:
        return without_game_voices(src, transcribe(src, language=language))[0]
    a, b = window
    heard = transcribe(src, decode_audio(src)[int(a * 16000):int(b * 16000)], language=language)
    heard = [dict(w, start=w["start"] + a, end=w["end"] + a) for w in heard]
    return without_game_voices(src, heard, window=window)[0]


def write_words(video, out_path):
    """For an agent fixing captions: the program's own caption words, with times, as JSON."""
    words = caption_words(video, style.engine(my_style()[1])["language"])
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump([{"start": round(w["start"], 2), "end": round(w["end"], 2), "text": w["raw"]} for w in words],
                  f, indent=1, ensure_ascii=False)
    return out_path


def plan_title(plan, info):
    if "title" not in plan:
        return info.get("title") or None
    title = str(plan["title"] or "").strip()
    if len(title) > 60:
        raise ValueError("the big text is at most 60 letters, so it reads on a phone")
    return title or None


def version_caption(info, title):
    """The caption it was made from, with the new version's big text at the front in place of the old one."""
    caption = info.get("caption") or "#twitch #gaming"
    old = info.get("title") or ""
    if old and caption.startswith(old):
        caption = caption[len(old):].strip()
    return f"{title} {caption}".strip() if title else caption


VERSION_TAIL = re.compile(r"( v\d+( [AB])?)?( \(final\))?( \(\d+\))?$")


def base_name(name):
    """A short's name without its version, A/B label or number: "GTA v2 A (2).mp4" -> "GTA"."""
    return VERSION_TAIL.sub("", os.path.splitext(os.path.basename(name))[0]) or "short"


def version_of(info):
    """(version number, "A"/"B"/"") from what a short's .txt says. The first short is version 1."""
    m = re.match(r"(\d+)\s*([AB]?)", info.get("version", ""))
    return (int(m.group(1)), m.group(2)) if m else (1, "")


# ---------------------------------------------------------------- clip IDs

# Every short has a number, "C-142", to give an agent: "work on C-142". It is given the first time the
# window lists the short, oldest clip first, and stays with the clip through every remake (one per
# short_key). A number is never given twice, even after its short is gone.
ID_PREFIX = "C-"
OTHER_VERSIONS = "other versions"  # where the window keeps versions that lost an A/B pick or were replaced


def short_key(name, info):
    """One key per clip or moment, which stays the same when the short is remade."""
    slug = clip_slug(info.get("url", ""))
    if slug:
        return slug
    if info.get("source"):
        return "file:" + os.path.normcase(info["source"]) + ("@" + info["moment"] if info.get("moment") else "")
    return os.path.splitext(name)[0]


def ids_path():
    return os.path.join(STATE, "ids.json")


def load_ids(path=None):
    """{"next": n, "ids": {short key: number}}; None when the file is there but can't be read, so that
    nothing is numbered again over it."""
    try:
        with open(path or ids_path(), encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return {"next": 1, "ids": {}}
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or not isinstance(data.get("ids"), dict):
        return None
    return data


def give_ids(keys, path=None):
    """Numbers for these short keys, oldest first: {key: "C-142"}. Keys without one get the next
    numbers and are saved. {} when the saved numbers can't be read."""
    path = path or ids_path()
    data = load_ids(path)
    if data is None:
        return {}
    ids = data["ids"]
    nxt = max([int(data.get("next") or 1)] + [n + 1 for n in ids.values()])
    new = [k for k in dict.fromkeys(keys) if k not in ids]
    for k in new:
        ids[k] = nxt
        nxt += 1
    if new:
        data["next"] = nxt
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = f"{path}.{os.getpid()}.tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=1, ensure_ascii=False)
            os.replace(tmp, path)
        except OSError:  # held for a moment (the backup reading it, say): the next look saves them
            for k in new:
                del ids[k]
            try:
                os.remove(tmp)
            except OSError:
                pass
    return {k: f"{ID_PREFIX}{ids[k]}" for k in keys if k in ids}


def id_number(text):
    """142 from "C-142", "c142", "#142" or "142"; None if it isn't one."""
    m = re.fullmatch(r"\s*(?:c\s*-?\s*|#)?(\d+)\s*", text or "", re.I)
    return int(m.group(1)) if m else None


def find_id(text, out_dir=None, path=None):
    """The short with this ID: {"id", "key", "url", "source", "files"}, its versions' videos newest first,
    from the shorts folder and its other-versions and set-aside folders. None if no short has it.
    A trial folder (app.py --out) keeps its own numbers beside its shorts, and those are used for it."""
    out_dir = out_dir or OUT_DIR
    if path is None and os.path.isfile(os.path.join(out_dir, "ids.json")):
        path = os.path.join(out_dir, "ids.json")
    n = id_number(text)
    data = load_ids(path)
    if n is None or not data:
        return None
    key = next((k for k, v in data["ids"].items() if v == n), None)
    if key is None:
        return None
    found, info_of = [], {}
    for folder in (out_dir, os.path.join(out_dir, OTHER_VERSIONS), os.path.join(out_dir, ASIDE)):
        try:
            names = os.listdir(folder)
        except OSError:
            continue
        for name in names:
            if not name.lower().endswith(".mp4") or name.endswith(".part.mp4"):
                continue
            info = read_txt(os.path.join(folder, os.path.splitext(name)[0] + ".txt"))
            if short_key(name, info) == key:
                path_ = os.path.join(folder, name)
                found.append((version_of(info), os.path.getmtime(path_), path_))
                info_of[path_] = info
    found.sort(reverse=True)
    newest = info_of[found[0][2]] if found else {}
    return {"id": f"{ID_PREFIX}{n}", "key": key, "url": newest.get("url", ""), "source": newest.get("source", ""),
            "files": [f[2] for f in found]}


EMPHASIS_LONGEST = 6.0


def plan_emphasis_list(plan, duration=None):
    """The plan's big moments as [(start, end, kind)] in seconds of the clip; None when the plan leaves
    them to the program; [] for none."""
    given = plan.get("emphasis")
    if given is None or given is True:
        return None
    if given is False:
        return []
    if not isinstance(given, list):
        raise ValueError("emphasis is a list of {start, end, kind}, or false for none")
    out = []
    for m in given:
        try:
            a, b, kind = ((m["start"], m["end"], m.get("kind", "face")) if isinstance(m, dict) else (m[0], m[1], m[2]))
            a, b = float(a), float(b)
            at = m.get("at") if isinstance(m, dict) else None
            if kind == "game" and at is not None:
                x, y = float(at[0]), float(at[1])
                if not (0 <= x <= 1 and 0 <= y <= 1):
                    raise ValueError
                kind = f"game@{x:.2f},{y:.2f}"
        except (TypeError, ValueError, IndexError, KeyError):
            raise ValueError("each big moment is {start, end, kind} in seconds (a game one may add at: [x, y], 0 to 1)")
        if kind not in ("face", "body", "game") and not kind.startswith("game@"):
            raise ValueError('a big moment\'s kind is "face" (punch in), "body" (the whole person bigger) '
                             'or "game" (punch in on the game)')
        if duration is not None:
            a, b = max(0.0, a), min(duration, b)
        if not 0.5 <= b - a <= EMPHASIS_LONGEST + 0.01:
            raise ValueError(f"a big moment is 0.5 s to {EMPHASIS_LONGEST:.0f} s long ({m})")
        out.append((round(a, 3), round(b, 3), kind))
    return sorted(out)


def plan_look(plan, info, key=""):
    """The version's look: the plan's choice ("look" and "colours"), else the short's own, else one
    picked for the clip from the looks its style uses. A plan may change only the colours, or only the look."""
    title = plan_title(plan, info)
    tune = style.engine(style.of_short(info)[1])
    picked = pick_look(look_key(info, key), title, tune["looks"], tune["colours"])
    own = parse_look(info.get("look")) or picked
    if title and len(title) > 22 and own[0] in ("Outline", "Neon"):
        own = picked[0], own[1]
    kind = str(plan.get("look") or own[0]).strip().capitalize()
    colours = str(plan.get("colours") or own[1]).strip().lower()
    return check_look((kind, colours))


def check_plan(plan, info, version, label):
    if version < 2:
        raise ValueError("a re-edit is version 2 or later (the first short is version 1)")
    if label not in ("", "A", "B"):
        raise ValueError("the label is A, B or nothing")
    edit_style = str(plan.get("style") or "").strip()
    if edit_style and edit_style not in STYLES:
        raise ValueError(f"the style is one of: {', '.join(STYLES)}")
    plan_title(plan, info)
    plan_emphasis_list(plan)
    plan_look(plan, info)
    if plan.get("profile") and plan["profile"] not in editor.PROFILES:
        raise ValueError("Unknown edit profile")
    if plan.get("caption_font") and plan["caption_font"] not in CAPTION_FONTS:
        raise ValueError("Unknown caption font")


def make_version(src, plan, info, made_from, version, label="", out_dir=None):
    """A new version of a judged short: `src` is the clip it was made from, `plan` the edit plan, `info`
    what its .txt says, `made_from` its file name. Saved beside it as "<name> v<version> <label>.mp4";
    nothing else is moved or changed. Returns the new file's path."""
    out_dir = out_dir or OUT_DIR
    os.makedirs(out_dir, exist_ok=True)
    check_plan(plan, info, version, label)
    width, height, duration = probe(src)
    if height > width:
        raise SkipClip("it's a vertical (portrait) copy")
    # Stream around a clip was let in only after the clip itself showed no Twitch subtitles.
    if not footage_of(info) and camfind.has_live_captions(src):
        raise SkipClip("it has Twitch's subtitles in it")
    # Without `keep`, a version of a short from the stream keeps what the first cut kept, not all of it.
    pieces = plan_pieces(plan, duration, footage_whole(info))
    place = footage_of(info)
    if place and place["gone"] and any(a < place["cs"] - 0.5 or b > place["ce"] + 0.5 for a, b in pieces):
        raise ValueError(f"The stream around this clip is gone from Twitch or muted now. Only {place['cs']:.1f}-"
                         f"{place['ce']:.1f} s of the source is left and the rest is a still picture with no sound, "
                         "so `keep` and `hook` must be inside that.")
    title = plan_title(plan, info)
    # A new version keeps the style its short was made with; the plan's own choices win over it.
    revision, values = style.of_short(info)
    tune = style.engine(values)
    font = plan.get("caption_font") or caption_font(info)
    chosen = plan_look(plan, info, made_from)
    # From the stream around a clip: the cam where this version's parts are, not a minute before them.
    shown_part = (min(a for a, _ in pieces), max(b for _, b in pieces)) if footage_of(info) else None
    found = camfind.find_cam(src, window=shown_part) if shown_part else camfind.find_cam(src)
    cam, face = found["crop"], found.get("face")
    log(f"  cam: {'crop %s' % (cam,) if cam else 'no face found, blurred-background layout'}")
    if plan.get("words") is not None:
        words = plan_words(plan)
    else:
        words = (caption_words(src, tune["language"], window=shown_part) if shown_part
                 else caption_words(src, tune["language"]))
    shown = words_through(words, pieces)
    total = sum(b - a for a, b in pieces)
    log(f"  captions: version {version}{label} of {len(pieces)} part{'s' if len(pieces) != 1 else ''}, "
        f"{total:.1f} s, {len(shown)} words")
    # A plan can specify the reactions or leave them to the detector.
    moments = plan_emphasis_list(plan, duration)
    if moments is None:
        try:
            a0, b0 = shown_part or (0.0, duration)
            near = [dict(w, start=w["start"] - a0, end=w["end"] - a0) for w in words if a0 <= w["start"] < b0]
            moments = [(a, b, kind) for a, b, _, kind in find_emphasis(src, a0, b0, near, cam, tune)] if face else []
        except Exception as e:  # a version without them is better than none
            log(f"  could not look for big moments ({e.__class__.__name__}: {e})")
            moments = []
    stressed = emphasis_through(moments, pieces) if cam and face else []
    if stressed:
        log("  big moments: " + ", ".join(f"{a:.1f}-{b:.1f} s ({k})" for a, b, k in stressed))
    joined = join_pieces(src, pieces)
    ass_file = os.path.join(WORK, f"captions.{os.getpid()}.{uuid.uuid4().hex[:8]}.ass")
    look = {"emphasis": stressed, "face": face, "face_zoom": tune["face_zoom"], "gradual": tune["gradual"]}
    profile = plan.get("profile")
    if profile == "Gameplay" and face:
        look["seam"] = 480
    if profile in ("Storytime", "Cinematic"):
        look.update(gradual=True, face_zoom=1.12)
    level = plan.get("level_audio", True) is not False
    try:
        if level:
            try:  # ride the talking (a loud mic down, a quiet friend up); FFmpeg's evener if that fails
                samples = sound_track(joined, 0.0, total)
                if samples is not None and len(samples):
                    look.update(sound_plan(emphasis.level_audio(samples, shown)))
            except Exception as e:
                log(f"  could not even out the talking by itself ({e.__class__.__name__}): evened as a whole")
        with open(ass_file, "w", encoding="utf-8") as f:
            seam = {"seam": look["seam"]} if "seam" in look else {}
            f.write(build_ass(shown, total, title, [(a, b) for a, b, _ in stressed],
                              windows_of(stressed, "body"), font, chosen, tune=tune, **seam))
        out_file = unique_path(out_dir, f"{base_name(made_from)} v{version}{' ' + label if label else ''}", ".mp4")
        changes = [str(c).strip().rstrip(".") for c in plan.get("changes") or [] if str(c).strip()]
        said = " ".join(censor(w["raw"]) for w in shown).strip()
        kept = pieces[1:] if plan.get("hook") else pieces
        lines = [
            f"Title: {title}" if title else "Title: none yet. This version has no big text.",
            f"Game: {info.get('game') or 'not known'}",
        ]
        if info.get("url"):
            lines.append(f"Twitch clip: {info['url']}")
        if info.get("clipped_by"):
            lines.append(f"Clipped by: {info['clipped_by']} on {info.get('date', '')}")
        if info.get("source"):
            lines.append(f"Source file: {info['source']}")
        if info.get("moment"):
            lines.append(f"Moment: {info['moment']}")
        place = footage_of(info)
        if place:  # the next version is made from the same stretch of the stream
            # with what this version keeps, so its own re-edit starts from it as from a first cut
            lines.append(f"Footage: {footage_text(place, (min(a for a, _ in kept), max(b for _, b in kept)))}")
        lines += [
            "Trimmed: off (this version keeps the parts its edit plan chose).",
            f"Version: {version} {label}".rstrip(), f"Caption font: {font}", f"Look: {look_text(chosen)}",
        ]
        if profile:
            lines.append(f"Edit profile: {profile}")
        if plan.get("style"):
            lines.append(f"Style: {plan['style']}")
        lines += [
            f"Made from: {os.path.basename(made_from)} on {dt.date.today().isoformat()}",
            "Changes: " + ("; ".join(changes) if changes else "none listed"),
            "Kept: " + ", ".join(f"{a:.1f}-{b:.1f} s" for a, b in kept)
            + (f"; hook {pieces[0][0]:.1f}-{pieces[0][1]:.1f} s first" if plan.get("hook") else ""),
            f"My style: {style.snapshot(revision, values)}",
        ]
        if stressed:
            lines.append("Big moments shown bigger: " + ", ".join(
                f"{a:.1f} s ({moment_name(k)})" for a, _, k in stressed))
        lines += [
            f"Said in it: {said or '(no speech found)'}", "",
            "Caption to paste:", version_caption(info, title),
        ]
        txt_file = os.path.splitext(out_file)[0] + ".txt"
        with open(txt_file, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
        try:
            render(joined, ass_file, cam, out_file, level=level, plan=look)
        except Exception:
            os.remove(txt_file)
            raise
    finally:
        for path in (joined, ass_file, look.get("audio")):
            if not path:
                continue
            try:
                os.remove(path)
            except OSError:
                pass
    return out_file


def make_version_of(target, plan_path, version, label="", out_dir=None):
    """`shorts.py reedit`: the short's .txt says where its clip is; the plan says what to change."""
    out_dir = out_dir or OUT_DIR
    path, txt = short_files(target, out_dir)
    info = read_txt(txt)
    with open(plan_path, encoding="utf-8") as f:
        plan = json.load(f)
    plan_pieces(plan, MAX_CLIP_SECONDS, footage_whole(info))  # a plan with a mistake in it is refused before any download
    check_plan(plan, info, version, label)
    src = source_of(info)
    try:
        return make_version(src, plan, info, os.path.basename(path), version, label, out_dir)
    finally:
        try:
            os.remove(src)
        except OSError:
            pass


def write_transcript(video, out_path):
    """For picking moments in a long video: what was said, with times, and the loudest moments."""
    audio = decode_audio(video)
    words = transcribe(video, audio, language=style.engine(my_style()[1])["language"])
    lines, cur, cur_start = [], [], None
    for w in words:
        if cur and (w["start"] - cur[-1]["end"] > 1.2 or len(cur) >= 14):
            lines.append(f"[{cur_start:8.1f}] {' '.join(x['raw'] for x in cur)}")
            cur = []
        if not cur:
            cur_start = w["start"]
        cur.append(w)
    if cur:
        lines.append(f"[{cur_start:8.1f}] {' '.join(x['raw'] for x in cur)}")
    win = 16000
    db = [20 * np.log10(np.sqrt(np.mean(audio[k:k + win] ** 2)) + 1e-9) for k in range(0, audio.size - win, win)]
    loud = sorted(range(len(db)), key=lambda k: db[k], reverse=True)[:40]
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(f"# {os.path.basename(video)}: {probe(video)[2]:.0f} s. Times are seconds from the start.\n\n")
        f.write("## Said\n" + "\n".join(lines) + "\n\n## Loudest seconds\n")
        f.write(", ".join(f"{k}s" for k in sorted(loud)) + "\n")
    return out_path


def main():
    # Started by the scheduled task with pythonw there is no console; send output nowhere.
    if sys.stdout is None or sys.stderr is None:
        sys.stdout = sys.stderr = open(os.devnull, "w", encoding="utf-8")
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    import warnings
    warnings.filterwarnings("ignore")  # library notices would only clutter the app's progress line
    lower_priority()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    w = sub.add_parser("watch")
    w.add_argument("--days", type=int, default=7, choices=[1, 7, 30])
    w.add_argument("--once", action="store_true", help="one check, even while live (the app's Check now)")
    m = sub.add_parser("make")
    m.add_argument("target", help="a Twitch clip link or a video file")
    m.add_argument("--title")
    m.add_argument("--out", default=OUT_DIR)
    m.add_argument("--caption-font", choices=CAPTION_FONTS, help="the caption font; My style's if left out")
    m.add_argument("--my-style", help='the style to make it in, as a short\'s "My style:" line keeps it; the saved style if left out')
    m.add_argument("--offline-only", action="store_true", help="refuse while live (a preview of My style)")
    m.add_argument("--look", help='the title look and colours, as "Slam, purple-gold"; picked for the clip if left out')
    m.add_argument("--no-trim", action="store_true", help="keep the whole clip")
    where = m.add_mutually_exclusive_group()
    where.add_argument("--footage", help='a remade short\'s "Footage:" line: make it from that same stretch of the stream')
    where.add_argument("--clip-only", action="store_true", help="make it from the Twitch clip alone, not the stream around it")
    opening = m.add_mutually_exclusive_group()
    opening.add_argument("--hook-at", type=float, help="start a teaser here in the source, in seconds")
    opening.add_argument("--no-hook", action="store_true", help="don't show the strongest moment first")
    m.add_argument("--no-zoom", action="store_true", help="no punch-ins")
    m.add_argument("--no-level", action="store_true", help="leave the sound as recorded")
    m.add_argument("--start", type=float, help="seconds: make the moment from here in a long video")
    m.add_argument("--end", type=float, help="seconds: ...to here")
    t = sub.add_parser("transcript")
    t.add_argument("video")
    t.add_argument("out")
    f = sub.add_parser("reedit")
    f.add_argument("short", help="the judged short's file name in the shorts folder, or its path")
    f.add_argument("--plan", required=True, help="the edit plan, a .json file")
    f.add_argument("--version", type=int, required=True, help="the new version's number: 2 for the first re-edit")
    f.add_argument("--label", default="", choices=["", "A", "B"], help="A or B for one of an A/B pair")
    f.add_argument("--out", default=OUT_DIR, help="the shorts folder the short is in; the new version goes there too")
    so = sub.add_parser("source")
    so.add_argument("short")
    so.add_argument("out")
    so.add_argument("--out-dir", default=OUT_DIR, help="the shorts folder the short is in")
    ci = sub.add_parser("id", help="find a short by its ID, such as C-142, as the window shows it")
    ci.add_argument("id")
    ci.add_argument("--out-dir", default=OUT_DIR, help="the shorts folder")
    wd = sub.add_parser("words")
    wd.add_argument("video")
    wd.add_argument("out")
    trial = sub.add_parser("compare")
    trial.add_argument("path")
    trial.add_argument("ident")
    trial.add_argument("--request")
    trial.add_argument("--trial", action="store_true")
    sub.add_parser("style", help="show or change My style: style show | set <setting> <value> | reset | undo",
                   add_help=False)
    if sys.argv[1:2] == ["style"]:
        sys.exit(style.cli(sys.argv[2:], style.path_in(STATE)))
    sub.add_parser("server", help="the Clips server: server serve | update | selftest | line", add_help=False)
    if sys.argv[1:2] == ["server"]:
        import server
        sys.exit(server.cli(sys.argv[2:]))
    sub.add_parser("video", help="a stream's best moments as one video: video list | make <broadcast> --out <folder>",
                   add_help=False)
    if sys.argv[1:2] == ["video"]:
        import videos
        sys.exit(videos.cli(sys.argv[2:]))
    a = ap.parse_args()
    if a.cmd == "watch":
        if a.once:
            try:
                watch_once(a.days, ask=True)
            except Exception as e:
                log(f"check failed: {e}")
                sys.exit(1)
        elif not watch(a.days):
            sys.exit(1)
    elif a.cmd == "compare":
        from pathlib import Path
        try:
            compare.run(sys.modules[__name__], Path(a.path), a.ident, a.request, a.trial)
        except Exception as exc:
            log(f"  failed: {exc}")
            sys.exit(1)
    elif a.cmd == "transcript":
        log(f"transcript of {a.video}")
        log(f"  ready: {write_transcript(a.video, a.out)}")
    elif a.cmd == "source":
        _, txt = short_files(a.short, a.out_dir)
        print(source_of(read_txt(txt), os.path.abspath(a.out)))
    elif a.cmd == "id":
        found = find_id(a.id, a.out_dir)
        if not found:
            print(f"No short has the ID {a.id}. The window gives each short its ID when it lists it.", file=sys.stderr)
            sys.exit(2)
        print(f"{found['id']}: {found['url'] or found['source'] or found['key']}")
        for f in found["files"] or ["(no video of it is left in the shorts folder)"]:
            print(f)
    elif a.cmd == "words":
        print(write_words(a.video, a.out))
    elif a.cmd == "reedit":
        log(f"making version {a.version}{a.label}: {a.short}")
        try:
            out = make_version_of(a.short, a.plan, a.version, a.label, a.out)
        except SkipClip as e:
            log(f"  skipped: {e}")
            sys.exit(3)
        except Exception as e:
            log(f"  failed: {e}")
            sys.exit(1)
        log(f"  ready: {out}")
    else:
        stream = "offline"
        if os.path.abspath(a.out) == os.path.abspath(OUT_DIR) or a.offline_only:  # trial folders do not check Twitch
            stream = match_priority_to_stream()
        if a.offline_only and stream != "offline":
            log("  failed: Try again when Twitch confirms you are offline.")
            sys.exit(1)
        log(f"making one: {a.target}")
        try:
            off = {k: False for k in ("hook", "zoom", "level") if getattr(a, f"no_{k}")}
            if compare.light(STATE, stream) and a.hook_at is None and not off:
                off["quick"] = True
            if a.hook_at is not None:
                off["hook_at"] = a.hook_at
            if a.my_style is not None:
                off["made_with"] = style.of_short({"my_style": a.my_style})
            out = make_one(a.target, a.title, a.out, not a.no_trim, a.start, a.end, a.footage, a.clip_only,
                           font=a.caption_font, look=parse_look(a.look), **off)
        except SkipClip as e:
            log(f"  skipped: {e}")
            sys.exit(3)
        except Exception as e:
            log(f"  failed: {e}")
            sys.exit(1)
        log(f"  ready: {out}")


if __name__ == "__main__":
    main()
