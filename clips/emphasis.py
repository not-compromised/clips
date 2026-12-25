"""Measure speech levels and camera reactions for short edits.

Times are in seconds within the part of the clip that is kept. Rendering is in shorts.py.
"""
import re

import cv2
import numpy as np

RATE = 48000           # leveled sound
FRAME = 0.02           # seconds per loudness measurement
CHUNK = 1.0            # speech is levelled in stretches no longer than this
MOST_UP, MOST_DOWN = 10.0, 9.0   # dB a stretch may be moved
EVEN = 0.8             # how far toward the common level (1 = completely flat)
TARGET_LUFS = -14.0    # what YouTube and TikTok play at

STEP = 0.1             # seconds per step when looking for big moments
ZOOM_SECONDS = 1.3     # shortest punch-in on the face
BODY_SECONDS = 2.8     # shortest bigger view of the whole person
BODY_JOIN = 3.0        # body moments closer than this are one
ZOOM_LONGEST = 4.0     # longest: held while the moment lasts
ZOOM = 1.35            # how far a face punch-in goes
MAX_ZOOMS = 8          # and about one per 6 s of short: "I just need there to be more involvement" (2026-12-15)
ZOOM_EVERY = 6.0
ZOOM_APART = 3.0
BODY_ALONE = 2.5       # movement this big counts even when nothing is said
BODY_WEIGHT = 1.5      # arms up, hands on the head: what the person asked for most
UP_WEIGHT = 0.5        # and arms over the head on top of that
HOOK_SECONDS = 3.0
HOOK_NOT_BEFORE = 5.0  # a moment this close to the start is its own hook
SURE = 2.2             # how strongly a moment must stand out to be looked at
KEEP = 2.7             # and how big it must be as a whole to be shown bigger (clear ones measured 4.3-5.4, weak ones 2.2-2.6;
                       # 3.0 until 2026-12-15, when the person asked for more zooms and quick cuts)
GAME_ZOOM = 1.3        # how far a punch-in on the game goes
GAME_SECONDS = 1.6     # and how long it holds
GAME_JUMP = 9.0        # dB a game sound must jump over the second before it (a crash, a blast, a kill)
GAME_EVERY = 12.0      # at most one game punch-in per this many seconds

EXCLAIM = {"what", "oh", "god", "holy", "bro", "wait", "dude", "yo", "no", "nah", "damn", "wow",
           "yes", "ah", "ahh", "aah", "whoa", "woah", "omg", "fuck", "shit", "fucking", "insane", "crazy", "stop"}


# ---------------------------------------------------------------- loudness
def frame_db(samples, rate):
    """Loudness of each FRAME, in dB. samples: (n,) or (n, channels)."""
    mono = samples if samples.ndim == 1 else samples.mean(axis=1)
    size = int(rate * FRAME)
    n = len(mono) // size
    if not n:
        return np.zeros(0)
    power = np.square(mono[:n * size].reshape(n, size).astype(np.float64)).mean(axis=1)
    return 10 * np.log10(power + 1e-12)


def speech_spans(words, duration, gap=0.3):
    """Stretches of talking, from the caption words' times."""
    spans = []
    for w in sorted(words, key=lambda w: w["start"]):
        a, b = max(0.0, w["start"] - 0.1), min(duration, w["end"] + 0.15)
        if b <= a:
            continue
        if spans and a - spans[-1][1] <= gap:
            spans[-1][1] = max(spans[-1][1], b)
        else:
            spans.append([a, b])
    return [(a, b) for a, b in spans]


def speech_levels(db, words, duration):
    """[(first frame, frame after the last, level in dB)] for each stretch of speech, none longer than CHUNK."""
    n = len(db)
    chunks = []
    for a, b in speech_spans(words, duration):
        pieces = max(1, int(np.ceil((b - a) / CHUNK)))
        for k in range(pieces):
            i = int((a + (b - a) * k / pieces) / FRAME)
            j = min(n, max(i + 1, int((a + (b - a) * (k + 1) / pieces) / FRAME)))
            if i < n:
                chunks.append((i, j, float(np.percentile(db[i:j], 80))))
    return [c for c in chunks if c[2] > -55]  # a "word" over silence is not a level to follow


