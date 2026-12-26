"""Tests for talking instead of typing: the microphones Clips offers, the one Settings keeps, what a
recording hands back, which speech model a note gets, and what the window is told when it goes wrong.
Same rules as test_clips.py: no internet, no FFmpeg, no speech model, no window, no microphone."""
import contextlib
import json
import os
import subprocess
import sys
import time
import types
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np  # noqa: E402

import app  # noqa: E402
import shorts  # noqa: E402
import voice  # noqa: E402
from test_features import Stubbed  # noqa: E402

# What the bundled FFmpeg printed on a PC with a camera, three microphones and a mic with a colon in
# its name (2026-12-26; the addresses shortened).
LISTING = r'''[in#0 @ 000002ab11885940] "Virtual Camera" (video)
[in#0 @ 000002ab11885940]   Alternative name "@device_pnp_\\?\root#media#0000#{65e8773d}\{45ab5b3b}"
[in#0 @ 000002ab11885940] "OBS Virtual Camera" (none)
[in#0 @ 000002ab11885940]   Alternative name "@device_sw_{860BB310}\{A3FCE0F5}"
[in#0 @ 000002ab11885940] "Wave Cast (Elgato Virtual Audio for Wave Cast)" (audio)
[in#0 @ 000002ab11885940]   Alternative name "@device_cm_{33D9A762}\wave_{5C8C5DEC}"
[in#0 @ 000002ab11885940] "Mic In (Elgato Wave:3 MK.2)" (audio)
[in#0 @ 000002ab11885940]   Alternative name "@device_cm_{33D9A762}\wave_{20BB2F18}"
[in#0 @ 000002ab11885940] "Microphone (Realtek(R) Audio)" (audio)
[in#0 @ 000002ab11885940]   Alternative name "@device_cm_{33D9A762}\wave_{3744C07D}"
Error opening input file dummy.
'''
WAVE_CAST = {"id": r"@device_cm_{33D9A762}\wave_{5C8C5DEC}", "name": "Wave Cast (Elgato Virtual Audio for Wave Cast)"}
WAVE_3 = {"id": r"@device_cm_{33D9A762}\wave_{20BB2F18}", "name": "Mic In (Elgato Wave:3 MK.2)"}
REALTEK = {"id": r"@device_cm_{33D9A762}\wave_{3744C07D}", "name": "Microphone (Realtek(R) Audio)"}

# A stand-in for FFmpeg reading a microphone: a real program that writes sound to its output a tenth
# of a second at a time and leaves when it is sent "q", as FFmpeg does.
MIC = r'''
import sys, time, threading, numpy as np
seconds, loud = float(sys.argv[1]), float(sys.argv[2])
tone = (np.sin(np.arange(1600) * 2 * np.pi * 440 / 16000) * loud * 32767).astype("<i2").tobytes()
threading.Thread(target=lambda: (sys.stdin.buffer.read(1), sys.stdout.buffer.flush(), __import__("os")._exit(0)), daemon=True).start()
for _ in range(int(seconds * 10)):
    sys.stdout.buffer.write(tone); sys.stdout.buffer.flush(); time.sleep(0.02)
time.sleep(30)
'''


def microphone(seconds=1.0, loud=0.5):
    return lambda mic_id: subprocess.Popen([sys.executable, "-c", MIC, str(seconds), str(loud)], stdin=subprocess.PIPE,
                                           stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def unplugged(mic_id):
    return subprocess.Popen([sys.executable, "-c", "import sys; sys.exit(1)"], stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE)


class Microphones(unittest.TestCase):
    def test_only_microphones_are_offered_each_with_its_own_address(self):
        self.assertEqual(voice.parse_mics(LISTING), [WAVE_CAST, WAVE_3, REALTEK])
        self.assertEqual(voice.parse_mics("Error opening input file dummy.\n"), [])

    def test_the_chosen_microphone_is_found_again_after_windows_gives_it_a_new_address(self):
        offered = voice.parse_mics(LISTING)
        self.assertEqual(voice.find(REALTEK, offered), REALTEK)
        moved = dict(REALTEK, id=r"@device_cm_{33D9A762}\wave_{AFTER-A-DRIVER-UPDATE}")
        self.assertEqual(voice.find(moved, offered), REALTEK)
        self.assertIsNone(voice.find({"id": "gone", "name": "A headset that was unplugged"}, offered))
        self.assertIsNone(voice.find(None, offered))
        self.assertIsNone(voice.find(REALTEK, None))


class Settings(Stubbed):
    def test_the_microphone_is_kept_and_other_settings_stay(self):
        path = os.path.join(self.tmp.name, "state", "settings.json")
        self.assertIsNone(voice.chosen(path))
        os.makedirs(os.path.dirname(path))
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"later": {"setting": 1}, "voice": {"other": True}}, f)
        voice.choose(path, WAVE_3)
        self.assertEqual(voice.chosen(path), WAVE_3)
        with open(path, encoding="utf-8") as f:
            self.assertEqual(json.load(f), {"later": {"setting": 1}, "voice": {"other": True, "mic": WAVE_3}})
        self.assertEqual(os.listdir(os.path.dirname(path)), ["settings.json"])

    def test_a_settings_file_that_cant_be_read_means_no_microphone_chosen(self):
        path = os.path.join(self.tmp.name, "settings.json")
        for text in ("{not json", "[]", '{"voice": "x"}', '{"voice": {"mic": {"id": "", "name": "n"}}}'):
            with open(path, "w", encoding="utf-8") as f:
                f.write(text)
            self.assertIsNone(voice.chosen(path), text)


