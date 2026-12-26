"""Talking instead of typing: the microphones Windows offers, a recording from the one the person
chose in Settings, and the words in it. The sound and the words never leave this PC.

Recording is the bundled FFmpeg reading the microphone (DirectShow), so Clips needs no sound package
of its own. Measured 2026-12-26 on the gaming PC, a 13 s spoken note, 4 threads: small.en 2.5 s,
large-v3-turbo 7 s, large-v3 12.5 s. So notes get the small model (about 480 MB, downloaded once)
and the caption models stay for captions. The same note took 4 s at below-normal priority and 12 s
at the lowest, with nothing else running, so priority is lowered only while live."""
import contextlib
import json
import os
import re
import subprocess
import threading
import time
import uuid

import numpy as np

import shorts

RATE = 16000
CHUNK = RATE * 2 // 10   # bytes in a tenth of a second: 16-bit, one channel
LONGEST = 180            # seconds; a note is a few sentences, and a forgotten recording must end
TAIL = 0.3               # seconds recorded after Stop: the microphone hands sound over a little late
SILENT = 0.0001          # a whole recording below this had no sound in it at all: a virtual microphone
                         # whose other end is down gives exact silence (2026-11-28), a real one in a
                         # quiet room about 0.001 (2026-12-26)
NORMAL = 0x00000020      # NORMAL_PRIORITY_CLASS
_models = {}             # the notes' own small model once loaded, kept so the next note doesn't wait
_getting = {}            # name -> "loading" or "downloading", while get_ready's thread is at it
_one_listen = threading.Lock()


# ---------------------------------------------------------------- settings
def read_settings(path):
    """What Settings saved. A missing or unreadable file is no settings; it is never written here."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def chosen(path):
    """The microphone picked in Settings, {"id", "name"}, or None."""
    voice = read_settings(path).get("voice")
    mic = voice.get("mic") if isinstance(voice, dict) else None
    if isinstance(mic, dict) and isinstance(mic.get("id"), str) and isinstance(mic.get("name"), str) and mic["id"]:
        return {"id": mic["id"], "name": mic["name"]}
    return None


def choose(path, mic):
    """Saves the microphone; everything else in the file stays."""
    data = read_settings(path)
    voice = data.get("voice") if isinstance(data.get("voice"), dict) else {}
    data["voice"] = dict(voice, mic={"id": mic["id"], "name": mic["name"]})
    os.makedirs(os.path.dirname(path), exist_ok=True)
    temp = os.path.join(os.path.dirname(path), uuid.uuid4().hex + ".tmp")
    try:
        with open(temp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.remove(temp)


# ---------------------------------------------------------------- microphones
def parse_mics(listing):
    """The microphones in FFmpeg's DirectShow device list: [{"id", "name"}], in Windows' order.
    The id is the device's own address, which FFmpeg calls its alternative name. A recording is
    started by it and never by the name: a name may hold a colon ("Elgato Wave:3"), which FFmpeg
    reads as the end of the name, and two devices may share one."""
    mics, name = [], None
    for line in listing.splitlines():
        device = re.search(r'"(.+)" \((audio|video|none)\)\s*$', line)
        if device:
            name = device.group(1) if device.group(2) == "audio" else None
            continue
        address = re.search(r'Alternative name "(.+)"\s*$', line)
        if address and name:
            mics.append({"id": address.group(1), "name": name})
            name = None
    return mics


def mics():
    """The microphones Windows offers now. None when they can't be listed (not Windows, no FFmpeg)."""
    if not shorts.WINDOWS:
        return None
    try:
        p = subprocess.run([shorts.tool("ffmpeg"), "-hide_banner", "-list_devices", "true", "-f", "dshow", "-i", "dummy"],
                           capture_output=True, creationflags=shorts.NO_WINDOW, timeout=20)
    except (OSError, RuntimeError, subprocess.TimeoutExpired):
        return None
    return parse_mics(p.stderr.decode("utf-8", "replace"))


def find(mic, offered):
    """The chosen microphone among those offered now: by its address, else by its name (Windows gives
    a device a new address when its driver is put in again). None: not plugged in."""
    if not mic:
        return None
    for key in ("id", "name"):
        for m in offered or []:
            if m[key] == mic[key]:
                return m
    return None


