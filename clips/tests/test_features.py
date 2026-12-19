"""Tests for the subtitle rule, trimming context, the drop area and long-video moments.
Same rules as test_clips.py: no internet, no FFmpeg, no speech model, no window."""
import ast
import os
import sys
import time
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np  # noqa: E402

import app  # noqa: E402
import shorts  # noqa: E402
from test_clips import Folder  # noqa: E402


class Stubbed(Folder):
    def stub(self, target, **values):
        for name, value in values.items():
            self.saved.setdefault((target, name), getattr(target, name))
            setattr(target, name, value)


class TwitchSubtitles(unittest.TestCase):
    """The person's rule: a clip with Twitch's subtitles in it is not edited (decision 0009)."""

    def frame(self):
        return np.full((1080, 1920, 3), 40, np.uint8)

    def letters(self, frame, x0, x1):
        for x in range(x0, x1, 26):  # white blocks standing in for a word's letters
            frame[985:1027, x:x + 14] = (255, 255, 255)

    def test_a_purple_box_with_white_letters_near_the_bottom_is_a_subtitle(self):
        f = self.frame()
        f[972:1037, 900:1100] = (254, 70, 144)
        self.letters(f, 912, 1080)
        self.assertTrue(shorts.camfind._caption_box_in(f))

    def test_game_subtitles_and_purple_scenery_are_not(self):
        plain = self.frame()
        self.letters(plain, 700, 1200)  # white game subtitles, no box
        self.assertFalse(shorts.camfind._caption_box_in(plain))
        neon = self.frame()
        neon[930:1058, 288:1632] = (254, 70, 144)  # a purple scene, no letters
        self.assertFalse(shorts.camfind._caption_box_in(neon))
        self.assertFalse(shorts.camfind._caption_box_in(self.frame()))


class Making(Stubbed):
    def test_a_clip_with_twitch_subtitles_makes_nothing(self):
        self.stub(shorts.camfind, has_live_captions=lambda src: True)
        self.stub(shorts, probe=lambda p: (1920, 1080, 30.0))
        with self.assertRaises(shorts.SkipClip):
            shorts.make_short(os.path.join(self.tmp.name, "x.mp4"), out_dir=self.out)
        self.assertEqual(os.listdir(self.out), [])

    def test_the_watcher_notes_a_skipped_clip_and_does_not_retry_it(self):
        made = []
        src = os.path.join(self.tmp.name, "src.mp4")

        def skip(path, title, info, out_dir=None, trim=True):
            made.append(1)
            raise shorts.SkipClip("it has Twitch's subtitles in it")

        def fake_download(url, slug):
            open(src, "w").close()
            return src

        clip = {"slug": "Abc-123", "url": "https://clips.twitch.tv/Abc-123", "title": "t", "ts": 1}
        self.stub(shorts, make_short=skip, is_live=lambda: False, last_stream_title=lambda: "",
                  clip_details=lambda slug: {}, download=fake_download, recent_clips=lambda days=7: [clip])
        shorts.watch_once()
        shorts.watch_once()
        self.assertEqual(len(made), 1)
        self.assertIn("skipped", shorts.load_seen()["Abc-123"])
        self.assertFalse(os.path.exists(src))  # the download is not left behind

    def test_captions_follow_the_cut(self):
        got = {}

        def fake_render(src, ass, cam, out, start=0.0, end=None, plan=None):
            got["cut"] = (start, end)
            open(out, "w").close()

        def fake_ass(words, duration, title, big=(), bodies=(), font="Classic", look=None, tune=None):
            got.update(words=words, duration=duration)
            return ""

        self.stub(shorts.camfind, has_live_captions=lambda src: False,
                  find_cam=lambda src: {"crop": None, "face": None})
        self.stub(shorts, sound_track=lambda *args: None, probe=lambda p: (1920, 1080, 30.0),
                  decode_audio=lambda p: np.zeros(16000, np.float32),
                  transcribe=lambda p, a=None, **kw: [{"start": 12.0, "end": 12.4, "raw": "go"}],
                  motion_profile=lambda p: [], plan_trim=lambda a, w, m, d, most=5.0: (10.0, 30.0),
                  build_ass=fake_ass, render=fake_render, without_game_voices=lambda v, words, notes=None: (words, []))
        os.makedirs(shorts.WORK, exist_ok=True)
        out = shorts.make_short(os.path.join(self.tmp.name, "x.mp4"), out_dir=self.out)
        self.assertEqual(got["cut"], (10.0, 30.0))
        self.assertAlmostEqual(got["words"][0]["start"], 2.0)
        self.assertEqual(got["duration"], 20.0)
        with open(os.path.splitext(out)[0] + ".txt", encoding="utf-8") as f:
            self.assertIn("Trimmed: 10.0 s off the start", f.read())

    def test_a_moment_from_a_long_video_has_a_sensible_length(self):
        self.stub(shorts, probe=lambda p: (1920, 1080, 3600.0))
        for start, end in ((10, 11), (10, 400), (3599, None)):
            with self.assertRaises(RuntimeError):
                shorts.make_one(os.path.join(self.tmp.name, "long.mp4"), out_dir=self.out, start=start, end=end)


