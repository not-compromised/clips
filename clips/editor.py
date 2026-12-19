"""Local editing suggestions. All times here are in the horizontal source, before cuts."""

import difflib
import re

import cv2
import numpy as np

# Title treatment, palette, caption font, minimum seconds between punches, level speech.
PROFILES = {
    "Comedy": ("Stack", "pink-cyan", "Mochi", 5, True),
    "Chaos": ("Slam", "red-yellow", "Apex", 3, True),
    "Gameplay": ("Neon", "purple-gold", "Respawn", 5, True),
    "Cinematic": ("Shadow", "purple-gold", "Classic", 12, False),
    "Storytime": ("Fill", "pink-cyan", "Classic", 10, True),
    "Classic": (None, None, None, 0, True),
}
SPEAKERS = ("Auto", "Me", "Chat")
STAKES = re.compile(
    r"\b(bet|watch this|if i|last chance|one more|guarantee|promise|no way|i can|going to win)\b", re.I
)
REACTION = re.compile(r"\b(wait|what|wow|no|oops|bro|oh|really|actually|kidding|seriously)\b", re.I)


def normalized(word):
    return re.sub(r"[^\w]", "", word.casefold())


def caption_review(words, other, speech, game, names):
    """Flag evidence for review, never put a speculative correction on screen."""
    rows = []
    vocabulary = {normalized(n): n for n in names}
    for i, w in enumerate(words):
        a, b, raw = w["start"], w["end"], w["raw"]
        issues = []
        token = normalized(raw)
        if w.get("p", 0) < 0.6:
            issues.append("Uncertain word")
        if b - a < 0.05 or b - a > 1.4 or (i and a < words[i - 1]["end"] - 0.1):
            issues.append("Check timing")
        match = min(other, key=lambda v: abs(v["start"] - a), default=None)
        if (
            match
            and abs(match["start"] - a) < 0.14
            and match.get("p", 0) >= 0.6
            and normalized(match["raw"]) != token
        ):
            issues.append("Other listen heard “" + match["raw"] + "”")
        if token not in vocabulary and len(token) >= 3:
            close = difflib.get_close_matches(token, vocabulary, n=1, cutoff=0.72)
            if close:
                issues.append("Name might be " + vocabulary[close[0]])
        if any(v["end"] >= a - 0.35 and v["start"] <= b + 0.35 for v in game):
            issues.append("Near game dialogue")
        rows.append(dict(start=round(a, 3), end=round(b, 3), raw=raw, issues=issues))
    # Subtract known words, including intentionally removed dialogue, from voice detector spans.
    occupied = sorted((w["start"], w["end"]) for w in words + game)
    for a, b in speech:
        for start, end in occupied + [(b, b)]:
            if min(b, start) - a >= 0.85:
                rows.append(
                    dict(
                        start=round(a, 3), end=round(min(b, start), 3), raw="", issues=["Possible missing speech"]
                    )
                )
            a = max(a, end)
            if a >= b:
                break
    return sorted(rows, key=lambda w: w["start"])


def focus(frames):
    """Strongest local change across several frames of the game crop. Ignore global flashes/pans."""
    if len(frames) < 2:
        return None
    changes = []
    for a, b in zip(frames, frames[1:]):
        delta = cv2.absdiff(a, b)
        grid = cv2.resize(delta, (12, 15), interpolation=cv2.INTER_AREA).astype(float)
        if np.median(grid) < 35:
            changes.append(np.maximum(0, grid - np.median(grid) * 1.6))
    if not changes:
        return None
    heat = np.mean(changes, axis=0)
    if heat.max() < max(9, heat.mean() * 2.5):
        return None
    y, x = np.unravel_index(heat.argmax(), heat.shape)
    return [round((int(x) + 0.5) / 12, 3), round((int(y) + 0.5) / 15, 3)]


