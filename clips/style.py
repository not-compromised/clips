"""My style: the editing choices every new short starts from, saved once in state/style.json.

Order: the built-in values below, then the saved style, then a choice made for one short (the window,
a command-line option, a re-edit plan). The safety limits in shorts.py are never part of a style.
Why it is built this way: decisions/2026-12-18-my-style.md.
"""
import datetime as dt
import json
import os
import re
import time

SCHEMA = 1
HISTORY_KEPT = 50
TITLE_LOOKS = ("Shadow", "Stack", "Outline", "Slam", "Fill", "Neon")
HOLLOW = ("Outline", "Neon")
COLOURWAYS = ("red-yellow", "purple-gold", "pink-cyan")
CAPTION_FONTS = ("Classic", "Apex", "Mochi", "Respawn")
LANGUAGES = {
    "en": "English", "es": "Spanish", "pt": "Portuguese", "fr": "French", "de": "German", "it": "Italian",
    "nl": "Dutch", "pl": "Polish", "sv": "Swedish", "tr": "Turkish", "ru": "Russian", "uk": "Ukrainian",
    "ar": "Arabic", "hi": "Hindi", "ja": "Japanese", "ko": "Korean", "zh": "Chinese", "auto": "Work it out",
}
# The lit word's colour, as ASS (BGR). "Match the title" keeps each caption font's own colour, and
# Classic's takes the title's accent colour, as before there was a style.
SPOKEN_COLOURS = {
    "Match the title": None, "Yellow": "&H0000EBF0&", "Green": "&H0014FF39&", "Cyan": "&H00FFE500&",
    "Pink": "&H00D84FFF&", "Orange": "&H00008AFF&", "Red": "&H003B3BFF&",
}
# Zoom amount on the person's reactions: (most zooms, about one per this many seconds, seconds apart,
# how big a reaction must be). Standard is the engine since 2026-12-15; Fewer is the engine before it.
ZOOM_AMOUNTS = {
    "Fewer": (5, 10.0, 3.0, 3.0),
    "Standard": (8, 6.0, 3.0, 2.7),
    "More": (12, 4.0, 2.0, 2.4),
}
# How far a face zoom goes: a hard cut in, or an eased glide in and out.
ZOOM_STRENGTHS = {
    "Hard cut": {"Gentle": 1.2, "Standard": 1.35, "Strong": 1.5},
    "Eased": {"Gentle": 1.08, "Standard": 1.12, "Strong": 1.2},
}
# Game-moment zooms: at most one per this many seconds of short.
GAME_EVERY = {"Off": None, "Fewer": 24.0, "Standard": 12.0, "More": 6.0}
CAPTION_SIZES = {"Smaller": 0.85, "Standard": 1.0, "Bigger": 1.15}
NAME_LETTERS = re.compile(r"[A-Za-z0-9 ./_@:-]{1,24}")


class Setting:
    def __init__(self, key, group, label, default, kind, allowed=None, low=None, high=None, step=None, help=""):
        self.key, self.group, self.label, self.default, self.kind = key, group, label, default, kind
        self.allowed, self.low, self.high, self.step, self.help = allowed, low, high, step, help

    def allowed_text(self):
        if self.kind == "choice":
            return "one of: " + ", ".join(self.allowed)
        if self.kind == "list":
            return "one or more of: " + ", ".join(self.allowed) + " (separated by commas)"
        if self.kind == "number":
            return f"a number from {self.low:g} to {self.high:g}" + (f", in steps of {self.step:g}" if self.step else "")
        if self.kind == "yes/no":
            return "yes or no"
        return "up to 24 letters, digits, spaces and . / _ @ : -"

    def check(self, value):
        """The value in its saved form, or ValueError with the reason and what is allowed."""
        what = f"{self.key} is {self.allowed_text()}"
        if self.kind == "choice":
            text = str(value).strip()
            if self.key == "language":
                text = next((code for code, name in LANGUAGES.items() if text.lower() in (code, name.lower())), text)
            found = next((a for a in self.allowed if a.lower() == text.lower()), None)
            if found is None:
                raise ValueError(f"{text!r} is not allowed: {what}")
            return found
        if self.kind == "list":
            parts = value if isinstance(value, (list, tuple)) else str(value).split(",")
            picked = []
            for part in parts:
                text = str(part).strip()
                found = next((a for a in self.allowed if a.lower() == text.lower()), None)
                if found is None:
                    raise ValueError(f"{text!r} is not allowed: {what}")
                picked.append(found)
            if not picked:
                raise ValueError(f"choose at least one: {what}")
            return [a for a in self.allowed if a in picked]
        if self.kind == "number":
            try:
                number = float(value)
            except (TypeError, ValueError):
                raise ValueError(f"{value!r} is not a number: {what}") from None
            if not self.low <= number <= self.high or (self.step and abs(round(number / self.step) * self.step - number) > 1e-9):
                raise ValueError(f"{value!r} is out of range: {what}")
            return int(number) if float(number).is_integer() and isinstance(self.default, int) else number
        if self.kind == "yes/no":
            if isinstance(value, bool):
                return value
            text = str(value).strip().lower()
            if text in ("yes", "on", "true", "1", "show"):
                return True
            if text in ("no", "off", "false", "0", "hide"):
                return False
            raise ValueError(f"{value!r} is not allowed: {what}")
        text = " ".join(str(value).split())
        if not NAME_LETTERS.fullmatch(text):
            raise ValueError(f"{text!r} is not allowed: {what}")
        return text