class Recordings(unittest.TestCase):
    def test_a_recording_hands_back_what_the_microphone_heard(self):
        rec = voice.Recording(REALTEK, start=microphone(seconds=1.0, loud=0.5))
        self.assertTrue(rec.wait_for_sound())
        for _ in range(100):
            if rec.seconds >= 1.0:
                break
            time.sleep(0.05)
        self.assertTrue(rec.on)
        sound = rec.stop()
        self.assertFalse(rec.on)
        self.assertEqual(sound.size, voice.RATE)  # all of the second, nothing cut off by stopping
        self.assertEqual(sound.dtype, np.float32)
        self.assertAlmostEqual(float(np.abs(sound).max()), 0.5, places=2)
        self.assertAlmostEqual(rec.loudest, 0.5, places=2)
        self.assertIsNotNone(rec._proc.poll())  # the program reading the microphone has left

    def test_a_microphone_that_cant_be_opened_is_named(self):
        rec = voice.Recording(WAVE_3, start=unplugged)
        self.assertFalse(rec.wait_for_sound())
        self.assertIn("Mic In (Elgato Wave:3 MK.2)", rec.error)
        self.assertIn("Settings", rec.error)
        self.assertEqual(rec.stop().size, 0)

    def test_the_microphone_is_opened_by_its_address_never_by_a_name_with_a_colon(self):
        seen, real = [], subprocess.Popen
        self.addCleanup(setattr, subprocess, "Popen", real)
        self.addCleanup(setattr, shorts, "tool", shorts.tool)
        shorts.tool = lambda name: name
        subprocess.Popen = lambda args, **kw: seen.append(args) or real(
            [sys.executable, "-c", "import sys; sys.exit(1)"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        voice.Recording(WAVE_3).stop()
        self.assertEqual(seen[0][seen[0].index("-i") + 1], "audio=" + WAVE_3["id"])

    def test_loudness_is_the_loudest_moment(self):
        quiet = np.zeros(1600, "<i2")
        self.assertEqual(voice.loudness(quiet.tobytes()), 0.0)
        quiet[800] = -16384
        self.assertEqual(voice.loudness(quiet.tobytes()), 0.5)
        self.assertEqual(voice.loudness(b""), 0.0)


class Segment(types.SimpleNamespace):
    def __init__(self, text, **kw):
        super().__init__(text=text, **{"no_speech_prob": 0.01, "avg_logprob": -0.2, "compression_ratio": 1.2, **kw})


class Model:
    def __init__(self, *segments):
        self.segments, self.asked = segments, None

    def transcribe(self, sound, **kw):
        self.asked = kw
        return iter(self.segments), None


class Words(unittest.TestCase):
    def setUp(self):
        self.addCleanup(setattr, shorts, "set_priority", shorts.set_priority)
        self.levels = []
        shorts.set_priority = self.levels.append
        self.sound = np.ones(voice.RATE * 2, np.float32)

    def test_what_was_said_is_one_piece_of_text_without_what_speech_to_text_made_up(self):
        model = Model(Segment(" Cut the first five seconds. "), Segment("Thanks for watching!"),
                      Segment(" Zoom in on\nmy face.", avg_logprob=-0.3), Segment("la la la", avg_logprob=-1.4))
        self.assertEqual(voice.words(self.sound, model, "en", "Skippy, Cal"), "Cut the first five seconds. Zoom in on my face.")
        self.assertEqual(model.asked["hotwords"], "Skippy, Cal")
        self.assertEqual(model.asked["language"], "en")

    def test_nothing_said_is_no_words_and_the_model_is_not_asked(self):
        model = Model(Segment("you"))
        self.assertEqual(voice.words(np.zeros(100, np.float32), model), "")
        self.assertIsNone(model.asked)

    @unittest.skipUnless(shorts.WINDOWS, "the window, and so talking, is Windows only")
    def test_while_live_the_game_keeps_the_pc_and_offline_the_words_come_at_full_speed(self):
        with voice.gently(False):
            self.assertEqual(self.levels, [])
        with self.assertRaises(OSError), voice.gently(True):
            self.assertEqual(self.levels, [shorts.BELOW_NORMAL])
            raise OSError("the model broke")
        self.assertEqual(self.levels, [shorts.BELOW_NORMAL, voice.NORMAL])  # put back, whatever happened


class Models(unittest.TestCase):
    def setUp(self):
        for name in ("_models", "_getting"):
            self.addCleanup(setattr, voice, name, getattr(voice, name))
            setattr(voice, name, {})
        self.on_disk, self.downloaded = set(), []

    def load(self, name, models, download=False):
        if download:
            self.downloaded.append(name)
            self.on_disk.add(name)
        if name not in self.on_disk:
            raise OSError("not on this PC")
        return "the " + name + " model"

    def ready(self, may_download):
        thread = voice.get_ready("small.en", "models", lambda: may_download, load=self.load)
        if thread:
            thread.join(5)

    def test_notes_use_the_small_english_model_or_the_small_one_for_other_languages(self):
        self.assertEqual(voice.model_name("en"), "small.en")
        self.assertEqual(voice.model_name("de"), "small")
        self.assertEqual(voice.model_name(None), "small")

    def test_the_first_note_downloads_the_small_model_and_later_ones_reuse_it(self):
        self.on_disk = {shorts.WHISPER_MODEL}
        self.ready(may_download=True)
        self.assertEqual(self.downloaded, ["small.en"])
        self.assertEqual(voice.model_for("small.en", "models", load=self.load), "the small.en model")
        self.ready(may_download=True)
        self.assertEqual(self.downloaded, ["small.en"])

    def test_nothing_is_downloaded_while_live_and_the_caption_model_writes_the_note(self):
        self.on_disk = {shorts.WHISPER_MODEL, shorts.CAPTION_MODEL}
        self.ready(may_download=False)
        self.assertEqual(self.downloaded, [])
        self.assertEqual(voice.model_for("small.en", "models", load=self.load), f"the {shorts.WHISPER_MODEL} model")
        self.on_disk = {shorts.CAPTION_MODEL}
        self.assertEqual(voice.model_for("small.en", "models", load=self.load), f"the {shorts.CAPTION_MODEL} model")

    def test_a_big_caption_model_that_stood_in_is_never_kept_in_the_window(self):
        # Found in review, 2026-12-26: it stayed loaded (1 GB and more) until Clips closed, while the person played.
        self.on_disk = {shorts.WHISPER_MODEL}
        self.ready(may_download=False)
        voice.model_for("small.en", "models", load=self.load)
        self.assertEqual(voice._models, {})
        self.ready(may_download=True)
        voice.model_for("small.en", "models", load=self.load)
        self.assertEqual(list(voice._models), ["small.en"])

    def test_a_pc_with_no_speech_model_and_no_download_says_so(self):
        self.ready(may_download=False)
        with self.assertRaises(voice.NoModel):
            voice.model_for("small.en", "models", load=self.load)


class Heard:
    """A recording that has ended, for what the window does with it."""
    def __init__(self, mic, loudest=0.4):
        self.mic, self.loudest, self.error, self.on = mic, loudest, "", True
        self.level, self.seconds = loudest, 2.4

    def wait_for_sound(self, seconds=5):
        return True

    def stop(self):
        self.on = False
        return np.ones(voice.RATE * 2, np.float32)


class Talking(Stubbed):
    """What the window is told: Api.settings, set_mic, voice_start, voice_level, voice_stop."""

    def setUp(self):
        super().setUp()
        self.offered = [WAVE_CAST, WAVE_3, REALTEK]
        self.said = "Open on the crash."
        self.models, self.gentle, self.may_download = [], [], []

        def get_ready(name, models, may_download):
            self.models.append(name)
            self.may_download.append(may_download())

        @contextlib.contextmanager
        def gently(live):
            self.gentle.append(live)
            yield

        self.stub(voice, mics=lambda: self.offered, Recording=Heard, get_ready=get_ready, gently=gently,
                  model_for=lambda name, *a, **k: name, words=lambda sound, model, language="en", names=None: self.said)
        self.stub(app, _voice={"rec": None}, SETTINGS=None)
        self.stub(shorts, is_live=lambda: False)
        self.stub(shorts, CAPTION_NAMES=os.path.join(self.tmp.name, "state", "caption names.txt"))
        self.api = app.Api()

    def test_talking_before_a_microphone_is_chosen_sends_the_person_to_settings(self):
        self.assertEqual(self.api.settings(), {"ok": True, "mics": self.offered, "mic": None, "missing": False, "problem": ""})
        r = self.api.voice_start()
        self.assertEqual((r["ok"], r["choose"]), (False, True))
        self.assertIn("Pick the microphone", r["error"])

    def test_the_chosen_microphone_is_remembered_and_listened_to(self):
        r = self.api.set_mic(REALTEK["id"])
        self.assertEqual((r["ok"], r["mic"], r["missing"]), (True, REALTEK, False))
        self.assertEqual(app.Api().settings()["mic"], REALTEK)
        self.assertEqual(self.api.voice_start(), {"ok": True, "mic": REALTEK["name"]})
        self.assertEqual(self.api.voice_level(), {"on": True, "level": 0.4, "seconds": 2})
        self.assertEqual(self.api.voice_stop(), {"ok": True, "text": "Open on the crash."})
        self.assertEqual(self.api.voice_level(), {"on": False, "level": 0, "seconds": 0})
        self.assertEqual(self.models, ["small.en"])

    def test_a_microphone_that_is_no_longer_plugged_in_is_named(self):
        self.api.set_mic(WAVE_3["id"])
        self.offered = [WAVE_CAST, REALTEK]
        s = self.api.settings()
        self.assertEqual((s["mic"], s["missing"]), (WAVE_3, True))
        r = self.api.voice_start()
        self.assertEqual((r["ok"], r["choose"]), (False, True))
        self.assertIn("Mic In (Elgato Wave:3 MK.2) isn't plugged in", r["error"])
        self.assertFalse(self.api.set_mic(WAVE_3["id"])["ok"])

    def test_a_microphone_that_gave_no_sound_at_all_is_named_and_nothing_is_written(self):
        self.api.set_mic(WAVE_CAST["id"])
        self.stub(voice, Recording=lambda mic: Heard(mic, loudest=0.0))
        self.api.voice_start()
        r = self.api.voice_stop()
        self.assertEqual((r["ok"], r["choose"]), (False, True))
        self.assertIn("Wave Cast (Elgato Virtual Audio for Wave Cast) gave no sound at all", r["error"])

    def test_no_words_thrown_away_words_and_a_stop_with_nothing_recording(self):
        self.api.set_mic(REALTEK["id"])
        self.assertFalse(self.api.voice_stop()["ok"])
        self.api.voice_start()
        self.assertEqual(self.api.voice_stop(keep=False), {"ok": True, "text": ""})
        self.said = ""
        self.api.voice_start()
        r = self.api.voice_stop()
        self.assertFalse(r["ok"])
        self.assertIn("heard no words", r["error"])

    def test_while_live_or_when_twitch_cant_be_asked_nothing_is_downloaded_and_the_game_keeps_the_pc(self):
        self.api.set_mic(REALTEK["id"])

        def cant_ask():
            raise OSError("no internet")

        for is_live, careful in [(lambda: False, False), (lambda: True, True), (cant_ask, True)]:
            self.stub(shorts, is_live=is_live)
            self.api.voice_start()
            app._voice["rec"].asking.join(5)
            self.assertTrue(self.api.voice_stop()["ok"])
            self.assertEqual((self.gentle[-1], self.may_download[-1]), (careful, not careful))

    def test_the_language_in_my_style_picks_the_model(self):
        self.api.set_mic(REALTEK["id"])
        self.assertTrue(self.api.style_set("language", "de")["ok"])
        self.api.voice_start()
        self.api.voice_stop()
        self.assertEqual(self.models, ["small"])

    def test_a_trial_folder_keeps_its_own_settings(self):
        self.stub(app, SETTINGS=os.path.join(self.out, "settings.json"))
        self.api.set_mic(REALTEK["id"])
        self.assertTrue(os.path.isfile(os.path.join(self.out, "settings.json")))
        self.assertFalse(os.path.exists(os.path.join(shorts.STATE, "settings.json")))


if __name__ == "__main__":
    unittest.main()
