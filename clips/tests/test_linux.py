"""The engine on a Linux server: making shorts without the window (decisions/2026-12-18-engine-runs-on-linux.md).
Same rules as test_clips.py: no internet, no FFmpeg, no speech model, no window."""
import os
import subprocess
import sys
import time
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np  # noqa: E402

import compare  # noqa: E402
import gametext  # noqa: E402
import shorts  # noqa: E402
from test_features import Stubbed  # noqa: E402

PICTURE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "game-subtitle.jpg")
POSIX = unittest.skipIf(os.name == "nt", "Linux and other POSIX systems")


def heard(text, start, step=0.3):
    words = []
    for i, raw in enumerate(text.split()):
        words.append({"raw": raw, "start": round(start + i * step, 2), "end": round(start + i * step + 0.25, 2)})
    return words


class ToolsStart(unittest.TestCase):
    def test_the_tools_it_starts_run(self):
        # Found 2026-12-18 on a Linux server: every FFmpeg and yt-dlp call failed on the Windows-only flag.
        out = shorts.run([sys.executable, "-c", "print('ran')"]).stdout
        self.assertEqual(out.decode().strip(), "ran")


class OneCheckAtATime(Stubbed):
    def running_check(self):
        check = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)", "shorts.py", "watch"])
        self.addCleanup(check.wait)
        self.addCleanup(check.kill)
        for _ in range(500):  # until the child has started Python: before that it shows this test's command
            with open(f"/proc/{check.pid}/cmdline", "rb") as f:
                if b"shorts.py" in f.read():
                    break
            time.sleep(0.01)
        return check.pid

    def test_a_running_check_holds_the_lock_and_a_finished_one_does_not(self):
        # Found 2026-12-18: the lock check called Windows and raised on Linux, so every check failed.
        os.makedirs(shorts.STATE, exist_ok=True)
        with open(shorts.LOCK, "w") as f:
            f.write(str(self.running_check()))
        self.assertTrue(shorts.checking())
        self.assertFalse(shorts.take_lock())
        done = subprocess.Popen([sys.executable, "-c", "pass"])
        done.wait()
        with open(shorts.LOCK, "w") as f:
            f.write(str(done.pid))
        self.assertFalse(shorts.checking())
        self.assertTrue(shorts.take_lock())

    @POSIX
    def test_a_lock_left_by_a_killed_check_does_not_stop_the_next(self):
        # Found in review 2026-12-18: a check killed for lack of memory leaves its lock. In a container
        # the next run can get the same process id, or another program can, and every check was skipped.
        os.makedirs(shorts.STATE, exist_ok=True)
        other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        self.addCleanup(other.wait)
        self.addCleanup(other.kill)
        for pid in (os.getpid(), other.pid):
            with open(shorts.LOCK, "w") as f:
                f.write(str(pid))
            self.assertFalse(shorts.checking())

    def test_watch_once_skips_while_another_check_runs(self):
        os.makedirs(shorts.STATE, exist_ok=True)
        with open(shorts.LOCK, "w") as f:
            f.write(str(self.running_check()))
        asked = []
        self.stub(shorts, recent_clips=lambda days=7: asked.append(days) or [], is_live=lambda: False,
                  set_priority=lambda level: None)
        shorts.watch_once()
        self.assertEqual(asked, [])
        with open(shorts.LOG, encoding="utf-8") as f:
            self.assertIn("another check is still running", f.read())