SETTINGS = [
    Setting("opening", "Open on a teaser", "Show a later moment first", "Automatic", "choice", ("Automatic", "Never"),
            help="Automatic opens on a big reaction from later in the clip when there is one."),
    Setting("teaser_seconds", "Open on a teaser", "Teaser length, in seconds", 3.0, "number", low=2.0, high=4.0, step=0.5),
    Setting("zoom_amount", "Zooms on your reactions", "How many", "Standard", "choice", tuple(ZOOM_AMOUNTS),
            help="More zooms in on smaller reactions too, closer together."),
    Setting("zoom_feel", "How zooms look", "Zoom in with", "Hard cut", "choice", tuple(ZOOM_STRENGTHS),
            help="A hard cut jumps in; eased glides in and back out."),
    Setting("zoom_strength", "How zooms look", "How far in", "Standard", "choice", ("Gentle", "Standard", "Strong")),
    Setting("game_zooms", "Zooms on big game moments", "A crash or a blast while you're quiet", "Standard", "choice",
            tuple(GAME_EVERY), help="Fewer is about one each 24 seconds; More, one each 6."),
    Setting("trim_start", "Dead air", "Cut a quiet start, at most (seconds)", 5, "number", low=0, high=8, step=1,
            help="0 keeps the whole start. At least 10 seconds of clip are always kept."),
    Setting("shorten_pauses", "Dead air", "Shorten still, quiet stretches in the middle", False, "yes/no",
            help="Only stretches of 2 seconds or more with no talking, no sound and nothing moving."),
    Setting("caption_size", "Captions", "Size", "Standard", "choice", tuple(CAPTION_SIZES),
            help="Captions are always made small enough to fit the width."),
    Setting("caption_words", "Captions", "Words on screen at once, at most", 3, "number", low=1, high=4, step=1),
    Setting("caption_letters", "Captions", "Letters on screen at once, at most", 13, "number", low=8, high=24, step=1),
    Setting("caption_font", "Caption font and colour", "Font", "Classic", "choice", CAPTION_FONTS),
    Setting("spoken_colour", "Caption font and colour", "Colour of the word being said", "Match the title", "choice",
            tuple(SPOKEN_COLOURS)),
    Setting("title_looks", "Big text looks", "Looks to use", list(TITLE_LOOKS), "list", TITLE_LOOKS,
            help="Each clip gets one of the ticked looks. Tick one to use it on every short."),
    Setting("title_colours", "Big text looks", "Colours to use", list(COLOURWAYS), "list", COLOURWAYS,
            help="Tick one to use it on every short."),
    Setting("channel_name", "Your channel name", "Name on the video", "TWITCH.TV/INVISERLIVE", "text"),
    Setting("show_channel_name", "Your channel name", "Show it", True, "yes/no"),
    Setting("language", "Language you speak", "For the captions", "en", "choice", tuple(LANGUAGES),
            help="Names and words the captions get wrong go in your names list."),
]
BY_KEY = {s.key: s for s in SETTINGS}
DEFAULTS = {s.key: (list(s.default) if isinstance(s.default, list) else s.default) for s in SETTINGS}


def path_in(state):
    return os.path.join(state, "style.json")


def check(key, value):
    """(key, the value in its saved form). Refuses an unknown setting or value with the reason."""
    setting = BY_KEY.get(str(key).strip().lower().replace("-", "_").replace(" ", "_"))
    if not setting:
        raise ValueError(f"there is no setting {key!r}. The settings are: {', '.join(BY_KEY)}")
    return setting.key, setting.check(value)


def merged(values=None):
    """Built-in values with these laid over them. Unknown or bad ones are left out, never guessed."""
    out = dict(DEFAULTS, title_looks=list(DEFAULTS["title_looks"]), title_colours=list(DEFAULTS["title_colours"]))
    for key, value in (values or {}).items():
        try:
            key, value = check(key, value)
        except ValueError:
            continue
        out[key] = value
    return out