class WatchingWhileLive(Stubbed):
    """The person chose: the watcher makes shorts during the stream, on the gaming PC, at lowest priority."""

    def run_check(self, live):
        events = []
        src = os.path.join(self.tmp.name, "src.mp4")

        def fake_download(url, slug):
            open(src, "w").close()
            return src

        def fake_make(path, title, info, out_dir=None, trim=True):
            events.append("made")
            return os.path.join(self.out, "s.mp4")

        clip = {"slug": "Abc-123", "url": "https://clips.twitch.tv/Abc-123", "title": "t", "ts": 1}
        self.stub(shorts, is_live=live, set_priority=events.append, download=fake_download,
                  make_short=fake_make, clip_details=lambda slug: {}, last_stream_title=lambda: "",
                  recent_clips=lambda days=7: [clip])
        shorts.watch_once()
        return events

    def test_live_it_still_makes_the_clip_at_the_lowest_priority(self):
        events = self.run_check(lambda: True)
        self.assertIn("made", events)
        self.assertEqual(set(events[:events.index("made")]), {shorts.LOWEST})

    def test_offline_it_runs_just_below_normal(self):
        events = self.run_check(lambda: False)
        self.assertEqual(set(events[:events.index("made")]), {shorts.BELOW_NORMAL})

    def test_when_twitch_cannot_be_asked_it_assumes_live(self):
        def fails():
            raise OSError("no network")

        events = self.run_check(fails)
        self.assertEqual(set(events[:events.index("made")]), {shorts.LOWEST})


@unittest.skipUnless(os.name == "nt", "Windows priorities")
class Priority(unittest.TestCase):
    def test_lowest_priority_really_applies_and_the_tools_started_get_it_too(self):
        # Found 2026-11-28 by measuring: the call failed silently and everything ran at normal priority.
        import ctypes
        import subprocess
        k = ctypes.WinDLL("kernel32")
        k.GetCurrentProcess.restype = ctypes.c_void_p
        k.GetPriorityClass.argtypes = [ctypes.c_void_p]
        before = k.GetPriorityClass(k.GetCurrentProcess())
        self.addCleanup(shorts.set_priority, before)
        shorts.set_priority(shorts.LOWEST)
        self.assertEqual(k.GetPriorityClass(k.GetCurrentProcess()), shorts.LOWEST)
        child = ("import ctypes; k = ctypes.WinDLL('kernel32'); k.GetCurrentProcess.restype = ctypes.c_void_p; "
                 "k.GetPriorityClass.argtypes = [ctypes.c_void_p]; print(k.GetPriorityClass(k.GetCurrentProcess()))")
        out = shorts.run([sys.executable, "-c", child]).stdout
        self.assertEqual(int(out.decode().strip()), shorts.LOWEST)


