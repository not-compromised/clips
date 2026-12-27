"""What the window's Videos tab shows and does (decisions/2026-12-25-videos-of-a-streams-best-moments.md):
the videos made of whole streams, their judging, what to paste on YouTube, and the streams Twitch still has.
app.Api takes these in; videos.py makes the videos. Nothing is posted from here."""
import datetime as dt
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse

import locks
import shorts
import videos

ROWS = ["Moments", "Pacing", "Sound", "Overall"]  # a video has no framing, captions or big text to score
JUDGING = None  # where the videos' judging is kept; None: video-judging.json in the state folder
TITLE_MOST = 100  # letters YouTube takes in a title
SAID_WHY = ("Not while live", "You went live", "Twitch stopped answering", "That broadcast is still",
            "Twitch has no saved broadcast", "No moment worth", "There isn't enough room", "Another video is",
            "Twitch gave none of", "Twitch has muted every moment", "The list of moments", "That video's moments", "Choose at least one moment")
GONE = {"ok": False, "gone": True, "error": "That video isn't in the folder any more."}

TROUBLE_DAYS = 3  # how long the tab says that a stream's video didn't work by itself

_lock = threading.Lock()


def judging_path():
    return JUDGING or os.path.join(shorts.STATE, "video-judging.json")


def load_judging():
    try:
        with open(judging_path(), encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except FileNotFoundError:
        return {}


def judging_alone():
    """Held from reading the judging to writing it, so two windows never write over each other's."""
    return locks.only_one(os.path.join(shorts.STATE, "video-judging.lock"))


def save_judging(data):
    path = judging_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1, ensure_ascii=False)
    os.replace(tmp, path)


def in_folder(where):
    """The video of each broadcast in a folder, its newest version: {broadcast: (version, name, info, stat)}."""
    out = {}
    for name in os.listdir(where) if os.path.isdir(where) else []:
        path = os.path.join(where, name)
        if not name.lower().endswith(".mp4") or name.endswith(".part.mp4"):
            continue
        try:
            st = os.stat(path)
        except OSError:
            continue
        info = videos.read_about(path)
        key = info["video"] if info["video"].isdigit() else "file:" + name
        if key not in out or (info["version"], st.st_mtime_ns) > (out[key][0], out[key][3].st_mtime_ns):
            out[key] = (info["version"], name, info, st)
    return out


def put_away_older(where, busy):
    """Versions with a newer one beside them go to "other versions": the one before a remake, when the player held
    it or the window was closed before it was moved."""
    newest = in_folder(where)
    for name in os.listdir(where) if os.path.isdir(where) else []:
        if name.lower().endswith(".mp4") and not name.endswith(".part.mp4"):
            info = videos.read_about(os.path.join(where, name))
            now = newest.get(info["video"])
            if now and info["version"] < now[0] and not busy("video:" + info["video"]):
                move(name, where, os.path.join(where, shorts.OTHER_VERSIONS), tries=1)


def paste(info):
    """The title and description to start from on YouTube, which takes no < or >."""
    def plain(text):
        return " ".join(text.replace("<", "").replace(">", "").split())
    title = plain(info["title"])[:TITLE_MOST].strip()
    game = plain(info["game"])
    try:
        day = dt.date.fromisoformat(info["date"])
        when = f" from {day:%B} {day.day}, {day.year}"
    except ValueError:
        when = ""
    game = "" if game in ("", "not known") else f"{game} "
    return title, f"The best moments of my {game}stream{when}.\n\nLive on Twitch: https://www.twitch.tv/{shorts.CHANNEL}"


def moments_of(path):
    """Every moment looked at for a video, in the order they happened, as the window lists them: where it is in
    the stream, whether it is in the video and where there, how long it is shown, and why it was looked at."""
    try:
        return listed(videos.read_moments(path))
    except (AttributeError, IndexError, KeyError, TypeError, ValueError):  # changed by hand: the video still shows
        return []