def read(path):
    """{"values", "revision", "history", "problem"}. A missing file is the built-in style. A file that
    can't be read, or one from a newer Clips, is left as it is: the built-in style is used and
    "problem" says why."""
    blank = {"values": merged(), "revision": 0, "history": [], "problem": None}
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return blank
    except (OSError, ValueError):
        return dict(blank, problem="Your saved style can't be read, so the built-in style is used. "
                                   "Nothing was changed in the file.")
    if not isinstance(data, dict) or not isinstance(data.get("values"), dict):
        return dict(blank, problem="Your saved style can't be read, so the built-in style is used. "
                                   "Nothing was changed in the file.")
    if not isinstance(data.get("schema"), int) or data["schema"] > SCHEMA:
        return dict(blank, problem="Your saved style is from a newer Clips, so the built-in style is used "
                                   "until this Clips updates.")
    revision, history = data.get("revision", 0), data.get("history", [])
    entry_ok = lambda h: (isinstance(h, dict) and type(h.get("revision")) is int and isinstance(h.get("at"), str)
                          and isinstance(h.get("changes"), list) and isinstance(h.get("before", {}), dict))
    if type(revision) is not int or revision < 0 or not isinstance(history, list) or not all(map(entry_ok, history)):
        return dict(blank, problem="Your saved style can't be read, so the built-in style is used. "
                                   "Nothing was changed in the file.")
    return {"values": merged(data["values"]), "revision": revision, "history": history, "problem": None}


def _write(path, revision, values, history):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.{os.getpid()}.tmp"
    changed = {k: v for k, v in values.items() if v != DEFAULTS[k]}
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"schema": SCHEMA, "revision": revision, "values": changed, "history": history[-HISTORY_KEPT:]},
                      f, indent=1, ensure_ascii=False)
        for attempt in range(10):
            try:
                os.replace(tmp, path)
                break
            except PermissionError:
                if attempt == 9:
                    raise ValueError("Your style file is busy. Try again in a moment.")
                time.sleep(0.02 * (attempt + 1))
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def shown(key, value):
    if key == "language":
        return LANGUAGES.get(value, value)
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, list):
        return ", ".join(value)
    return f"{value:g}" if isinstance(value, float) else str(value)


def describe(before, after):
    """One plain line per setting that differs."""
    return [f"{BY_KEY[k].group} · {BY_KEY[k].label}: {shown(k, before[k])} → {shown(k, after[k])}"
            for k in DEFAULTS if before[k] != after[k]]


def save(path, values, by, expect=None, what=None):
    """Save these values as the style, as one change made by `by` ("you" or "an agent"). expect: the
    revision the change was made on; if the style changed since, nothing is saved. Returns the new
    {"values", "revision", "history", "problem"}; ValueError when it can't be saved."""
    now = read(path)
    if now["problem"]:
        raise ValueError(now["problem"] + " Move or fix that file first.")
    if expect is not None and int(expect) != now["revision"]:
        raise ValueError("Your style was changed meanwhile (" + (now["history"][-1]["by"] if now["history"] else "elsewhere")
                         + "). Look at it again, then make your change.")
    after = dict(now["values"])
    for key, value in values.items():
        key, value = check(key, value)
        after[key] = value
    lines = what or describe(now["values"], after)
    if not lines:
        raise ValueError("That is already your style.")
    revision = now["revision"] + 1
    history = now["history"] + [{"revision": revision, "at": dt.datetime.now().isoformat(timespec="seconds"),
                                 "by": by, "changes": lines, "before": now["values"]}]
    _write(path, revision, after, history)
    return read(path)


def set_value(setting, value, by="you", path=None, state=None):
    """Change one setting of the saved style. For buttons such as "Make this my default": `by` is who
    asked ("you" for the person in the window, "an agent"). Returns {"ok", "revision", "changes"} or
    {"ok": False, "error"}."""
    try:
        done = save(path or path_in(state), dict([check(setting, value)]), by)
    except ValueError as e:
        return {"ok": False, "error": str(e)}
    return {"ok": True, "revision": done["revision"], "changes": done["history"][-1]["changes"]}


def reset(path, by):
    return save(path, DEFAULTS, by, what=["Back to the built-in style"] if read(path)["values"] != DEFAULTS else None)