class OutputFolder(Stubbed):
    def test_a_short_lands_in_the_folder_in_use_now(self):
        # Found 2026-11-28: the folder was fixed when the program loaded, so a redirected run still
        # wrote into the real one.
        def fake_render(src, ass, cam, out, start=0.0, end=None, plan=None):
            open(out, "w").close()

        self.stub(shorts.camfind, has_live_captions=lambda src: False,
                  find_cam=lambda src: {"crop": None, "face": None})
        self.stub(shorts, sound_track=lambda *args: None, probe=lambda p: (1920, 1080, 30.0),
                  decode_audio=lambda p: np.zeros(16000, np.float32),
                  transcribe=lambda p, a=None, **kw: [], motion_profile=lambda p: [], render=fake_render,
                  without_game_voices=lambda v, words, notes=None: (words, []))
        os.makedirs(shorts.WORK, exist_ok=True)
        out = shorts.make_short(os.path.join(self.tmp.name, "x.mp4"))
        self.assertEqual(os.path.dirname(out), self.out)


class TrimKeepsContext(unittest.TestCase):
    def test_something_on_screen_with_no_sound_is_not_cut(self):
        # The person: "some clips there is context with no audio cues".
        motion = [1.0] * 120
        motion[12] = 60.0  # something happens 3 s in, in silence
        words = [{"start": 20.0, "end": 29.0, "raw": "what"}]
        start, _ = shorts.plan_trim(np.zeros(16000 * 30, np.float32), words, motion, 30.0)
        self.assertLessEqual(start, 1.0)

    def test_never_more_than_the_cap_however_quiet(self):
        words = [{"start": 27.0, "end": 29.5, "raw": "what"}]
        start, end = shorts.plan_trim(np.zeros(16000 * 30, np.float32), words, [], 30.0)
        self.assertLessEqual(start + (30.0 - end), shorts.TRIM_MAX_SECONDS + 0.01)


class DropArea(Stubbed):
    def setUp(self):
        super().setUp()
        self.stub(app, DROPS=os.path.join(self.tmp.name, "state", "drops.json"),
                  WEBHOOK_SERVICE="clips-test-no-such-entry", task_state=lambda: {"exists": False, "on": False})
        self.video = os.path.join(self.tmp.name, "stream.mp4")
        open(self.video, "w").close()
        self.jobs = []

    def test_a_short_video_is_made_now_and_a_long_one_is_listed_for_t3(self):
        self.stub(app.Api, _job=lambda api, label, args, after=None, key=None: self.jobs.append(args) or "1")
        self.stub(shorts, probe=lambda p: (1920, 1080, 42.0))
        app.Api().add_files([self.video])
        self.assertIn(self.video, self.jobs[0])
        self.assertEqual(app.load_drops(), [])
        self.stub(shorts, probe=lambda p: (1920, 1080, 1200.0))
        said = app.Api().add_files([self.video, os.path.join(self.tmp.name, "notes.txt")])
        drop = app.load_drops()[0]
        self.assertEqual((drop["path"], drop["seconds"]), (self.video, 1200))
        self.assertTrue(drop["status"].startswith("not sent"))  # no T3 link here, and it says so
        self.assertIn("not a video file", said[1])
        self.assertEqual(len(self.jobs), 1)

    def test_a_remake_of_a_moment_keeps_its_place_and_stays_untrimmed(self):
        info = {"source": self.video, "moment": "945.0 s to 985.0 s", "trimmed": "off (the whole clip is kept)."}
        args = app.remake_args(info, "New title")
        at = args.index("--start")
        self.assertEqual(args[at + 1:at + 4], ["945.0", "--end", "985.0"])
        self.assertIn("--no-trim", args)
        self.assertNotEqual(app.short_key("a.mp4", info),
                            app.short_key("b.mp4", dict(info, moment="10.0 s to 40.0 s")))

    def test_the_call_to_t3_names_itself_and_sends_only_the_drop_id(self):
        # Found 2026-11-28 testing for real: the relay answered Python's default client name with 403.
        import contextlib
        import types
        import urllib.request
        sent = []

        def fake_open(req, timeout=None):
            sent.append(req)
            return contextlib.nullcontext(types.SimpleNamespace(read=lambda: b""))

        real = sys.modules.get("keyring")
        sys.modules["keyring"] = types.SimpleNamespace(get_password=lambda service, name: "https://example.invalid/h")
        self.addCleanup(lambda: sys.modules.__setitem__("keyring", real) if real else sys.modules.pop("keyring"))
        self.stub(urllib.request, urlopen=fake_open)
        app.save_drops([{"id": "abc", "path": self.video, "name": "s.mp4", "seconds": 600, "status": "queued"}])
        app.Api()._send_drop("abc")
        self.assertNotIn("python", sent[0].get_header("User-agent", "python").lower())
        self.assertEqual(sent[0].data, b'{"drop": "abc"}')
        self.assertEqual(app.load_drops()[0]["status"], "sent")

    def test_a_skipped_clip_is_not_shown_as_a_failure(self):
        api = app.Api()
        job = api._job("test", [sys.executable, "-c", "import sys; print('skipped: subtitles'); sys.exit(3)"])
        for _ in range(100):
            if app._jobs[job]["state"] != "running":
                break
            time.sleep(0.05)
        self.assertEqual(app._jobs[job]["state"], "skipped")



