"""Tell the game's voices apart from the people's, using the game's own on-screen subtitles.

The person's rule (decision 0010): captions carry only them and the people in their Discord or game
chat, never the game. A Twitch clip has one mixed sound track, so the clue used is that games like
GTA print their characters' lines on screen. Speech that matches the text on screen at that moment is
the game; people's voices are never printed there. Windows' built-in text reader does the reading
on Windows; elsewhere a small English text-recognition model in `ocr/` does it, on the processor.
Game voices that are not printed on screen are not recognised.
"""
import asyncio
import difflib
import os
import re
import sys

import cv2
import numpy as np

WINDOWS = sys.platform == "win32"
STEP = 0.5          # seconds between reads
BAND = (0.82, 0.935, 0.08, 0.92)  # rows and columns where game subtitles sit (GTA: 905-980 of 1080)
SLACK = 1.0         # a line may show a little before or after it is heard


def outlined_text(grey):
    """Black-on-white picture of just the subtitle letters: bright pixels touching a dark outline.
    Games outline their subtitles, so pale ground and sky around them drop out."""
    dark = cv2.dilate((grey < 120).astype("uint8"), np.ones((14, 14), "uint8"))
    letters = (grey > 150) & (dark > 0)
    return np.where(letters, 0, 255).astype("uint8")


OCR_MODEL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ocr", "en_PP-OCRv3_rec_infer.onnx")
LINE_HEIGHT = (24, 160)  # a subtitle line's height in the doubled strip, in pixels
LINE_GAP = 6             # rows without letters that still belong to the same line


class NoReader(RuntimeError):
    """No text reader on this computer: game voices can't be told apart."""


def pictures(video, window=None):
    """(seconds, the subtitle strip doubled in size) every STEP seconds of the video, or of `window`
    (start, end) seconds of it."""
    cap = cv2.VideoCapture(video)
    fps = cap.get(cv2.CAP_PROP_FPS) or 60
    every = max(1, round(fps * STEP))
    i, last = 0, None
    if window:
        i = int(round(window[0] * fps / every)) * every  # on the same STEP grid as the whole video
        last = window[1] * fps
        cap.set(cv2.CAP_PROP_POS_FRAMES, i)
    try:
        while (last is None or i <= last) and cap.grab():
            if i % every == 0:
                ok, frame = cap.retrieve()
                if not ok:
                    break
                h, w = frame.shape[:2]
                band = frame[int(h * BAND[0]):int(h * BAND[1]), int(w * BAND[2]):int(w * BAND[3])]
                grey = cv2.cvtColor(band, cv2.COLOR_BGR2GRAY)
                if grey.shape[1] != 1612:  # the size of the strip in a 1080p clip
                    grey = cv2.resize(grey, None, fx=1612 / grey.shape[1], fy=1612 / grey.shape[1])
                yield i / fps, cv2.resize(grey, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
            i += 1
    finally:
        cap.release()


def text_lines(letters):
    """(top, bottom, left, right) of each line of letters in a True-where-letters picture."""
    rows = letters.sum(axis=1) > 12
    runs, start, gap = [], None, 0
    for y, on in enumerate(list(rows) + [False] * (LINE_GAP + 1)):
        if on:
            start, gap = (y if start is None else start), 0
        elif start is not None:
            gap += 1
            if gap > LINE_GAP:
                runs.append((start, y - gap + 1))
                start, gap = None, 0
    boxes = []
    for top, bottom in runs:
        height = bottom - top
        if not LINE_HEIGHT[0] <= height <= LINE_HEIGHT[1]:
            continue
        strokes = letters[top:bottom].sum(axis=0) > max(3, height // 12)  # letters, not a thin edge
        if not strokes.any():
            continue
        middle = centre_words(np.flatnonzero(strokes), height, letters.shape[1])
        if middle is None:
            continue
        left, right = middle
        pad = height // 2
        boxes.append((max(0, top - 4), min(letters.shape[0], bottom + 4),
                      max(0, left - pad), min(letters.shape[1], right + pad)))
    return boxes


def centre_words(cols, height, width):
    """(left, right) of the run of words across the middle, or None. Subtitles are centred; the map,
    chat and other writing at the sides are further off than the space between words."""
    pieces, start = [], cols[0]
    for a, b in zip(cols, cols[1:]):
        if b - a > 1.5 * height:
            pieces.append((start, a))
            start = b
    pieces.append((start, cols[-1]))
    middle = width / 2
    return next((p for p in pieces if p[0] - height <= middle <= p[1] + height), None)


class OnnxReader:
    """PaddleOCR's English line reader (PP-OCRv3, Apache-2.0) through onnxruntime, on the processor."""

    HEIGHT = 48

    def __init__(self, model=None):
        try:
            import onnxruntime
            options = onnxruntime.SessionOptions()
            options.log_severity_level = 3
            self.session = onnxruntime.InferenceSession(model or OCR_MODEL, options, providers=["CPUExecutionProvider"])
        except Exception as e:
            raise NoReader(f"no text reader ({e.__class__.__name__}: {e})") from e
        chars = self.session.get_modelmeta().custom_metadata_map["character"].splitlines()
        self.chars = [""] + chars + [" "]
        self.input = self.session.get_inputs()[0].name

    def line(self, grey):
        h, w = grey.shape
        width = max(self.HEIGHT, int(round(w * self.HEIGHT / h)))
        img = cv2.resize(cv2.cvtColor(grey, cv2.COLOR_GRAY2BGR), (width, self.HEIGHT)).astype(np.float32)
        x = ((img / 255.0 - 0.5) / 0.5).transpose(2, 0, 1)[np.newaxis]
        best = self.session.run(None, {self.input: x})[0][0].argmax(axis=1)
        keep = (best != 0) & np.concatenate(([True], best[1:] != best[:-1]))
        return "".join(self.chars[k] for k in best[keep] if k < len(self.chars)).strip()

    def __call__(self, large):
        """The text in the subtitle strip, read two ways: as it is and with only the outlined letters."""
        shown = outlined_text(large)
        boxes = text_lines(shown == 0) or text_lines(large > 200)
        out = []
        for picture in (large, shown):
            text = " ".join(t for t in (self.line(picture[a:b, c:d]) for a, b, c, d in boxes) if t)
            if text:
                out.append(text)
        return out


def read_screen_text(video, require_engine=False, window=None):
    """[(seconds, text)] of what is written where game subtitles sit, in all the video or `window`
    (start, end) seconds of it. Empty if Windows can't read. Off Windows, raises NoReader when there is
    no reader, so that is never silent."""
    if not WINDOWS:
        reader = OnnxReader()
        return [(t, text) for t, large in pictures(video, window) for text in reader(large)]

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
        out = []
        for t, large in pictures(video, window):
            # Read two ways, each kept on its own: as it is (good for faint text) and with only
            # the outlined letters (good over busy scenery).
            for picture in (large, outlined_text(large)):
                text = await read(picture)
                if text.strip():
                    out.append((t, text.strip()))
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
