"""Tell the game's voices apart from the people's, using the game's own on-screen subtitles.

The person's rule (decision 0010): captions carry only them and the people in their Discord or game
chat, never the game. A Twitch clip has one mixed sound track, so the clue used is that games like
GTA print their characters' lines on screen. Speech that matches the text on screen at that moment is
the game; people's voices are never printed there. Windows' built-in text reader does the reading.
Game voices that are not printed on screen are not recognised.
"""
import asyncio
import difflib
import re

import cv2
import numpy as np

STEP = 0.5          # seconds between reads
BAND = (0.82, 0.935, 0.08, 0.92)  # rows and columns where game subtitles sit (GTA: 905-980 of 1080)
SLACK = 1.0         # a line may show a little before or after it is heard


def outlined_text(grey):
    """Black-on-white picture of just the subtitle letters: bright pixels touching a dark outline.
    Games outline their subtitles, so pale ground and sky around them drop out."""
    dark = cv2.dilate((grey < 120).astype("uint8"), np.ones((14, 14), "uint8"))
    letters = (grey > 150) & (dark > 0)
    return np.where(letters, 0, 255).astype("uint8")


def read_screen_text(video, require_engine=False):
    """[(seconds, text)] of what is written where game subtitles sit. Empty if Windows can't read."""
    from winrt.windows.globalization import Language
    from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
    from winrt.windows.media.ocr import OcrEngine
    from winrt.windows.storage.streams import DataWriter

    engine = OcrEngine.try_create_from_language(Language("en-US"))
    if engine is None:
        if require_engine:
            raise RuntimeError("Windows English OCR unavailable")
        return []

    async def read(img):
        writer = DataWriter()
        writer.write_bytes(cv2.cvtColor(img, cv2.COLOR_GRAY2BGRA).tobytes())
        bitmap = SoftwareBitmap.create_copy_from_buffer(writer.detach_buffer(), BitmapPixelFormat.BGRA8,
                                                        img.shape[1], img.shape[0])
        result = await engine.recognize_async(bitmap)
        return " ".join(line.text for line in result.lines)

    async def run():
        cap = cv2.VideoCapture(video)
        fps = cap.get(cv2.CAP_PROP_FPS) or 60
        every = max(1, round(fps * STEP))
        out, i = [], 0
        while cap.grab():
            if i % every == 0:
                ok, frame = cap.retrieve()
                if not ok:
                    break
                h, w = frame.shape[:2]
                band = frame[int(h * BAND[0]):int(h * BAND[1]), int(w * BAND[2]):int(w * BAND[3])]
                grey = cv2.cvtColor(band, cv2.COLOR_BGR2GRAY)
                if grey.shape[1] != 1612:  # the size of the strip in a 1080p clip
                    grey = cv2.resize(grey, None, fx=1612 / grey.shape[1], fy=1612 / grey.shape[1])
                large = cv2.resize(grey, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
                # Read two ways, each kept on its own: as it is (good for faint text) and with only
                # the outlined letters (good over busy scenery).
                for picture in (large, outlined_text(large)):
                    text = await read(picture)
                    if text.strip():
                        out.append((i / fps, text.strip()))
            i += 1
        cap.release()
        return out

    return asyncio.run(run())


def _words(text):
    return re.findall(r"[a-z]+(?:'[a-z]+)?", text.lower().replace("’", "'"))


def _same(a, b):
    return a == b or (len(a) > 2 and difflib.SequenceMatcher(None, a, b).ratio() >= 0.75)


def _run(said, shown):
    """The best close-together match of said words in a shown line: (matches, first, last) as
    positions in `said`. Neighbours in a match may skip at most one word on either side, so common
    words scattered across a long line ("we ... get in ... there") don't add up to a match."""
    best = (0, 0, -1)
    found = {}
    for i, a in enumerate(said):
        for j, b in enumerate(shown):
            if not _same(a, b):
                continue
            score, first = 1, i
            for di in (1, 2):
                for dj in (1, 2):
                    prev = found.get((i - di, j - dj))
                    if prev and prev[0] + 1 > score:
                        score, first = prev[0] + 1, prev[1]
            found[i, j] = (score, first)
            if score > best[0]:
                best = (score, first, i)
    return best


def _sentences(words):
    out, cur = [], []
    for w in words:
        if cur and (w["start"] - cur[-1]["end"] > 0.6 or cur[-1]["raw"].rstrip().endswith((".", "?", "!"))):
            out.append(cur)
            cur = []
        cur.append(w)
    if cur:
        out.append(cur)
    return out


def drop_game_lines(words, screen):
    """Split speech-to-text words into (people's, game's) by comparing with the screen text."""
    if not screen:
        return list(words), []
    groups = _sentences(words)
    game = [set() for _ in groups]  # positions, within each sentence, of words that are the game's
    short = {}  # one to three words, all printed: the game's only if the line is short or a neighbour is
    for g, group in enumerate(groups):
        said, owner = [], []
        for k, w in enumerate(group):
            for token in _words(w["raw"]):
                said.append(token)
                owner.append(k)
        if not said:
            continue
        lines = []
        for t, text in screen:
            if group[0]["start"] - SLACK <= t <= group[-1]["end"] + SLACK:
                line = _words(text)  # the same line is read many times; keep each once
                if line and (not lines or difflib.SequenceMatcher(None, lines[-1], line).ratio() < 0.8):
                    lines.append(line)
        candidates = lines + [x + y for x, y in zip(lines, lines[1:])]  # a sentence can span two lines
        matches = [(_run(said, line), line) for line in candidates]
        if not matches:
            continue
        (score, first, last), line = max(matches, key=lambda m: (m[0][0], -len(m[1])))
        everything = set(range(len(group)))
        if len(said) <= 3:
            if score == len(said):
                short[g] = len(line) <= len(said) + 2
        elif abs(len(line) - len(said)) <= 2 and score >= 3 and score >= 0.5 * len(said):
            game[g] = everything  # the sentence is that line, with a few words misheard
        elif score >= 4:  # a game line, perhaps inside a longer stretch of talk: keep what is around it
            lo, hi = owner[first], owner[last]
            # One or two words left at an edge are that same line, read or heard badly.
            lo = 0 if lo <= 2 else lo
            hi = len(group) - 1 if len(group) - 1 - hi <= 2 else hi
            game[g] = set(range(lo, hi + 1))
    for g, short_line in short.items():
        beside = (g > 0 and game[g - 1]) or (g + 1 < len(groups) and game[g + 1])
        if beside or (short_line and len(groups[g]) > 1):
            game[g] = set(range(len(groups[g])))
    people = [w for g, group in enumerate(groups) for k, w in enumerate(group) if k not in game[g]]
    games = [w for g, group in enumerate(groups) for k, w in enumerate(group) if k in game[g]]
    return people, games