@POSIX
class Niceness(unittest.TestCase):
    def child(self, *levels):
        code = ("import os, sys; sys.path.insert(0, %r); import shorts\n"
                "for level in %r: shorts.set_priority(getattr(shorts, level))\n"
                "print(shorts.run([sys.executable, '-c', 'import os; print(os.getpriority(os.PRIO_PROCESS, 0))'])"
                ".stdout.decode().strip())") % (HERE, levels)
        env = dict(os.environ, CLIPS_DATA=tempfile.mkdtemp())
        return int(subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env,
                                  check=True).stdout.strip().splitlines()[-1])

    def test_offline_just_below_normal_and_live_the_lowest_for_the_tools_it_starts_too(self):
        start = os.getpriority(os.PRIO_PROCESS, 0)
        self.assertEqual(self.child("BELOW_NORMAL"), max(start, 10))
        self.assertEqual(self.child("LOWEST"), 19)

    def test_after_live_it_stays_lowest(self):
        self.assertEqual(self.child("LOWEST", "BELOW_NORMAL"), 19)

    def test_threads_already_running_get_the_lowest_too(self):
        # Found in review 2026-12-18: on Linux niceness belongs to each thread, so only the calling
        # thread was lowered and the speech and picture libraries' worker threads were not.
        code = ("import os, sys, threading, time; sys.path.insert(0, %r); import shorts\n"
                "ready, done = threading.Event(), threading.Event()\n"
                "def work():\n    ready.set(); done.wait(); print(os.getpriority(os.PRIO_PROCESS, 0))\n"
                "t = threading.Thread(target=work); t.start(); ready.wait()\n"
                "shorts.set_priority(shorts.LOWEST); done.set(); t.join()") % HERE
        env = dict(os.environ, CLIPS_DATA=tempfile.mkdtemp())
        out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env, check=True)
        self.assertEqual(int(out.stdout.strip().splitlines()[-1]), 19)


class FakeFfmpeg:
    """Stands in for FFmpeg: reads its inputs and writes its output relative to the folder it runs in,
    and, when there is no NVIDIA card, refuses NVENC as FFmpeg does."""

    def __init__(self, nvenc_works=False):
        self.calls, self.nvenc_works = [], nvenc_works

    def __call__(self, args, cwd=None, **kw):
        self.calls.append(list(args))
        where = cwd or os.getcwd()
        src = args[args.index("-i") + 1]
        if not os.path.exists(os.path.join(where, src)):
            raise RuntimeError(f"ffmpeg failed: {src}: No such file or directory")
        if "h264_nvenc" in args and not self.nvenc_works:
            raise RuntimeError("ffmpeg failed: Cannot load libcuda.so.1")
        out = os.path.join(where, args[-1])
        if not os.path.isdir(os.path.dirname(out)):
            raise RuntimeError(f"ffmpeg failed: Error opening output {args[-1]}: No such file or directory")
        open(out, "w").close()


class Rendering(Stubbed):
    def setUp(self):
        super().setUp()
        os.makedirs(shorts.WORK, exist_ok=True)
        self.ass = os.path.join(shorts.WORK, "c.ass")
        open(self.ass, "w").close()
        self.ffmpeg = FakeFfmpeg()
        self.stub(shorts, run=self.ffmpeg, tool=lambda name: name, probe=lambda p: (1920, 1080, 30.0))
        self.cwd = os.getcwd()
        os.chdir(self.tmp.name)
        open("clip.mp4", "w").close()
        os.makedirs("mine")

    def tearDown(self):
        os.chdir(self.cwd)  # Windows can't remove the folder a process is in
        super().tearDown()

    def test_a_relative_out_folder_gets_the_short(self):
        # Found 2026-12-18: `make --out out/turbo` failed, as FFmpeg runs in the work folder.
        shorts.render("clip.mp4", self.ass, None, os.path.join("mine", "short.mp4"))
        self.assertTrue(os.path.isfile(os.path.join(self.tmp.name, "mine", "short.mp4")))
        self.assertEqual(os.listdir("mine"), ["short.mp4"])

    def test_without_an_nvidia_card_it_goes_straight_to_x264(self):
        if os.path.exists("/dev/nvidiactl"):
            self.skipTest("this computer has an NVIDIA card")
        self.stub(shorts, WINDOWS=False)
        shorts.render("clip.mp4", self.ass, None, os.path.join("mine", "short.mp4"))
        self.assertEqual(len(self.ffmpeg.calls), 1)
        self.assertIn("libx264", self.ffmpeg.calls[0])
        self.assertEqual(os.listdir("mine"), ["short.mp4"])

    def test_on_the_gaming_pc_nvenc_is_tried_first_and_x264_takes_over_cleanly(self):
        self.stub(shorts, WINDOWS=True)
        shorts.render("clip.mp4", self.ass, None, os.path.join("mine", "short.mp4"))
        self.assertIn("h264_nvenc", self.ffmpeg.calls[0])
        self.assertIn("libx264", self.ffmpeg.calls[1])
        self.assertEqual(os.listdir("mine"), ["short.mp4"])