def listed(data):
    kept = data.get("kept") or []
    at, starts = videos.TEASER if data.get("teaser") else 0.0, []
    for k in kept:
        starts.append(at)
        at += videos.shown(k)
    out = []
    for m in data.get("candidates") or []:
        if not m["parts"]:
            continue
        inside = next((i for i, k in enumerate(kept) if videos.is_in(m, [k])), None)
        play = None
        if inside is not None:  # what is shown of its joined moment before it
            play = starts[inside] + sum(max(0.0, min(b, m["start"]) - a) for a, b in kept[inside]["parts"] if a < m["start"])
        out.append({"start": m["start"], "stream": videos.clock(m["start"]), "seconds": round(videos.shown(m), 1),
                    "clips": len(m["clips"]), "in": inside is not None, "at": None if play is None else round(play, 2),
                    "score": m["score"]})
    return out


def move(name, src, dst, tries=10):
    """A video with its .txt and list of moments into another folder, never onto anything there. The player may
    hold the video for a moment."""
    stem = os.path.splitext(name)[0]
    if os.path.basename(name) != name or not os.path.isfile(os.path.join(src, name)):
        return dict(GONE)
    os.makedirs(dst, exist_ok=True)
    free, n = stem, 2
    while shorts.name_taken(dst, free + ".mp4"):
        free, n = f"{stem} ({n})", n + 1
    moved = []
    try:
        for ext in (".mp4", ".txt", ".moments.json"):  # the video first: it is the one a player may still hold
            for left in reversed(range(tries)) if os.path.isfile(os.path.join(src, stem + ext)) else ():
                try:
                    os.rename(os.path.join(src, stem + ext), os.path.join(dst, free + ext))
                    moved.append(ext)
                    break
                except OSError:
                    if not left:
                        raise
                    time.sleep(0.3)
    except OSError:
        for ext in moved:
            os.rename(os.path.join(dst, free + ext), os.path.join(src, stem + ext))
        return {"ok": False, "error": "The video is still in use. Stop it and try again."}
    return {"ok": True, "name": free + ".mp4"}