class ReviewFindings(Stubbed):
    def wait(self, *jobs):
        for _ in range(400):
            if all(app._jobs[j]["state"] != "running" for j in jobs):
                return
            time.sleep(0.05)
        self.fail("job did not finish")

    def test_the_trim_never_cuts_the_end_and_never_more_than_a_few_seconds(self):
        # Review finding: a crash near the end and a silent stunt were cut.
        words = [{"start": 18.0, "end": 19.0, "raw": "oh"}]
        start, end = shorts.plan_trim(np.zeros(16000 * 30, np.float32), words, [], 30.0)
        self.assertEqual(end, 30.0)
        self.assertTrue(0 < start <= shorts.TRIM_MAX_SECONDS)

    def test_a_new_file_name_with_accents_or_emoji_comes_back_whole(self):
        # Review finding: the name came back garbled, so the new short was deleted as an "old" one.
        saved = {k: os.environ.pop(k) for k in ("PYTHONIOENCODING", "PYTHONUTF8") if k in os.environ}
        self.addCleanup(os.environ.update, saved)
        target = os.path.join(self.out, "He didn\u2019t see Pok\u00e9mon \U0001F600.mp4")
        script = "print('2026-11-28 17:00:00    ready: ' + " + ascii(target) + ")"
        got = []
        job = app.Api()._job("t", [sys.executable, "-c", script], after=lambda ready: got.append(ready))
        self.wait(job)
        self.assertEqual(got, [target])

    def test_nothing_is_deleted_unless_the_new_short_is_really_there(self):
        old = self.short("old", "https://clips.twitch.tv/Abc-123")
        with self.assertRaises(RuntimeError):
            app.Api._keep_only_new("Abc-123")(os.path.join(self.out, "garbled.mp4"))
        self.assertTrue(os.path.exists(old))

    def test_nothing_from_the_video_name_goes_into_the_filter_text(self):
        # Review finding: "he didn't warn us.mp4" or "[ROB RUN] escape.mp4" failed in FFmpeg.
        got = {}

        def fake_render(src, ass, cam, out, start=0.0, end=None, plan=None):
            got["ass"] = os.path.basename(ass)
            open(out, "w").close()

        self.stub(shorts.camfind, has_live_captions=lambda src: False,
                  find_cam=lambda src: {"crop": None, "face": None})
        self.stub(shorts, sound_track=lambda *args: None, probe=lambda p: (1920, 1080, 30.0),
                  decode_audio=lambda p: np.zeros(16000, np.float32),
                  transcribe=lambda p, a=None, **kw: [], motion_profile=lambda p: [], render=fake_render,
                  without_game_voices=lambda v, words, notes=None: (words, []))
        os.makedirs(shorts.WORK, exist_ok=True)
        shorts.make_short(os.path.join(self.tmp.name, "[ROB] he didn't, see; it.mp4"), out_dir=self.out)
        self.assertRegex(got["ass"], r"^captions\.[0-9]+\.[0-9a-f]+\.ass$")

    def test_a_vertical_copy_is_refused_with_the_reason(self):
        # Review finding: Twitch's portrait copy has its subtitles elsewhere and broke the layout.
        self.stub(shorts, probe=lambda p: (1080, 1920, 30.0))
        with self.assertRaisesRegex(shorts.SkipClip, "vertical"):
            shorts.make_short(os.path.join(self.tmp.name, "x.mp4"), out_dir=self.out)

    def test_dropped_files_are_made_one_at_a_time(self):
        # Review finding: ten dropped files would have run at once, about 2 GB each.
        mark = os.path.join(self.tmp.name, "marks.txt")
        script = ("import time; f = open(" + ascii(mark) + ", 'a'); f.write('in\\n'); f.flush(); "
                  "time.sleep(0.4); f.write('out\\n')")
        api = app.Api()
        jobs = []
        for _ in range(2):
            jobs.append(api._job("t", [sys.executable, "-c", script]))
            time.sleep(0.01)
        self.wait(*jobs)
        with open(mark) as f:
            self.assertEqual(f.read().split(), ["in", "out", "in", "out"])

    def test_the_drop_list_counts_only_shorts_that_were_made(self):
        self.stub(app, DROPS=os.path.join(self.tmp.name, "state", "drops.json"),
                  task_state=lambda: {"exists": False, "on": False})
        app.save_drops([{"id": "1", "name": "a.mp4", "seconds": 600, "status": "done", "path": "x",
                         "moments": [{"result": "One.mp4"}, {"result": "skipped: subtitles"}, {"result": "failed"}]}])
        drop = app.Api().state()["drops"][0]
        self.assertEqual((drop["made"], drop["moments"]), (1, 3))