def aim(video, moments):
    cap = cv2.VideoCapture(video)
    try:
        for m in moments:
            if m["kind"] != "game":
                continue
            frames = []
            for offset in (-0.1, 0.1, 0.3, 0.5):
                cap.set(cv2.CAP_PROP_POS_MSEC, max(0, m["start"] + offset) * 1000)
                ok, frame = cap.read()
                if ok:
                    h, w = frame.shape[:2]
                    half = round(h * 1080 / 1312 / 2)
                    crop = frame[:, w // 2 - half : w // 2 + half]
                    frames.append(cv2.cvtColor(cv2.resize(crop, (192, 240)), cv2.COLOR_BGR2GRAY))
            point = focus(frames)
            if point:
                m["at"] = point
    finally:
        cap.release()


def suggestions(words, moments, start, duration):
    """Prefer setup before reaction. A hook is optional, and never takes time from the ending."""
    lines = []
    for w in words:
        if not lines or w["start"] - lines[-1][-1]["end"] > 0.55 or lines[-1][-1]["raw"].endswith((".", "?", "!")):
            lines.append([])
        lines[-1].append(w)
    hooks = [{"name": "Cold open", "range": None, "why": "Play the story in order"}]
    seen = set()
    beats = []

    def offer(name, at, stop, why):
        a, b = round(max(start, at), 3), round(min(stop, duration, at + 3), 3)
        if name in seen or a < start + 0.5 or b - a < 0.5 or duration - start + b - a > 180:
            return
        seen.add(name)
        hooks.append(dict(name=name, range=[a, b], why=why))

    setup = None
    for line in lines:
        first, last = line[0]["start"], line[-1]["end"]
        phrase = " ".join(w["raw"] for w in line)
        if first < start:
            continue
        if setup is not None and 0 <= first - setup <= 5 and (REACTION.search(phrase) or phrase.endswith("!")):
            beats.append(dict(at=first, word=line[-1]["start"], why="Reaction after the setup"))
            setup = None
        if STAKES.search(phrase) or phrase.endswith("?"):
            setup = last
            offer(
                "Question" if phrase.endswith("?") else "Stakes",
                max(first - 0.12, last - 2.8),
                last + 0.12,
                phrase[:90],
            )
        elif (phrase.endswith("!") or REACTION.search(phrase)) and not (beats and beats[-1]["at"] == first):
            beats.append(dict(at=first, word=line[-1]["start"], why="Spoken reaction"))
    for m in sorted(moments, key=lambda x: -x["strength"]):
        at = m["start"]
        if m["kind"] == "game":
            offer("Surprise", at - 0.85, at + 0.55, "A glimpse of the game event")
        else:
            offer("Reaction", at - 0.35, m["end"] + 0.2, "A strong camera reaction")
    if any(b["why"].endswith("setup") for b in beats):
        style, why = "Comedy", "A setup is followed by a spoken reaction. Keep the pause between them."
    elif len(moments) >= 3 and duration / len(moments) < 7:
        style, why = "Chaos", "Several reactions land close together."
    elif any(m["kind"] == "game" for m in moments):
        style, why = "Gameplay", "A game event stands out from the conversation."
    elif len(words) > duration * 1.4:
        style, why = "Storytime", "Sustained dialogue benefits from fewer cuts."
    elif not beats:
        style, why = "Cinematic", "Give this quieter moment room to play."
    else:
        style, why = "Comedy", "Emphasize the reaction and leave the build-up intact."
    return dict(hooks=hooks, beats=beats, suggestion=style, reason=why)


def selected_moments(data, profile, manual, density):
    if not data["camera"] or density == "Off":
        return []
    candidates = []
    duration = data["duration"]
    for point in manual:
        t, x, y = map(float, point)
        if not (0 <= t <= duration - 0.5 and 0 <= x <= 1 and 0 <= y <= 1):
            raise ValueError("Pick a point at least half a second before the end.")
        candidates.append(dict(start=t, end=min(t + 1.6, duration), kind="game", at=[x, y], strength=1000))
    if len(candidates) > 8:
        raise ValueError("Use up to eight zooms.")
    if profile == "Comedy":
        for beat in data["beats"]:
            a = max(0, beat["at"] - 0.12)
            candidates.append(dict(start=a, end=min(duration, a + 1.5), kind="face", strength=9))
    for moment in data["moments"]:
        m = moment.copy()
        if profile == "Classic" and m.get("visual"):
            continue
        if profile == "Gameplay":
            m["strength"] *= 3 if m["kind"] == "game" else 0.5
            if m["strength"] < 2.7:
                continue
        if profile == "Classic":
            m.pop("at", None)
        candidates.append(m)
    space = {"Fewer": 10, "More": 3, "Style": PROFILES[profile][3]}[density]
    chosen = []
    for m in sorted(candidates, key=lambda m: -m["strength"]):
        a, b = m["start"], min(m["end"], m["start"] + 6)
        if b - a < 0.5 or b <= data["start"]:
            continue
        if any(
            max(a, n["start"]) < min(b, n["end"]) + 0.3 or (m["strength"] < 1000 and abs(a - n["start"]) < space)
            for n in chosen
        ):
            if m["strength"] == 1000:
                raise ValueError("Space manual zooms at least two seconds apart.")
            continue
        chosen.append(dict({k: m[k] for k in ("kind", "at") if k in m}, start=a, end=b))
        if len(chosen) == 8:
            break
    return sorted(chosen, key=lambda m: m["start"])


def make_plan(data, options):
    profile = options["profile"]
    look, colours, font, _, level = PROFILES[profile]
    hook = next(h for h in data["hooks"] if h["name"] == options["opening"])
    duration = data["duration"]
    density = options.get("density", "Style")
    moments = selected_moments(data, profile, options.get("manual", []), density)
    words = []
    for row in options["rows"]:
        raw = " ".join(row["raw"].split())
        if not raw:
            continue
        a, b = float(row["start"]), float(row["end"])
        speaker = row.get("speaker", "Auto")
        if not (0 <= a < b <= duration + 0.05 and len(raw) <= 100 and speaker in SPEAKERS):
            raise ValueError("Check the caption times and text.")
        parts = raw.split()
        for i, part in enumerate(parts):
            t = a + i * (b - a) / len(parts)
            word = dict(raw=part, start=t, end=a + (i + 1) * (b - a) / len(parts))
            if speaker != "Auto":
                word["speaker"] = speaker
            if row.get("accent") or (
                profile != "Classic"
                and (part.endswith("!") or any(abs(t - beat["word"]) < 0.08 for beat in data["beats"]))
            ):
                word["accent"] = True
            if profile != "Classic":
                if any(m.get("at", [0, 0])[1] > 0.55 and m["start"] <= t < m["end"] for m in moments):
                    word["lift"] = True
            words.append(word)
    words.sort(key=lambda w: w["start"])
    changes = sum(
        1
        for i, row in enumerate(options["rows"])
        if i >= len(data["rows"])
        or any(row.get(k) != data["rows"][i].get(k) for k in ("start", "end", "raw"))
        or row.get("accent")
        or row.get("speaker", "Auto") != "Auto"
    )
    keep = keep_story(data, options, hook["range"], words, moments)
    plan = dict(
        keep=keep,
        hook=hook["range"],
        words=words,
        emphasis=moments,
        level_audio=options.get("level", level),
        profile=profile,
        caption_font=options.get("font") or font,
        changes=[
            profile + " edit",
            hook["name"] + (" teaser" if hook["range"] else ""),
            "1 zoom" if len(moments) == 1 else f"{len(moments)} zooms",
            "1 caption edit" if changes == 1 else f"{changes} caption edits",
            "Speech levelled" if options.get("level", level) else "Original sound",
        ],
    )
    if len(keep) > 1:
        plan["changes"].append(
            f"Removed {duration - data['start'] - sum(b - a for a, b in keep):.1f}s of quiet footage"
        )
    if look:
        plan.update(look=look, colours=colours)
    if options.get("look"):
        plan.update(look=options["look"], colours=options["colours"])
    if plan.get("look") in ("Outline", "Neon") and len(data.get("title", "")) > 22:
        plan["look"] = "Stack"
    return plan


def inspect_picture(proxy, words, audio, moments, camera, start, duration):
    """One pass over the small source movie, at four samples/sec. Silence alone cannot justify a cut."""
    cap = cv2.VideoCapture(str(proxy))
    previous = None
    still = []
    changes = []
    try:
        i = 0
        while cap.grab():
            i += 1
            if (i - 1) % 6:
                continue
            ok, frame = cap.retrieve()
            if not ok:
                break
            t = (i - 1) / 24
            gray = cv2.cvtColor(cv2.resize(frame, (144, 256), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
            sound = audio[int(t * 16000) : int((t + 0.25) * 16000)]
            silent = sound.size and np.max(np.abs(sound)) < 0.04
            idle = previous is not None and cv2.absdiff(gray, previous).mean() < 2.5
            clear = not any(w["start"] <= t + 0.5 and w["end"] >= t - 0.3 for w in words)
            if silent and idle and clear and t >= start + 1 and t < duration - 1:
                still.append(t)
            if camera and previous is not None and clear and t >= start + 1:
                before, after = previous[81:], gray[81:]
                at = focus([before, after])
                if at:
                    delta = cv2.absdiff(before, after)
                    peak = float(cv2.resize(delta, (12, 15), interpolation=cv2.INTER_AREA).max())
                    if peak > 75:
                        changes.append((peak, t, at))
            previous = gray
    finally:
        cap.release()
    for peak, t, at in sorted(changes, reverse=True)[:24]:
        if t + 0.6 < duration and not any(m["start"] - 4 <= t <= m["end"] + 4 for m in moments):
            moments.append(
                dict(
                    start=t - 0.15,
                    end=min(duration, t + 1.3),
                    kind="game",
                    at=at,
                    strength=min(5, peak / 30),
                    visual=True,
                )
            )
    moments.sort(key=lambda m: m["start"])
    return stretches(still, moments, 0.25)


def stretches(still, moments, step):
    """Runs of still, silent times (one every `step` seconds) of 2 s or more, away from big moments,
    as [start, end] with a quarter second kept at each side. At most six."""
    gaps = []
    first = None
    for i, t in enumerate(still):
        if first is None:
            first = t
        if i + 1 == len(still) or still[i + 1] - t > step + 0.01:
            if t - first >= 2 and not any(m["start"] < t and m["end"] > first for m in moments):
                gaps.append([first + 0.25, t - 0.25])
            first = None
    return gaps[:6]


def still_stretches(audio, words, motion, start, duration, step, moments=()):
    """The same stretches as inspect_picture finds, from a first cut's own measurements: `motion`, how
    much the whole picture changes every `step` seconds (shorts.motion_profile), and the 16 kHz sound."""
    still = []
    for k, change in enumerate(motion):
        t = k * step
        sound = audio[int(t * 16000):int((t + step) * 16000)]
        silent = sound.size and np.max(np.abs(sound)) < 0.04
        clear = not any(w["start"] <= t + 0.5 and w["end"] >= t - 0.3 for w in words)
        if k and change < 2.5 and silent and clear and start + 1 <= t < duration - 1:
            still.append(t)
    return stretches(still, list(moments), step)


def without_pauses(start, end, pauses, hook, busy):
    """The parts kept when these pauses are cut, never through the teaser or anything in `busy` (words,
    zooms), and always leaving 5 s."""
    cut = []
    for a, b in pauses:
        if hook and a < hook[1] and b > hook[0]:
            continue
        if any(m["start"] < b and m["end"] > a for m in busy):
            continue
        if end - start - sum(y - x for x, y in cut) - (b - a) >= 5:
            cut.append((a, b))
    return [[a, b] for a, b in zip([start] + [y for x, y in cut], [x for x, y in cut] + [end])]


def keep_story(data, options, hook, words, moments):
    pauses = data.get("pauses", []) if options.get("tighten") else []
    return without_pauses(data["start"], data["duration"], pauses, hook, words + moments)