class GameVoicesOnLinux(Stubbed):
    """Decision 0010 holds off Windows: the game's lines on screen are left out of the captions."""

    def setUp(self):
        super().setUp()
        self.stub(gametext, WINDOWS=False)

    def test_the_line_on_screen_is_read(self):
        screen = gametext.read_screen_text(PICTURE)
        self.assertTrue(screen)
        self.assertIn("get in the car, we are leaving this town tonight", screen[0][1].lower())

    def test_writing_at_the_sides_is_not_read_into_the_line(self):
        # Found 2026-12-18 on a GTA VI clip: the map's letters were glued to the line ("MAMA W maybe
        # you'l forgive me"), so a game line split over two subtitles stayed in the captions.
        import cv2
        frame = cv2.imread(PICTURE)
        for colour, thickness in (((0, 0, 0), 7), ((255, 255, 255), 2)):
            cv2.putText(frame, "MAP 12", (170, 950), cv2.FONT_HERSHEY_DUPLEX, 1.3, colour, thickness)
            cv2.putText(frame, "SHOP", (1680, 1000), cv2.FONT_HERSHEY_DUPLEX, 1.3, colour, thickness)
        sides = os.path.join(self.tmp.name, "sides.png")
        cv2.imwrite(sides, frame)
        reads = [text.lower() for _, text in gametext.read_screen_text(sides)]
        self.assertIn("get in the car, we are leaving this town tonight.", reads)
        for text in reads:
            self.assertFalse({"map", "12", "shop"} & set(text.replace(".", " ").split()), text)
            self.assertTrue(text.startswith("get in"), text)

    def test_the_game_line_is_left_out_and_the_person_is_kept(self):
        person = heard("No way, bro.", 0.0)
        game = heard("Get in the car, we are leaving this town tonight.", 0.9)
        notes = []
        people, games = shorts.without_game_voices(PICTURE, person + game, notes)
        self.assertEqual([w["raw"] for w in people], ["No", "way,", "bro."])
        self.assertEqual(len(games), 10)
        self.assertEqual(notes, [])

    def test_without_a_reader_the_log_and_the_txt_say_so(self):
        self.stub(gametext, OCR_MODEL=os.path.join(self.tmp.name, "missing.onnx"))
        self.stub(shorts, WINDOWS=False)

        def fake_render(src, ass, cam, out, start=0.0, end=None, plan=None):
            open(out, "w").close()

        self.stub(shorts.camfind, has_live_captions=lambda src: False,
                  find_cam=lambda src: {"crop": None, "face": None})
        self.stub(shorts, sound_track=lambda *args: None, probe=lambda p: (1920, 1080, 30.0),
                  decode_audio=lambda p: np.zeros(16000, np.float32),
                  transcribe=lambda p, a=None, **kw: heard("Get in the car, we are leaving this town tonight.", 1.0),
                  motion_profile=lambda p: [], render=fake_render)
        os.makedirs(shorts.WORK, exist_ok=True)
        out = shorts.make_short(PICTURE, out_dir=self.out, trim=False, hook=False, zoom=False, level=False)
        with open(os.path.splitext(out)[0] + ".txt", encoding="utf-8") as f:
            self.assertIn("Game voices: NOT left out", f.read())
        with open(shorts.LOG, encoding="utf-8") as f:
            self.assertIn("WARNING: could not read the game's subtitles", f.read())


class GamingPcUnchanged(Stubbed):
    def test_without_windows_reader_the_log_line_is_as_before_and_the_txt_gets_nothing(self):
        def fails(video):
            raise OSError("no Windows text reader")

        self.stub(gametext, read_screen_text=fails)
        self.stub(shorts, WINDOWS=True)
        notes = []
        words = heard("hi there", 0.0)
        self.assertEqual(shorts.without_game_voices(PICTURE, words, notes), (words, []))
        self.assertEqual(notes, [])
        with open(shorts.LOG, encoding="utf-8") as f:
            self.assertIn("could not read the game's subtitles (OSError): game voices not left out\n", f.read())