class OneCaptionAtATime(unittest.TestCase):
    def test_two_captions_are_never_on_screen_together(self):
        # Found by the long-video thread and on screen: lines sat on top of each other at changes.
        # Speech-to-text gives overlapping and very close times like these.
        times = [(0.0, 0.9, "so"), (0.5, 0.6, "basically"), (0.55, 0.56, "i"), (0.7, 1.4, "told."),
                 (0.72, 0.8, "them"), (0.9, 1.0, "to"), (2.0, 2.05, "go."), (2.06, 2.5, "now")]
        words = [{"start": a, "end": b, "raw": w} for a, b, w in times]
        events = []
        for line in shorts.build_ass(words, 5.0, None).splitlines():
            fields = line.split(",")
            if line.startswith("Dialogue:") and fields[3] == "Cap":
                events.append((fields[1], fields[2]))
        self.assertGreater(len(events), 3)
        for (_, end), (start, _) in zip(events, events[1:]):
            self.assertLessEqual(end, start)  # h:mm:ss.cc strings of one width sort as times


class GameVoices(unittest.TestCase):
    """The person's rule: captions carry only them and people in their Discord or game chat, never the
    game (decision 0010). The screen text below is what Windows read from real GTA clips."""

    def words(self, *sentences):
        out = []
        for start, text in sentences:
            for i, w in enumerate(text.split()):
                out.append({"start": start + i * 0.25, "end": start + i * 0.25 + 0.2, "raw": w})
        return out

    def test_what_the_game_prints_is_left_out_and_what_you_say_stays(self):
        screen = [(0.5, "Yeah, I got too much shit on my plate, I'm hold it down over here / while y'all out."),
                  (4.0, "Okay, this urgent?"), (6.0, "Nah, just come when you can, But don't leave it too long.")]
        words = self.words((0.7, "look, I got too much shit on my plate, man."), (4.7, "This urgent?"),
                           (5.7, "Nah, just come when you can."), (20.0, "What is happening?"),
                           (24.9, "Holy shit."))
        people, game = shorts.gametext.drop_game_lines(words, screen)
        self.assertEqual(" ".join(w["raw"] for w in people), "What is happening? Holy shit.")
        self.assertEqual(len(game), 18)

    def test_talking_over_the_game_is_kept(self):
        screen = [(18.0, "I'll see y'all out there."), (19.0, "Alright, now, I know you two didn't come all the way down here")]
        words = self.words((18.1, "Jason is just non-existent in this cutscene"))
        people, game = shorts.gametext.drop_game_lines(words, screen)
        self.assertEqual((len(people), game), (len(words), []))

    def test_a_lone_word_of_yours_is_not_taken_for_the_games(self):
        screen = [(1.0, "Okay, this urgent?")]
        people, game = shorts.gametext.drop_game_lines(self.words((1.0, "Okay.")), screen)
        self.assertEqual((len(people), game), (1, []))

    def test_common_words_you_share_with_a_long_line_are_still_yours(self):
        # Review finding: scattered words ("we ... get in ... there") counted as the game's.
        screen = [(1.0, "If you wanna get in on the action, we got plenty of rentals over there!"),
                  (3.0, "You two should get in on the next bike race."), (5.0, "all the way down here")]
        for said in ("We got to get in there.", "Are you guys on the way?", "get in"):
            words = self.words((2.0, said))
            self.assertEqual(shorts.gametext.drop_game_lines(words, screen), (words, []), said)

    def test_what_you_say_right_after_a_game_line_stays(self):
        screen = [(1.0, "That's it! Keep this pace right here.")]
        words = self.words((1.0, "That's it keep this pace right here oh my god bro"))
        people, _ = shorts.gametext.drop_game_lines(words, screen)
        self.assertEqual(" ".join(w["raw"] for w in people), "oh my god bro")

    def test_your_words_after_a_long_game_line_stay_too(self):
        # Review finding: after a line of nine words or more, three of yours went with it.
        screen = [(1.0, "Keep this pace right here and we will win")]
        words = self.words((1.0, "Keep this pace right here and we will win oh my god"))
        people, _ = shorts.gametext.drop_game_lines(words, screen)
        self.assertEqual(" ".join(w["raw"] for w in people), "oh my god")

    def test_a_misheard_game_line_is_still_the_games(self):
        screen = [(1.0, "Punch it, babe, all the way.")]
        people, game = shorts.gametext.drop_game_lines(self.words((1.0, "Put your bag all the way")), screen)
        self.assertEqual((people, len(game)), ([], 6))

    def test_no_text_on_screen_keeps_everything(self):
        words = self.words((1.0, "Push B now"))
        self.assertEqual(shorts.gametext.drop_game_lines(words, []), (words, []))