def usual_level(chunks):
    """The usual speaking level of speech_levels' stretches: half the talking is louder, half quieter."""
    lengths = np.array([j - i for i, j, _ in chunks], float)
    levels = np.array([c[2] for c in chunks])
    order = np.argsort(levels)
    return float(levels[order][np.searchsorted(np.cumsum(lengths[order]), lengths.sum() / 2)])


def level_gains(db, words, duration, usual=None):
    """A gain in dB for every FRAME: each stretch of speech moved toward the clip's usual speaking
    level; the gaps are never turned up (that would raise noise and game sound). usual: the level to move
    toward when it is not this sound's own (a video of many moments has one for all of them)."""
    n = len(db)
    chunks = speech_levels(db, words, duration)
    if not chunks:
        return np.zeros(n)
    if usual is None:
        usual = usual_level(chunks)
    gain = np.full(n, np.nan)
    for i, j, level in chunks:
        gain[i:j] = np.clip((usual - level) * EVEN, -MOST_DOWN, MOST_UP)
    known = np.flatnonzero(~np.isnan(gain))
    filled = np.interp(np.arange(n), known, gain[known])
    gain = np.where(np.isnan(gain), np.minimum(filled, 0.0), gain)
    window = max(1, int(0.16 / FRAME))
    padded = np.pad(gain, (window, window), mode="edge")
    return np.convolve(padded, np.ones(window) / window, mode="same")[window:-window]


def with_gains(samples, gain, rate=RATE):
    """The sound (n, channels) with a gain in dB for every FRAME put on it, sliding from one to the next."""
    at = (np.arange(len(gain)) + 0.5) * FRAME * rate
    factor = 10 ** (np.interp(np.arange(len(samples)), at, gain) / 20)
    return (samples * factor[:, None]).astype(np.float32)


def level_audio(samples, words, rate=RATE, usual=None):
    """The sound (n, channels) with speech evened out (toward `usual`, see level_gains)."""
    db = frame_db(samples, rate)
    if not len(db):
        return samples
    return with_gains(samples, level_gains(db, words, len(samples) / rate, usual), rate)


def speech_spread(samples, words, rate=RATE):
    """How uneven the talking is: the spread (standard deviation, dB) of its loudness. For checking."""
    db = frame_db(samples, rate)
    levels = []
    for a, b in speech_spans(words, len(samples) / rate, gap=0.1):
        for k in range(int(np.ceil((b - a) / CHUNK))):
            part = db[int((a + k * CHUNK) / FRAME):int(min(b, a + (k + 1) * CHUNK) / FRAME)]
            if len(part) > 5 and np.percentile(part, 80) > -55:
                levels.append(np.percentile(part, 80))
    return float(np.std(levels)) if len(levels) > 1 else 0.0




