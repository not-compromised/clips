"""Private, disposable previews. None of these files are first cuts or T3 judging rounds."""

import collections
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import time
import uuid

import editor


def read(path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(uuid.uuid4().hex + ".tmp")
    try:
        temp.write_text(json.dumps(value, ensure_ascii=False, allow_nan=False), encoding="utf-8")
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def folder(path):
    """A remake with the same filename must not inherit the old preview."""
    path = Path(path)
    if not path.is_file() or path.suffix.lower() != ".mp4" or path.is_symlink():
        raise ValueError("Choose an existing first cut.")
    stat = path.stat()
    key = f"{path.name}|{stat.st_size}|{stat.st_mtime_ns}".encode()
    ident = hashlib.sha256(key + path.with_suffix(".txt").read_bytes()).hexdigest()[:24]
    directory = path.resolve().parent / "cut previews" / ident
    if directory.resolve() != directory:
        raise ValueError("Invalid preview folder.")
    return directory


def media(directory, name):
    if not re.fullmatch(r"(?:source|[a-f0-9]{16})\.mp4", name):
        raise ValueError("Unknown preview.")
    path = directory / name
    if path.resolve().parent != directory or directory.is_symlink() or directory.parent.is_symlink():
        raise ValueError("Invalid preview folder.")
    return path


def fingerprint(src):
    with open(src, "rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def proxy(s, src, crop, directory):
    """A single source-clock movie for all hook auditions and point-and-click zooms."""
    if crop:
        x, y, w, h = crop
        graph = (
            f"[0:v]split[a][b];[a]crop={w}:{h}:{x}:{y},scale=540:304[top];"
            "[b]crop=trunc(ih*540/656/2)*2:ih,scale=540:656[game];[top][game]vstack,setsar=1[v]"
        )
    else:
        graph = "[0:v]scale=540:-2,pad=540:960:0:(oh-ih)/2,setsar=1[v]"
    temp = directory / "source.part.mp4"
    s.run(
        [
            s.tool("ffmpeg"),
            "-v",
            "error",
            "-y",
            "-i",
            str(src),
            "-filter_complex",
            graph,
            "-map",
            "[v]",
            "-map",
            "0:a?",
            "-c:a",
            "aac",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-r",
            "24",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            str(temp),
        ]
    )
    temp.replace(directory / "source.mp4")


def analyze(s, src, info, directory, names_path, live=lambda: None):
    """live: asks Twitch before each long step, and raises once the person is live."""
    from faster_whisper.vad import get_speech_timestamps

    width, height, duration = s.probe(src)
    if height > width or not s.FINAL_MIN <= duration <= s.MAX_CLIP_SECONDS + 0.05:
        raise ValueError("Choose a horizontal source between 5 and 180 seconds.")
    if not s.footage_of(info) and s.camfind.has_live_captions(src):  # as in make_short: the clip was checked by itself
        raise s.SkipClip("it has Twitch's subtitles in it")
    duration = min(180, round(duration, 3))
    start = float(info.get("timeline", "0 0").split()[0])
    if not 0 <= start <= duration - s.FINAL_MIN:
        start = 0
    kept = s.footage_whole(info)  # a short from the stream around its clip ends where its first cut ended
    if kept and s.footage_of(info)["gone"]:
        start = max(start, kept[0])
    if kept and start + s.FINAL_MIN <= kept[1] < duration:
        duration = round(kept[1], 3)
    warnings = []
    audit = {"warnings": warnings}
    audio = s.decode_audio(src)
    s.log("  captions: checking both listens")
    tune = s.style.engine(s.style.of_short(info)[1])
    heard = s.transcribe(src, audio[: int(duration * 16000)], audit=audit, names_path=names_path, language=tune["language"])
    heard = [dict(w, end=min(w["end"], duration)) for w in heard if w["start"] < duration - 0.05]
    audit["other"] = [w for w in audit.get("other", []) if w["start"] < duration - 0.05]
    live()
    try:
        screen = s.gametext.read_screen_text(src, require_engine=True, window=(0, duration)) if heard else []
        words, game = s.gametext.drop_game_lines(heard, screen)
    except Exception:
        words, game = heard, []
        warnings.append("Game subtitles could not be checked.")
    if not words:
        warnings.append("No captions found. Check for speech before choosing this cut.")
    try:
        speech = (
            [(v["start"] / 16000, v["end"] / 16000) for v in get_speech_timestamps(audio)] if audio.size else []
        )
    except Exception:
        speech = []
        warnings.append("Could not check for missing speech.")
    speech = [(a, min(b, duration)) for a, b in speech if a < duration]
    names = (s.caption_names(names_path) or "").split(", ")
    rows = editor.caption_review(words, audit.get("other", []), speech, game, names)
    for row in rows:
        if row["raw"] and row["end"] <= row["start"]:
            row["end"] = min(duration, round(row["start"] + 0.12, 3))
    # From the stream around a clip: the cam where the cut is, not a minute before it.
    found = s.camfind.find_cam(src, window=(start, duration)) if kept else s.camfind.find_cam(src)
    crop = found["crop"] if found.get("face") else None
    moments = []
    live()
    if crop:
        try:
            moments = [
                dict(start=float(a), end=float(b), strength=float(score), kind=kind)
                for a, b, score, kind in s.find_emphasis(src, 0, duration, words, crop, tune)
            ]
            editor.aim(src, moments)
        except Exception:
            warnings.append("Could not check all automatic zooms.")
    else:
        warnings.append("No face found. Keeping the full picture without zooms.")
    live()
    proxy(s, src, crop, directory)
    pauses = editor.inspect_picture(directory / "source.mp4", heard, audio, moments, bool(crop), start, duration)
    result = editor.suggestions(words, moments, start, duration)
    result["pauses"] = pauses
    result.update(
        duration=duration,
        start=start,
        camera=bool(crop),
        rows=rows,
        warnings=warnings,
        title=info.get("title", ""),
        moments=moments,
        omitted=len(game),
    )
    return result


def render(s, src, name, info, directory, options):
    data = read(directory / "analysis.json")
    if data.get("fingerprint") and fingerprint(src) != data["fingerprint"]:
        raise ValueError("The source changed. Analyze the clip again.")
    plan = editor.make_plan(data, options)
    start = time.monotonic()
    video = Path(s.make_version(src, plan, info, name, 2, out_dir=str(directory)))
    return save_preview(s, directory, video, options, time.monotonic() - start)


def save_preview(s, directory, video, options, seconds):
    # Publish metadata last. While encoding or after a failed retry the last good preview stays playable.
    dest = directory / (uuid.uuid4().hex[:16] + ".mp4")
    video.with_suffix(".txt").replace(dest.with_suffix(".txt"))
    video.replace(dest)
    info = s.read_txt(str(dest.with_suffix(".txt")))
    result = dict(
        name=dest.name,
        options=options,
        changes=info.get("changes"),
        look=info.get("look"),
        font=s.caption_font(info),
        seconds=round(seconds, 1),
    )
    write(directory / "preview.json", result)
    return result


def stop_if_live(s):
    """Between the steps of a look that began offline. A check Twitch doesn't answer only lowers its priority,
    so a hiccup doesn't cost what is done."""
    if s.match_priority_to_stream() == "live":
        raise ValueError("Try again when Twitch confirms you are offline.")


def run(s, path, ident, request=None, trial=False):
    directory = folder(path)
    if ident != directory.name:
        raise ValueError("This short changed. Reopen the comparison.")
    directory.mkdir(parents=True, exist_ok=True)
    info = s.read_txt(str(path.with_suffix(".txt")))
    if trial and s.clip_slug(info.get("url")):
        raise ValueError("Choose a local file for a trial comparison.")
    if not trial and s.match_priority_to_stream() != "offline":
        raise ValueError("Try again when Twitch confirms you are offline.")
    src = s.source_of(info)
    try:
        if not trial and s.match_priority_to_stream() != "offline":
            raise ValueError("Try again when Twitch confirms you are offline.")
        if request:
            if not re.fullmatch("[a-f0-9]{32}", request):
                raise ValueError("Unknown request")
            request_path = directory / (request + ".json")
            options = read(request_path)
            try:
                render(s, src, path.name, info, directory, options)
            finally:
                request_path.unlink(missing_ok=True)
        else:
            start = time.monotonic()
            names = str(path.parent / "caption names.txt") if trial else s.CAPTION_NAMES
            data = analyze(s, src, info, directory, names, **({} if trial else {"live": lambda: stop_if_live(s)}))
            data["fingerprint"] = fingerprint(src)
            data["seconds"] = round(time.monotonic() - start, 1)
            write(directory / "analysis.json", data)
    finally:
        os.remove(src)


def remember(path, name):
    name = name.strip()
    if not re.fullmatch(r"[\w'’-]{1,32}", name):
        raise ValueError("Remember one name at a time.")
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    if name.casefold() in {v.strip().casefold() for v in text.splitlines()}:
        return
    if len(", ".join(v for v in [*text.splitlines(), name] if v and not v.startswith("#"))) > 400:
        raise ValueError("The name list is full. Shorten caption names.txt first.")
    path.parent.mkdir(exist_ok=True, parents=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(text.rstrip() + ("\n" if text else "") + name + "\n", encoding="utf-8")
    tmp.replace(path)


def results(history):
    n = len(history)
    if not n:
        return None
    return dict(
        total=n,
        wins=sum(v["pick"] == "B" for v in history.values()),
        **{
            side: round(sum(v["ratings"][side]["Overall"] for v in history.values()) / n, 1) for side in ("A", "B")
        },
    )


def recommendations(history, scores):
    """Count distinct decisions, not renders. A losing style is evidence too."""
    tried, won = collections.Counter(), collections.Counter()
    for record in history.values():
        for key, value in record["choices"].items():
            if value:
                tried[key, value] += 1
                if record["pick"] == "B":
                    won[key, value] += 1
    for entry in scores.values():
        for pair in (entry.get("ab") or {}).values():
            if pair.get("picked") in ("A", "B"):
                for label in ("A", "B"):
                    style = pair.get(label, {}).get("style")
                    if style:
                        tried["T3 cut", style] += 1
                        if pair["picked"] == label:
                            won["T3 cut", style] += 1
    tips = []
    for (kind, value), n in won.most_common():
        total = tried[kind, value]
        if total >= 3 and 3 * n >= 2 * total and all(t["kind"] != kind for t in tips):
            tips.append(dict(kind=kind, value=value, wins=n, total=total))
    return tips


MODES = ("Full quality", "Performance", "Balanced")


def mode(state):
    try:
        value = read(Path(state) / "stream-editing.json", {})
        if value.get("mode") in MODES:
            return value["mode"]
    except (ValueError, OSError, AttributeError):
        pass
    return MODES[0]


def memory_available(root="/"):
    """Bytes of memory still available off Windows, inside a container's limit too. The container's
    count includes its file cache, which is given back when needed, so the inactive part is not used."""
    with open(os.path.join(root, "proc", "meminfo")) as f:
        free = next(int(line.split()[1]) * 1024 for line in f if line.startswith("MemAvailable:"))
    try:
        cgroup = Path(root, "sys", "fs", "cgroup")
        limit = (cgroup / "memory.max").read_text().strip()
        used = int((cgroup / "memory.current").read_text())
        try:
            stat = dict(line.split() for line in (cgroup / "memory.stat").read_text().splitlines() if line.count(" ") == 1)
            used -= int(stat.get("inactive_file", 0))
        except (OSError, ValueError):
            pass
        if limit != "max":
            free = min(free, int(limit) - used)
    except (OSError, ValueError):
        pass
    return free


def linux_headroom(root="/"):
    """Two CPU samples from /proc/stat and the memory still available, inside a container's limit
    too. Any uncertainty favours a light cut."""
    def sample():
        with open(os.path.join(root, "proc", "stat")) as f:
            values = [int(v) for v in f.readline().split()[1:9]]
        return values[3] + values[4], sum(values)

    try:
        idle, total = sample()
        time.sleep(0.5)
        idle2, total2 = sample()
        return idle2 - idle > 0.5 * (total2 - total) and memory_available(root) >= 4 * 1024**3
    except (OSError, ValueError, StopIteration):
        return False


def headroom():
    """Two Windows CPU samples and free physical RAM. Any uncertainty favours a light cut."""
    if sys.platform != "win32":
        return linux_headroom()
    import ctypes
    from ctypes import wintypes

    try:
        kernel = ctypes.windll.kernel32

        def sample():
            times = [ctypes.c_ulonglong() for _ in range(3)]
            if not kernel.GetSystemTimes(*(ctypes.byref(t) for t in times)):
                raise OSError()
            return [v.value for v in times]

        class Memory(ctypes.Structure):
            _fields_ = [
                ("length", wintypes.DWORD),
                ("load", wintypes.DWORD),
                ("total", ctypes.c_ulonglong),
                ("available", ctypes.c_ulonglong),
                ("rest", ctypes.c_ulonglong * 5),
            ]

        memory = Memory()
        memory.length = ctypes.sizeof(memory)
        first = sample()
        time.sleep(0.5)
        idle, system, user = [a - b for a, b in zip(sample(), first)]
        return (
            idle > 0.5 * (system + user)
            and bool(kernel.GlobalMemoryStatusEx(ctypes.byref(memory)))
            and memory.available >= 4 * 1024**3
        )
    except (OSError, AttributeError):
        return False


def light(state, stream):
    if stream == "offline":
        return False
    setting = mode(state)
    return setting == "Performance" or (setting == "Balanced" and (stream != "live" or not headroom()))


def enqueue(path):
    """Only media made by our light renderer may schedule an automatic offline render."""
    path = Path(path)
    write(folder(path) / "queued.json", {"name": path.name})


def recover(s):
    """One pending comparison per offline watcher check, with retries behind new work."""
    root = Path(s.OUT_DIR)
    candidates = []
    for queue in (root / "cut previews").glob("*/queued.json"):
        directory = queue.parent
        try:
            if (directory / "preview.json").exists():
                continue
            name = read(queue)["name"]
            if not name or Path(name).name != name or ":" in name:
                continue
            path = root / name
            if not path.is_file() or folder(path) != directory:
                continue
            info = s.read_txt(str(path.with_suffix(".txt")))
            if not info.get("preview"):
                continue
            failed = directory / "retry.json"
            candidates.append((failed.stat().st_mtime if failed.exists() else 0, path, directory, info))
        except (OSError, ValueError, KeyError, TypeError):
            s.log("  Could not read an offline edit request. Kept the first cut.")
    if not candidates:
        return
    _, path, directory, info = min(candidates)
    if s.match_priority_to_stream() != "offline":
        return
    try:
        directory.mkdir(parents=True, exist_ok=True)
        start = time.monotonic()
        src = s.source_of(info)
        try:
            if s.match_priority_to_stream() != "offline":
                return
            metadata = dict(info)
            if "moment" in info:
                a, b = re.findall(r"[\d.]+", info["moment"])
                metadata.update({"from": float(a), "to": float(b)})
            if info.get("clipped_by"):
                metadata["curator"] = info["clipped_by"]
            video = Path(
                s.make_short(
                    src,
                    info.get("title"),
                    metadata,
                    str(directory),
                    trim=not info.get("trimmed", "").startswith("off"),
                    font=s.caption_font(info),
                    look=s.parse_look(info.get("look")),
                    made_with=s.style.of_short(info),
                )
            )
        finally:
            os.remove(src)
        side = video.with_suffix(".txt")
        side.write_text(
            "Version: 2\nEdit profile: Classic\nChanges: Full offline edit with both listens and automatic reactions\n"
            + side.read_text(encoding="utf-8"),
            encoding="utf-8",
        )
        if (directory / "preview.json").exists():
            return  # a manual comparison finished while the watcher was running
        save_preview(s, directory, video, {"profile": "Classic", "opening": "Automatic"}, time.monotonic() - start)
        s.log("  Full offline edit ready in Compare cuts.")
    except Exception as exc:
        write(directory / "retry.json", {"failed": time.time()})
        s.log(f"  Offline edit failed ({type(exc).__name__}). Kept the first cut and will retry.")