def undo(path, by, expect=None):
    """Put the style back as it was before its latest change that isn't undone yet."""
    now = read(path)
    if now["problem"]:
        raise ValueError(now["problem"] + " Move or fix that file first.")
    if expect is not None and int(expect) != now["revision"]:
        raise ValueError("Your style was changed meanwhile. Look at it again first.")
    undone = {h.get("undoes") for h in now["history"]}
    last = next((h for h in reversed(now["history"]) if "undoes" not in h and h["revision"] not in undone), None)
    if not last:
        raise ValueError("There is nothing to undo.")
    before = merged(last.get("before"))
    revision = now["revision"] + 1
    history = now["history"] + [{"revision": revision, "at": dt.datetime.now().isoformat(timespec="seconds"), "by": by,
                                 "undoes": last["revision"], "changes": ["Undid: " + "; ".join(last["changes"])],
                                 "before": now["values"]}]
    _write(path, revision, before, history)
    return read(path)


# ---------------------------------------------------------------- what a short records and the engine reads

def snapshot(revision, values):
    """The line a short's .txt keeps, so remaking it (a new title, a trim) keeps its look."""
    return f"{revision} " + json.dumps(merged(values), sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def of_short(info):
    """(revision, values) a short was made with. A short from before My style was made with the built-in
    style, so that is what its remakes keep."""
    text = (info or {}).get("my_style", "")
    m = re.fullmatch(r"(\d+) (\{.*\})", text.strip())
    if m:
        try:
            return int(m.group(1)), merged(json.loads(m.group(2)))
        except ValueError:
            pass
    return 0, merged()


def engine(values=None):
    """The numbers the program works with, from a style's values."""
    v = merged(values)
    most, every, apart, keep = ZOOM_AMOUNTS[v["zoom_amount"]]
    return {
        "hook": v["opening"] == "Automatic",
        "hook_seconds": float(v["teaser_seconds"]),
        "zooms": {"most": most, "every": every, "apart": apart, "keep": keep},
        "gradual": v["zoom_feel"] == "Eased",
        "face_zoom": ZOOM_STRENGTHS[v["zoom_feel"]][v["zoom_strength"]],
        "game_every": GAME_EVERY[v["game_zooms"]],
        "trim_max": float(v["trim_start"]),
        "tighten": bool(v["shorten_pauses"]),
        "caption_scale": CAPTION_SIZES[v["caption_size"]],
        "caption_words": int(v["caption_words"]),
        "caption_letters": int(v["caption_letters"]),
        "font": v["caption_font"],
        "spoken": SPOKEN_COLOURS[v["spoken_colour"]],
        "looks": tuple(v["title_looks"]),
        "colours": tuple(v["title_colours"]),
        "tag": v["channel_name"].upper() if v["show_channel_name"] else None,
        "language": None if v["language"] == "auto" else v["language"],
    }


# ---------------------------------------------------------------- clips-cli style ...

def table(now):
    out = [f"My style, revision {now['revision']}" + (" (the built-in style)" if now["values"] == DEFAULTS else "")]
    if now["problem"]:
        out.append("WARNING: " + now["problem"])
    group = None
    for s in SETTINGS:
        if s.group != group:
            group = s.group
            out.append(f"\n{group}")
        mark = "" if now["values"][s.key] == DEFAULTS[s.key] else "   (built-in: " + shown(s.key, DEFAULTS[s.key]) + ")"
        out.append(f"  {s.key} = {shown(s.key, now['values'][s.key])}{mark}")
        out.append(f"      {s.label}; {s.allowed_text()}")
    if now["history"]:
        out.append("\nLately")
        for h in now["history"][-5:][::-1]:
            out.append(f"  {h['revision']}. {h['at'].replace('T', ' ')[:16]} by {h['by']}: " + "; ".join(h["changes"]))
    return "\n".join(out)


def cli(args, path):
    """`clips-cli style show|set|reset|undo`. Exit 0 on a change or a show, 2 when it is refused."""
    import argparse
    ap = argparse.ArgumentParser(prog="clips-cli style", description="Show or change My style: what every new short starts from.")
    sub = ap.add_subparsers(dest="do", required=True)
    sub.add_parser("show")
    st = sub.add_parser("set")
    st.add_argument("setting")
    st.add_argument("value", nargs="+")
    for name in ("reset", "undo"):
        sub.add_parser(name)
    for p in sub.choices.values():
        p.add_argument("--file", default=path, help=argparse.SUPPRESS)
    a = ap.parse_args(args)
    try:
        if a.do == "show":
            print(table(read(a.file)))
            return 0
        if a.do == "set":
            done = save(a.file, dict([check(a.setting, " ".join(a.value))]), "an agent")
        elif a.do == "reset":
            done = reset(a.file, "an agent")
        else:
            done = undo(a.file, "an agent")
    except ValueError as e:
        print(f"Refused: {e}", flush=True)
        return 2
    print(f"Saved as revision {done['revision']}: " + "; ".join(done["history"][-1]["changes"]))
    print("New shorts use it. Shorts already made keep their look.")
    return 0