# ---------------------------------------------------------------- big moments
def cam_track(video, crop, detector, start, end):
    """Per STEP of the cam box, the person's signs of a big moment:
    change: how much the face itself changes (an expression);  mouth: how open the mouth looks;
    shift: how far the head moves (laughing, leaning in);  away: how much moves away from the face
    (arms thrown up, hands on the head, waving);  up: how much moves above the head (arms thrown up)."""
    n = int(np.ceil((end - start) / STEP))
    track = {k: np.zeros(n) for k in ("change", "mouth", "shift", "away", "up")}
    if crop is None:
        return track
    x, y, w, h = crop
    size = (480, int(480 * h / w))
    cap = cv2.VideoCapture(video)
    fps = cap.get(cv2.CAP_PROP_FPS) or 60
    every = max(1, round(fps * STEP))
    previous = previous_cam = previous_centre = None
    i = 0
    detector.setInputSize(size)
    while cap.grab():
        t = i / fps
        i += 1
        if t < start or (i - 1) % every:
            continue
        if t >= end:
            break
        ok, frame = cap.retrieve()
        if not ok:
            break
        cam = cv2.resize(frame[y:y + h, x:x + w], size)
        grey = cv2.cvtColor(cam, cv2.COLOR_BGR2GRAY)
        k = min(n - 1, int(round((t - start) / STEP)))
        small = cv2.resize(grey, (96, int(96 * h / w)), interpolation=cv2.INTER_AREA).astype(np.int16)
        _, faces = detector.detect(cam)
        f = max(faces, key=lambda f: f[2] * f[3]) if faces is not None and len(faces) else None
        if previous_cam is not None:
            moved = np.abs(small - previous_cam)
            if f is not None:  # leave the face (and a margin) out: what is left is the body and arms
                s = 96 / size[0]
                fx, fy, fw, fh = (float(v) * s for v in f[:4])
                top = moved[:max(1, int(fy))]  # above the head: arms thrown up, hands to the head
                track["up"][k] = float(top.mean())
                moved[max(0, int(fy - fh / 4)):int(fy + fh * 1.25), max(0, int(fx - fw / 4)):int(fx + fw * 1.25)] = -1
            rest = moved[moved >= 0]
            track["away"][k] = float(rest.mean()) if rest.size else 0.0
        previous_cam = small
        if f is None:
            previous = previous_centre = None
            continue
        fx, fy, fw, fh = (int(v) for v in f[:4])
        centre = np.array([fx + fw / 2, fy + fh / 2, fw], float)
        if previous_centre is not None:
            track["shift"][k] = float(np.abs(centre - previous_centre).sum())
        previous_centre = centre
        face = grey[max(0, fy):fy + fh, max(0, fx):fx + fw]
        if face.size == 0:
            continue
        face_small = cv2.resize(face, (64, 64)).astype(np.int16)
        if previous is not None:
            track["change"][k] = float(np.abs(face_small - previous).mean())
        previous = face_small
        # Between the mouth corners and a little below: an open mouth shows dark there.
        mx = sorted((f[10], f[12]))
        my = (f[11] + f[13]) / 2
        width = max(4.0, mx[1] - mx[0])
        area = grey[int(max(0, my - 0.12 * width)):int(my + 0.45 * width), int(max(0, mx[0])):int(mx[1])]
        if area.size:
            track["mouth"][k] = float((area < np.median(face) * 0.55).mean())
    cap.release()
    return track


def _standout(values, mask=None, least=1e-3):
    """How far above usual each value is, in spreads (0 when at or below usual, at most 4). least: the
    smallest spread counted, so in a very even clip a tiny bump does not look huge."""
    pool = values[mask] if mask is not None and mask.any() else values[values != 0]
    if len(pool) < 5:
        return np.zeros_like(values)
    middle = np.median(pool)
    spread = max(np.median(np.abs(pool - middle)) * 1.4826, least)
    return np.clip((values - middle) / spread, 0, 4)


def _bigger(values):
    """How many times bigger than usual, as 0 (up to 1.4 times) to 4 (23 times). For movement, whose
    usual amount varies so much between a calm and a lively clip that a spread says little."""
    pool = values[values != 0]
    if len(pool) < 5:
        return np.zeros_like(values)
    usual = max(float(np.median(pool)), 0.5)
    return np.clip(np.log2(np.maximum(values, 1e-6) / usual) - 0.5, 0, 4)


def _smooth(values, steps):
    return np.convolve(values, np.ones(steps) / steps, mode="same")