def loudness(chunk):
    """0 to 1: the loudest moment in a piece of 16-bit sound."""
    samples = np.frombuffer(chunk[:len(chunk) // 2 * 2], dtype=np.int16)
    return float(np.abs(samples.astype(np.int32)).max()) / 32768 if samples.size else 0.0


class Recording:
    """One recording from one microphone, from start() until stop() hands back the sound."""

    def __init__(self, mic, start=None):
        self.mic = mic
        self.level = 0.0       # the last tenth of a second, 0 to 1, for the meter
        self.loudest = 0.0
        self.error = ""
        self._chunks = []
        self._started = time.time()
        self._heard = threading.Event()
        self._proc = (start or self._ffmpeg)(mic["id"])
        self._reader = threading.Thread(target=self._read, daemon=True)
        self._reader.start()

    @staticmethod
    def _ffmpeg(mic_id):
        return subprocess.Popen(
            [shorts.tool("ffmpeg"), "-hide_banner", "-loglevel", "error", "-f", "dshow", "-audio_buffer_size", "50",
             "-i", "audio=" + mic_id, "-ac", "1", "-ar", str(RATE), "-f", "s16le", "-flush_packets", "1", "-"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=shorts.NO_WINDOW)

    def _read(self):
        out, most = self._proc.stdout, LONGEST * RATE * 2
        try:
            while sum(map(len, self._chunks)) < most:
                chunk = out.read(CHUNK)
                if not chunk:
                    break
                self._chunks.append(chunk)
                self.level = loudness(chunk)
                self.loudest = max(self.loudest, self.level)
                self._heard.set()
        except (OSError, ValueError):
            pass
        self.level = 0.0
        self._heard.set()

    def wait_for_sound(self, seconds=5):
        """True once the microphone is giving sound. False: it could not be opened; error says so."""
        self._heard.wait(seconds)
        if self._chunks:
            return True
        self._end()
        self.error = f"Clips can't hear {self.mic['name']}. Check it is plugged in, or pick another microphone in Settings."
        return False

    @property
    def seconds(self):
        return sum(map(len, self._chunks)) / (RATE * 2)

    @property
    def on(self):
        return self._reader.is_alive()

    def _end(self):
        p = self._proc
        try:
            p.stdin.write(b"q")  # FFmpeg's own way to finish: it hands over what it has and leaves
            p.stdin.flush()
        except (OSError, ValueError):
            pass
        try:
            p.wait(2)
        except subprocess.TimeoutExpired:
            p.kill()
        self._reader.join(2)
        for pipe in (p.stdin, p.stdout, p.stderr):
            try:
                pipe.close()
            except (OSError, ValueError):
                pass

    def stop(self):
        """Ends the recording and gives its sound, as numbers from -1 to 1 at 16 kHz."""
        if self.on:
            time.sleep(TAIL)
        self._end()
        data = b"".join(self._chunks)
        return np.frombuffer(data[:len(data) // 2 * 2], dtype=np.int16).astype(np.float32) / 32768


# ---------------------------------------------------------------- the words
class NoModel(Exception):
    """No speech model is on this PC yet, and none could be downloaded."""


def model_name(language):
    """The speech model for notes: the small English one, or the small one for every language."""
    return "small.en" if language == "en" else "small"


def _load(name, models, download=False):
    from faster_whisper import WhisperModel
    return WhisperModel(name, device="cpu", compute_type="int8", cpu_threads=shorts.speech_threads(),
                        download_root=models, local_files_only=not download)


def get_ready(name, models, may_download, load=_load):
    """Started when the person starts talking, so the model is loaded by the time they stop. The
    first time, it is downloaded (once, in the background) when may_download() says the internet is
    free for it; until it is there, notes use a caption model already on this PC."""
    if name in _models or name in _getting:
        return None
    _getting[name] = "loading"

    def run():
        try:
            try:
                model = load(name, models)
            except Exception:
                if not may_download():
                    return
                _getting[name] = "downloading"
                model = load(name, models, download=True)
            _models[name] = model
        except Exception:
            pass  # no internet: the next note tries again
        finally:
            _getting.pop(name, None)

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    return thread


def model_for(name, models, load=_load):
    """The notes' model once it is on this PC. Until then the faster caption model, else the careful
    one, loaded for this note only: they are big (1 GB and more), and the window never keeps one
    while the person plays. A PC with neither waits for the download."""
    while _getting.get(name) == "loading":
        time.sleep(0.05)
    if name in _models:
        return _models[name]
    for other in (shorts.WHISPER_MODEL, shorts.CAPTION_MODEL):
        try:
            return load(other, models)
        except Exception:
            continue
    while name in _getting:
        time.sleep(0.2)
    if name in _models:
        return _models[name]
    raise NoModel(name)


@contextlib.contextmanager
def gently(live):
    """One note at a time. While live the game keeps the PC (the rule for making shorts): loading a
    model and writing the words run at below-normal priority, and take a little longer."""
    lower = live and shorts.WINDOWS
    with _one_listen:
        if lower:
            shorts.set_priority(shorts.BELOW_NORMAL)
        try:
            yield
        finally:
            if lower:
                shorts.set_priority(NORMAL)


def words(sound, model, language="en", names=None):
    """What was said, as one piece of text. "" when nobody spoke."""
    if sound.size < RATE // 4:
        return ""
    hints = {"hotwords": names} if names else {}
    segments, _ = model.transcribe(sound, language=language, beam_size=5, vad_filter=True,
                                   condition_on_previous_text=False, **hints)
    said = [s.text.strip() for s in segments if not shorts.doubtful(s, names or "")]
    return re.sub(r"\s+", " ", " ".join(said)).strip()