@POSIX
class MyStyleOnLinux(Stubbed):
    """The saved style (state/style.json) and the Linux engine meet: the style is saved in the Linux data
    folder, and a short made there uses its language and channel name and records it, beside the
    warning that game voices could not be left out."""

    def test_a_style_saved_on_the_server_makes_its_shorts(self):
        data = os.path.join(self.tmp.name, "data")
        env = dict(os.environ, CLIPS_DATA=data)
        for setting, value in (("language", "es"), ("channel_name", "My Channel")):
            subprocess.run([sys.executable, os.path.join(HERE, "shorts.py"), "style", "set", setting, value],
                           env=env, check=True, capture_output=True)
        self.assertTrue(os.path.isfile(os.path.join(data, "state", "style.json")))

        heard_with, drawn_with = {}, {}

        def fake_transcribe(p, a=None, **kw):
            heard_with.update(kw)
            return heard("Get in the car, we are leaving this town tonight.", 1.0)

        def fake_ass(*args, tune=None, **kw):
            drawn_with.update(tune or {})
            return ""

        def fake_render(src, ass, cam, out, start=0.0, end=None, plan=None):
            open(out, "w").close()

        self.stub(gametext, OCR_MODEL=os.path.join(self.tmp.name, "missing.onnx"))
        self.stub(shorts.camfind, has_live_captions=lambda src: False,
                  find_cam=lambda src: {"crop": None, "face": None})
        self.stub(shorts, WINDOWS=False, STATE=os.path.join(data, "state"), LOG=os.path.join(data, "state", "log.txt"),
                  sound_track=lambda *args: None,
                  probe=lambda p: (1920, 1080, 30.0), decode_audio=lambda p: np.zeros(16000, np.float32),
                  transcribe=fake_transcribe, motion_profile=lambda p: [], render=fake_render, build_ass=fake_ass)
        os.makedirs(shorts.WORK, exist_ok=True)
        out = shorts.make_short(PICTURE, out_dir=self.out, trim=False, hook=False, zoom=False, level=False)
        self.assertEqual(heard_with.get("language"), "es")
        self.assertEqual(drawn_with.get("tag"), "MY CHANNEL")
        txt = os.path.splitext(out)[0] + ".txt"
        with open(txt, encoding="utf-8") as f:
            self.assertIn(shorts.GAME_VOICES_KEPT, f.read().splitlines())
        revision, values = shorts.style.of_short(shorts.read_txt(txt))
        self.assertEqual((revision, values["language"], values["channel_name"]), (2, "es", "My Channel"))


class SpeechThreads(unittest.TestCase):
    def test_the_gaming_pc_keeps_four_and_a_server_uses_its_cores(self):
        with mock.patch.object(shorts, "WINDOWS", True):
            self.assertEqual(shorts.speech_threads(), 4)
        with mock.patch.object(shorts, "WINDOWS", False), \
                mock.patch.object(shorts, "cpu_quota", return_value=None), \
                mock.patch.object(shorts.os, "sched_getaffinity", create=True, return_value=set(range(16))):
            self.assertEqual(shorts.speech_threads(), 8)
        with mock.patch.object(shorts, "WINDOWS", False), \
                mock.patch.object(shorts, "cpu_quota", return_value=6), \
                mock.patch.object(shorts.os, "sched_getaffinity", create=True, return_value=set(range(16))):
            self.assertEqual(shorts.speech_threads(), 4)