def score_moments(audio16k, words, track, duration):
    """Per STEP: (how big the moment is, how much of that is the body, whether someone is talking).
    Only the person counts: loudness while no one talks is the game."""
    n = len(track["away"])
    db = frame_db(audio16k, 16000)
    per = int(round(STEP / FRAME))
    loud = np.array([db[k * per:(k + 1) * per].max() if k * per < len(db) else -120 for k in range(n)])
    talking = np.zeros(n, bool)
    blurted = np.zeros(n)
    ordered = sorted(words, key=lambda w: w["start"])
    for at, w in enumerate(ordered):
        i, j = int(w["start"] / STEP), int(np.ceil(w["end"] / STEP))
        talking[i:j] = True
        bare = re.sub(r"[^a-z']", "", w["raw"].lower())
        # "What?!" on its own is an outburst; the "no" in "but no, I got it" is not.
        alone = ((at == 0 or w["start"] - ordered[at - 1]["end"] >= 0.25)
                 or (at == len(ordered) - 1 or ordered[at + 1]["start"] - w["end"] >= 0.25))
        if (bare in EXCLAIM and alone) or w["raw"].rstrip().endswith("!"):
            blurted[i:j] = 1.0
    voice = np.where(talking, _standout(loud, talking, least=1.5), 0.0) + 1.2 * blurted
    face = (0.5 * _standout(track["change"]) + 0.5 * _standout(track["mouth"])
            + 0.4 * np.minimum(_standout(track["shift"]), 2.5))  # turning the chair is not a reaction
    # A gesture is the arms moving while the head stays put. When the head moves as much (leaning in,
    # turning the chair), it is the whole person shifting, not a reaction.
    head = _smooth(_standout(track["shift"]), 3)
    # Arms going up over the head count extra: the person named arms up, hands on the head first.
    up = _bigger(track["up"]) if "up" in track else 0.0
    body = BODY_WEIGHT * (_bigger(track["away"]) + UP_WEIGHT * up) / (1 + 0.5 * np.maximum(head - 1, 0))
    window = max(1, int(round(0.5 / STEP)))
    voice, face, body = _smooth(voice, window), _smooth(face, window), _smooth(body, window)
    return voice + face + body, body, talking


def find_moments(score, body, talking, duration, words, most=MAX_ZOOMS, every=ZOOM_EVERY, apart=ZOOM_APART, keep=KEEP):
    """[(start, end, strength, kind)] in time order: the big moments to emphasise. kind is "body" when
    it is mostly movement away from the face (show the whole person bigger), else "face" (punch in).
    most, every, apart, keep: My style's zoom amount (at most `most`, about one per `every` seconds,
    `apart` seconds apart, and only as big as `keep`)."""
    most = int(min(most, max(2, round(duration / every))))
    picked = []
    for k in np.argsort(score)[::-1]:
        t = k * STEP
        if score[k] < SURE or len(picked) >= most:
            break
        near = slice(max(0, k - 5), k + 6)
        if not (talking[near].any() or body[k] >= BODY_ALONE) or any(abs(t - p) < apart for p, _ in picked):
            continue
        picked.append((t, int(k)))
    out = []
    for t, k in picked:
        kind = "body" if body[k] >= 0.5 * score[k] else "face"
        # Begin as it starts: back to where the score first rose (at most 1 s back).
        a = k
        while a > 0 and k - a < int(1.0 / STEP) and score[a - 1] >= 0.5 * score[k]:
            a -= 1
        start = a * STEP - 0.2
        said = [w["start"] for w in words if start - 0.4 <= w["start"] <= t + 0.1]
        if kind == "face" and said:  # a face punch-in lands with the voice
            start = min(said)
        start = max(0.0, start)
        # Held while it lasts (hands staying on the head), between ZOOM_SECONDS and ZOOM_LONGEST.
        b, quiet = k, 0
        while b + 1 < len(score) and (b + 1) * STEP - start < ZOOM_LONGEST:
            b += 1
            quiet = quiet + 1 if score[b] < 0.35 * score[k] else 0
            if quiet * STEP >= 0.6:
                b -= quiet
                break
        # A pose is often held after the movement (hands staying on the head), so the body view stays longer.
        end = min(duration, max(start + (BODY_SECONDS if kind == "body" else ZOOM_SECONDS), b * STEP + 0.3))
        # How big, as a whole: a long reaction (arms up, then hands on the head) beats a brief one.
        span = score[int(start / STEP):int(min(end, start + HOOK_SECONDS) / STEP) + 1]
        out.append((round(start, 2), round(end, 2), float(span.mean() + 0.25 * score[k]), kind))
    # Fewer and right beats many: a moment that is only a little livelier than the rest is left alone.
    return join_close(sorted(m for m in out if m[2] >= keep))