class VideoTab:
    """The part of app.Api the Videos tab calls. _start, _busy and thumbs come from there."""

    def _trial(self):
        return False

    def _thumb(self, path, name, stamp):
        return None, None

    def _port(self):
        return 0

    def _shorts(self):
        return []

    def video_count(self):
        """For the tab itself, with every refresh: how many wait to be judged, and the newest one."""
        try:
            found = in_folder(videos.folder())
        except OSError:  # the shorts come in the same answer, and never wait for a videos folder
            found = {}
        try:
            judged = load_judging()
        except (OSError, ValueError):
            judged = {}
        newest = max(found.items(), key=lambda kv: kv[1][3].st_mtime_ns, default=None)
        return {"todo": sum(not self._entry(judged, k, v[0]).get("finished") for k, v in found.items()),
                "newest": {"key": newest[0], "name": newest[1][1], "title": newest[1][2]["title"]} if newest else None}

    @staticmethod
    def _entry(judged, key, version):
        """The judging of the version on screen; a newer version starts blank and the older one's stays."""
        return ((judged.get(key) or {}).get("versions") or {}).get(str(version)) or {}

    def videos(self):
        """Everything the tab shows but the streams Twitch has (saved_streams)."""
        where = videos.folder()
        problem = ""
        with _lock:  # two refreshes at once took a version's files apart
            put_away_older(where, self._busy)
        try:
            judged = load_judging()
        except (OSError, ValueError):
            judged, problem = {}, "The videos' scores can't be read, so nothing is saved over them. Ask an agent in T3 to look at video-judging.json."
        items = []
        for key, (version, name, info, st) in in_folder(where).items():
            path = os.path.join(where, name)
            said, mine = judged.get(key) or {}, self._entry(judged, key, version)
            thumb, seconds = self._thumb(path, name, st.st_mtime_ns)
            title, text = paste(info)
            items.append({
                "key": key, "name": name, "path": os.path.abspath(path), "version": version, "info": info,
                "file": f"http://127.0.0.1:{self._port()}/videos/" + urllib.parse.quote(name) + f"?v={st.st_mtime_ns}",
                "thumb": thumb, "seconds": seconds, "size": st.st_size, "moments": moments_of(path),
                "made": dt.datetime.fromtimestamp(st.st_mtime).isoformat(timespec="seconds"),
                "scores": mine.get("scores") or {}, "note": mine.get("note", ""), "finished": bool(mine.get("finished")),
                "posted": (said.get("posted") or {}).get(str(version)), "title": said.get("title", title),
                "text": said.get("text", text)})
        items.sort(key=lambda i: (i["info"]["date"], i["made"]), reverse=True)
        kept = videos.records()
        making = kept.get("making") if videos.being_made() else None
        if kept.get("unreadable") and not problem:
            problem = ("The list of which streams have their video can't be read, so no video is made by itself. "
                       "Ask an agent in T3 to look at videos.json.")
        aside = os.path.join(where, shorts.ASIDE)
        put_away = [{"name": v[1], "title": v[2]["title"], "date": v[2]["date"]} for v in in_folder(aside).values()]
        since = (dt.datetime.now() - dt.timedelta(days=TROUBLE_DAYS)).isoformat()
        return {"rows": ROWS, "items": items, "aside": put_away, "auto": kept["auto"], "making": making,
                "trial": self._trial(), "problem": problem, "folder": where,
                "trouble": [{"video": v, "why": e.get("waits") or e.get("failed"), "waits": bool(e.get("waits"))}
                            for v, e in kept["streams"].items()
                            if (e.get("waits") or e.get("failed")) and e.get("at", "") >= since]}

    def saved_streams(self):
        """The streams Twitch still has, newest first, each with whether its video is here."""
        try:
            found = videos.saved_broadcasts()
        except Exception as e:
            shorts.log(f"could not ask Twitch for the saved streams: {e}")
            return {"ok": False, "error": "Couldn't ask Twitch for your saved streams. Try again in a moment."}
        where = videos.folder()
        here = in_folder(where)
        away = in_folder(os.path.join(where, shorts.ASIDE))
        return {"ok": True, "streams": [dict({k: b[k] for k in ("video", "title", "date", "game", "live")},
                                             length=videos.clock(b["length"]), here=b["video"] in here,
                                             aside=b["video"] in away) for b in found]}

    def video_auto(self, on):
        """Whether a stream gets its video by itself. Switched on, it starts with the streams from now on."""
        def change(data):
            if on and not data["auto"]:
                data["since"] = dt.datetime.now().astimezone().isoformat(timespec="seconds")
            data["auto"] = bool(on)
        try:
            videos.change_records(change)
        except (OSError, ValueError):
            return {"ok": False, "error": "That wasn't saved: the list of which streams have their video can't be read."}
        return {"ok": True}

    def make_video(self, video, title=""):
        video = videos.broadcast_id(video)
        if not video:
            return {"ok": False, "error": "That isn't a link to one of your saved streams (twitch.tv/videos/…)."}
        if video in in_folder(videos.folder()):
            return {"ok": False, "error": "That stream already has a video. Choose its moments to change it."}
        return self._make_video(video, f"Video: {title or 'your stream'}", [])

    def remake_video(self, key, name, starts):
        """The next version of a video, of the moments ticked. The one before moves to "other versions"."""
        here = in_folder(videos.folder()).get(key)
        if not here or here[1] != name:
            return dict(GONE)
        starts = sorted({float(x) for x in starts})
        if not starts:
            return {"ok": False, "error": "Choose at least one moment for the video."}
        args = ["--moments", ",".join(f"{x:.3f}" for x in starts)]
        return self._make_video(key, f"Video, version {here[0] + 1}: {here[2]['title']}", args, name)

    def _make_video(self, video, label, args, replaces=None):
        key = "video:" + video
        if self._busy(key) or (videos.being_made() and (videos.records().get("making") or {}).get("video") == video):
            return {"ok": False, "error": "That video is already being made."}

        def after(ready):  # one still held by the player goes later (put_away_older)
            if replaces and ready:
                move(replaces, videos.folder(), os.path.join(videos.folder(), shorts.OTHER_VERSIONS))
            return None
        return {"ok": True, "job": self._start(label, [*self._shorts(), "video", "make", video, "--out", videos.folder(), *args],
                                               after, key)}

    @staticmethod
    def _version(key, name, older):
        """Which version of a broadcast's video a file is: the one on screen or, if `older`, one before it."""
        where = videos.folder()
        here = in_folder(where).get(key)
        if here and here[1] == name:
            return here[0]
        for folder in (where, os.path.join(where, shorts.OTHER_VERSIONS)) if older else ():
            path = os.path.join(folder, os.path.basename(name))
            if os.path.isfile(path) and videos.read_about(path)["video"] == key:
                return videos.read_about(path)["version"]
        return None

    def _judge(self, key, name, change, older=False):
        """One change to a video's judging. older: also of a version that has a newer one, for words typed while
        that one came."""
        try:
            with _lock, judging_alone():
                version = self._version(key, name, older)
                if version is None:
                    return dict(GONE)
                try:
                    data = load_judging()
                except (OSError, ValueError):
                    return {"ok": False, "error": "The videos' scores can't be read, so this wasn't saved."}
                entry = data.setdefault(key, {})
                mine = entry.setdefault("versions", {}).setdefault(str(version), {})
                problem = change(entry, mine, str(version))
                if problem:
                    return {"ok": False, "error": problem}
                entry["updated"] = dt.datetime.now().isoformat(timespec="seconds")
                save_judging(data)
        except locks.Held:
            return {"ok": False, "error": "Another Clips window is saving. Try that again."}
        return {"ok": True}

    def video_score(self, key, name, row, value):
        def change(entry, mine, version):
            if row not in ROWS or not (value is None or 1 <= int(value) <= 10):
                return "Unknown score."
            scores = mine.setdefault("scores", {})
            if value is None:
                scores.pop(row, None)
            else:
                scores[row] = int(value)
        return self._judge(key, name, change)

    def video_note(self, key, name, text):
        return self._judge(key, name, lambda entry, mine, version: mine.update(note=str(text)), older=True)

    def video_finish(self, key, name, on):
        def change(entry, mine, version):
            missing = [r for r in ROWS if not (mine.get("scores") or {}).get(r)]
            if on and missing:
                return "Score " + ", ".join(missing) + " first."
            mine["finished"] = dt.datetime.now().isoformat(timespec="seconds") if on else None
        return self._judge(key, name, change)

    def video_posted(self, key, name, on):
        """The person's own tick that they put it on YouTube by hand."""
        def change(entry, mine, version):
            posted = entry.setdefault("posted", {})
            if on:
                posted[version] = dt.date.today().isoformat()
            else:
                posted.pop(version, None)
        return self._judge(key, name, change)

    def video_text(self, key, name, field, text):
        if field not in ("title", "text"):
            return {"ok": False, "error": "Unknown box."}
        return self._judge(key, name, lambda entry, mine, version: entry.update({field: str(text)}), older=True)

    def video_aside(self, key, name):
        if self._busy("video:" + key):
            return {"ok": False, "error": "Wait for the new version to finish first."}
        return move(name, videos.folder(), os.path.join(videos.folder(), shorts.ASIDE))

    def video_restore(self, name):
        where = videos.folder()
        away = os.path.join(where, shorts.ASIDE)
        info = videos.read_about(os.path.join(away, os.path.basename(name)))
        if info["video"] in in_folder(where):
            return {"ok": False, "error": "There is already a video of that stream. Set that one aside first."}
        return move(name, away, where)

    def video_reveal(self, name=None):
        """The videos folder, with one of them picked out if named."""
        where = videos.folder()
        os.makedirs(where, exist_ok=True)
        path = os.path.join(where, os.path.basename(name or ""))
        if name and not os.path.isfile(path):
            return dict(GONE)
        if sys.platform == "win32":
            if name:
                subprocess.Popen(f'explorer /select,"{os.path.abspath(path)}"')
            else:
                os.startfile(where)
        return {"ok": True}