class Packages(unittest.TestCase):
    def test_every_package_the_program_imports_is_installed_in_the_released_copy(self):
        # Found 2026-11-28: keyring was missing from requirements.txt, so a long video dropped in the
        # released copy was never sent to T3.
        names = {"cv2": "opencv-python-headless", "webview": "pywebview", "faster_whisper": "faster-whisper",
                 "winrt": "winrt-runtime"}
        with open(os.path.join(HERE, "requirements.txt"), encoding="utf-8") as f:
            listed = {line.split("==")[0].strip().lower() for line in f if line.strip()}
        local = {os.path.splitext(n)[0] for n in os.listdir(HERE) if n.endswith(".py")}
        wanted = set()
        for source in ("app.py", "shorts.py", "camfind.py", "gametext.py", "updates.py", "launch.py"):
            with open(os.path.join(HERE, source), encoding="utf-8") as f:
                for node in ast.walk(ast.parse(f.read())):
                    if isinstance(node, ast.Import):
                        wanted.update(a.name.split(".")[0] for a in node.names)
                    elif isinstance(node, ast.ImportFrom) and node.module:
                        wanted.add(node.module.split(".")[0])
                        if node.module.startswith("winrt.windows."):  # each Windows part is its own package
                            self.assertIn("winrt-" + node.module[len("winrt."):], listed, node.module)
        for module in sorted(wanted - set(sys.stdlib_module_names) - local):
            self.assertIn(names.get(module, module).lower(), listed, module)


if __name__ == "__main__":
    unittest.main()