def game_moments(audio16k, words, duration, quiet_face=None, every=GAME_EVERY):
    """[(start, end, strength, "game")]: the game's sudden loud moments (a crash, a blast, a kill) while
    the person is not talking, each worth a quick punch-in on the game. quiet_face: per STEP, True where
    the cam shows no reaction, so a laugh nobody captioned is not taken for the game."""
    n = int(np.ceil(duration / STEP))
    db = frame_db(audio16k, 16000)
    per = int(round(STEP / FRAME))
    if n < 20 or len(db) < per * 10:
        return []
    loud = np.array([db[k * per:(k + 1) * per].max() if k * per < len(db) else -120.0 for k in range(n)])
    usual = float(np.median(loud))
    before = np.array([loud[max(0, k - 10):k].mean() if k else loud[0] for k in range(n)])
    jump = loud - np.maximum(before, usual)
    talking = np.zeros(n, bool)
    for w in words:
        talking[max(0, int((w["start"] - 0.3) / STEP)):int(np.ceil((w["end"] + 0.3) / STEP))] = True
    ok = (jump >= GAME_JUMP) & (loud > usual + 6) & ~talking
    if quiet_face is not None:
        quiet = np.ones(n, bool)
        quiet[:min(n, len(quiet_face))] = np.asarray(quiet_face, bool)[:n]
        ok &= quiet
    ok[:int(1.0 / STEP)] = False  # the very start is the clip's own opening
    most = max(1, int(duration // every))
    picked = []
    for k in np.argsort(jump)[::-1]:
        if not ok[k] or len(picked) >= most:
            continue
        if all(abs(k - p) * STEP >= 4.0 for p in picked):
            picked.append(int(k))
    out = []
    for k in sorted(picked):
        start = max(0.0, k * STEP - 0.15)
        out.append((round(start, 2), round(min(duration, start + GAME_SECONDS), 2), float(jump[k] / 3), "game"))
    return [m for m in out if m[1] - m[0] >= 0.5]


def join_close(moments):
    """Moments [(start, end, ..., kind)] in time order, with body moments close together made one
    (arms up, hands on the head, then waving is one reaction: the bigger cam must not drop back for a
    second between them; a joined one also counts for more as a hook), and none overlapping."""
    out = []
    for m in moments:
        m = tuple(m)
        if out and out[-1][-1] == "body" and m[-1] == "body" and m[0] - out[-1][1] < BODY_JOIN:
            last = out.pop()
            joined = (last[0], max(last[1], m[1]))
            if len(m) == 4:  # with a strength: the stronger one's, and a little for being longer
                joined += (max(last[2], m[2]) + 0.5,)
            out.append(joined + ("body",))
            continue
        if out and m[0] < out[-1][1] + 0.5:  # never overlapping: the earlier one ends first
            last = out[-1]
            if last[-1] == "body" and m[-1] == "face":
                if m[1] <= last[1]:
                    continue  # a face moment inside the bigger cam adds nothing
                m = (round(last[1] + 0.5, 2),) + m[1:]
                if m[1] - m[0] < 0.5:
                    continue
            else:
                stop = round(m[0] - 0.5, 2)
                if stop - last[0] < 0.3:
                    out.pop()  # too short for a separate punch-in
                else:
                    out[-1] = (last[0], stop) + last[2:]
        out.append(m)
    return out


def pick_hook(moments, words, duration, seconds=HOOK_SECONDS):
    """(start, end) of the moment to show first, `seconds` long, or None: only a clear one from later
    in the clip."""
    later = [m for m in moments if m[0] >= HOOK_NOT_BEFORE and m[-1] in ("face", "body")]
    if not later or duration < 12:
        return None
    start = max(later, key=lambda m: m[2])[0]
    start = min(duration - seconds, max(0.0, start - 0.4))
    for w in words:
        if w["start"] < start < w["end"] and start - w["start"] <= 0.7:
            start = w["start"]
    end = min(duration, start + seconds)
    for w in words:  # never cut a word in half
        if w["start"] < end < w["end"] and w["end"] - start <= seconds + 0.9:
            end = w["end"] + 0.1
    return round(start, 2), round(min(duration, end), 2)