@POSIX
class Folders(unittest.TestCase):
    def folders(self, **env):
        code = "import sys; sys.path.insert(0, %r); import shorts; print(shorts.DATA); print(shorts.OUT_DIR); print(shorts.STATE)" % HERE
        clean = {k: v for k, v in os.environ.items() if k not in ("CLIPS_DATA", "XDG_DATA_HOME")}
        out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=dict(clean, **env),
                             check=True).stdout.splitlines()
        return out[-3:]

    def test_data_and_shorts_live_in_one_folder_outside_the_code(self):
        home = tempfile.mkdtemp()
        data, out, state = self.folders(HOME=home)
        self.assertEqual(data, os.path.join(home, ".local", "share", "clips"))
        self.assertEqual(out, os.path.join(data, "shorts to post"))
        self.assertEqual(state, os.path.join(data, "state"))

    def test_clips_data_moves_them(self):
        where = tempfile.mkdtemp()
        data, out, _ = self.folders(CLIPS_DATA=where)
        self.assertEqual((data, out), (where, os.path.join(where, "shorts to post")))

    def test_a_relative_clips_data_is_taken_from_where_it_starts(self):
        # Found in review 2026-12-18: work files named relative to it were looked for inside the work folder.
        data, _, _ = self.folders(CLIPS_DATA="data")
        self.assertEqual(data, os.path.join(os.getcwd(), "data"))


class Headroom(unittest.TestCase):
    def machine(self, idle_share, available_gib, limit_gib=None):
        root = tempfile.mkdtemp()
        os.makedirs(os.path.join(root, "proc"))
        os.makedirs(os.path.join(root, "sys", "fs", "cgroup"))
        with open(os.path.join(root, "proc", "meminfo"), "w") as f:
            f.write(f"MemTotal: 16000000 kB\nMemAvailable: {int(available_gib * 1024 * 1024)} kB\n")
        if limit_gib is not None:
            with open(os.path.join(root, "sys", "fs", "cgroup", "memory.max"), "w") as f:
                f.write(str(int(limit_gib * 1024 ** 3)))
            with open(os.path.join(root, "sys", "fs", "cgroup", "memory.current"), "w") as f:
                f.write(str(2 * 1024 ** 3))
        stat = os.path.join(root, "proc", "stat")

        def write(tick):
            idle = int(1000 * idle_share) * tick
            busy = 1000 * tick - idle
            with open(stat, "w") as f:
                f.write(f"cpu  {busy} 0 0 {idle} 0 0 0 0 0 0\ncpu0 0 0 0 0 0 0 0 0 0 0\n")

        write(1)
        with mock.patch.object(compare.time, "sleep", lambda s: write(2)):
            return compare.linux_headroom(root)

    def test_an_idle_server_with_memory_has_headroom(self):
        # Found 2026-12-18: off Windows it always said "no headroom".
        self.assertTrue(self.machine(0.9, 8))

    def test_a_busy_processor_or_little_memory_does_not(self):
        self.assertFalse(self.machine(0.3, 8))
        self.assertFalse(self.machine(0.9, 3))

    def test_a_container_limit_counts(self):
        self.assertFalse(self.machine(0.9, 8, limit_gib=5))
        self.assertTrue(self.machine(0.9, 8, limit_gib=7))


class EnginePackages(unittest.TestCase):
    def packages(self, platform):
        names = set()
        with open(os.path.join(HERE, "requirements.txt"), encoding="utf-8") as f:
            for line in f:
                spec, _, marker = line.strip().partition(";")
                if not spec:
                    continue
                marker = marker.strip()
                if marker == 'sys_platform == "win32"' and platform != "win32":
                    continue
                if marker == 'sys_platform != "win32"' and platform == "win32":
                    continue
                self.assertIn(marker, ("", 'sys_platform == "win32"', 'sys_platform != "win32"'))
                names.add(spec.split("==")[0].lower())
        return names

    def test_linux_installs_the_engine_without_windows_packages(self):
        linux = self.packages("linux")
        self.assertIn("yt-dlp", linux)
        self.assertTrue({"faster-whisper", "onnxruntime", "opencv-python-headless", "numpy"} <= linux)
        windows_only = {"pywebview", "pythonnet", "clr_loader", "velopack", "keyring"}
        self.assertFalse(linux & windows_only)
        self.assertFalse([n for n in linux if n.startswith("winrt")])

    def test_windows_keeps_its_packages_and_still_gets_yt_dlp_from_winget(self):
        windows = self.packages("win32")
        self.assertIn("pywebview", windows)
        self.assertIn("winrt-windows.media.ocr", windows)
        self.assertNotIn("yt-dlp", windows)


if __name__ == "__main__":
    unittest.main()
