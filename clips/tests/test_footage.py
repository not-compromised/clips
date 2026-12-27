"""A short of a Twitch clip is made from the stream around the clip, keeping the lead-up and the reaction
but nothing quiet (the person, 2026-12-22). Same rules as test_clips.py: no internet, no FFmpeg, no speech
model, no window."""
import io
import json
import os
import sys
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np  # noqa: E402

import app  # noqa: E402
import shorts  # noqa: E402
from test_features import Stubbed  # noqa: E402

RATE = 16000


def talk(start, end, every=0.8):
    """Steady talk, as speech_parts finds it: a stretch every `every` seconds, each 0.5 s long."""
    out, t = [], start
    while t + 0.5 <= end:
        out.append((t, t + 0.5))
        t += every
    return out


class FindingTheClipInTheStream(unittest.TestCase):
    def test_the_clip_is_found_where_it_sits_to_the_millisecond(self):
        rng = np.random.default_rng(1)
        stream = rng.standard_normal(100 * RATE).astype(np.float32)
        at = int(61.2345 * RATE)
        place, likeness = shorts.find_in(stream, stream[at:at + 30 * RATE].copy())
        self.assertAlmostEqual(place, 61.2345, delta=0.001)
        self.assertGreater(likeness, 0.99)

    def test_another_part_of_the_stream_is_not_taken_for_the_clip(self):
        rng = np.random.default_rng(2)
        stream = rng.standard_normal(100 * RATE).astype(np.float32)
        other = rng.standard_normal(30 * RATE).astype(np.float32)
        _, likeness = shorts.find_in(stream, other)
        self.assertLess(likeness, shorts.FOOTAGE_MATCH)


class WhatOfTheStreamIsKept(unittest.TestCase):
    """plan_span on 2 minutes of footage, with the clip at 68-98 s, as fetch_clip fetches it."""
    CLIP = (68.0, 98.0)
    LENGTH = 136.0

    def span(self, speech, clip=CLIP, length=LENGTH, trim=True, motion=None, sound=None):
        sound = np.zeros(int(length * RATE), np.float32) if sound is None else sound
        return shorts.plan_span(sound, speech, motion or [], length, clip, trim=trim)

    def test_talk_running_into_the_clip_brings_its_lead_up_but_not_the_quiet_before_it(self):
        words = talk(50.0, 75.0) + talk(20.0, 40.0)  # 10 s of quiet at 40-50 s
        start, _ = self.span(words)
        self.assertAlmostEqual(start, 50.0 - shorts.CONTEXT_LEAD, delta=0.3)

    def test_a_setup_said_just_before_the_clip_comes_along(self):
        # The person, 2026-12-22: every short must make sense to a viewer who wasn't there. A real clip:
        # talk ending a second before the clip, then six quiet seconds of action in it.
        words = talk(40.0, 67.0) + talk(74.0, 96.0)
        start, _ = self.span(words)
        self.assertAlmostEqual(start, 40.0 - shorts.CONTEXT_LEAD, delta=0.3)

    def test_a_setup_with_a_long_quiet_before_the_clip_does_not(self):
        words = talk(40.0, 62.0) + talk(74.0, 96.0)  # 6 s of quiet before the clip
        start, _ = self.span(words)
        self.assertGreaterEqual(start, self.CLIP[0])

    def test_the_reaction_after_the_clip_is_kept_up_to_the_first_pause(self):
        words = talk(70.0, 104.0) + talk(110.0, 130.0)  # a 6 s pause after the reaction
        _, end = self.span(words)
        self.assertGreater(end, 103.0)
        self.assertLess(end, 105.5)

    def test_a_clip_that_ends_after_the_talk_stopped_gets_nothing_after_it(self):
        words = talk(70.0, 90.0) + talk(101.0, 120.0)  # quiet from 90 s: past the clip's end at 98 s
        _, end = self.span(words)
        self.assertEqual(end, 98.0)

    def test_talk_that_never_stops_gives_at_most_a_minute_and_a_half_with_the_reaction_first(self):
        start, end = self.span(talk(0.0, self.LENGTH))
        self.assertGreater(end, 125.0)  # all the aftermath fetched
        self.assertLessEqual(end - start, shorts.SPAN_MOST + 0.01)
        self.assertGreater(end - start, shorts.SPAN_MOST - 1.0)
        self.assertTrue(any(abs(a - shorts.CONTEXT_LEAD - start) < 0.01 for a, _ in talk(0.0, self.LENGTH)))

    def test_a_long_clip_gives_its_lead_up_way_at_the_start_of_a_sentence(self):
        # A 60 s clip with 40 s of non-stop talk before it (a real one, 2026-12-22).
        clip = (68.0, 128.0)
        speech = talk(20.0, 66.6, every=0.6) + talk(67.0, 128.0)
        start, end = self.span(speech, clip=clip, length=136.0)
        self.assertLessEqual(end - start, shorts.SPAN_MOST + 0.01)
        self.assertIn(round(start + shorts.CONTEXT_LEAD, 3), [round(a, 3) for a, _ in speech])
        self.assertLess(start, 68.0)

    def test_a_clip_with_a_dull_start_and_no_lead_up_is_trimmed_as_before(self):
        words = talk(76.0, 96.0)  # nothing for the clip's first 8 s, nor before it
        start, end = self.span(words)
        self.assertGreater(start, self.CLIP[0] + shorts.TRIM_MIN - 0.01)
        self.assertLessEqual(start, self.CLIP[0] + shorts.TRIM_MAX_SECONDS + 0.01)
        self.assertEqual(end, 98.0)

    def test_the_trim_put_back_starts_at_the_clip_itself(self):
        words = talk(76.0, 96.0)
        start, _ = self.span(words, trim=False)
        self.assertEqual(start, self.CLIP[0])

    def test_a_shout_into_the_clip_comes_along(self):
        # A laugh or a shout is not always heard as talk.
        sound = np.full(int(self.LENGTH * RATE), 0.001, np.float32)
        sound[int(64 * RATE):int(68.5 * RATE)] = 0.5
        start, _ = self.span(talk(68.5, 96.0) + talk(30.0, 50.0), sound=sound)
        self.assertAlmostEqual(start, 64.0 - shorts.CONTEXT_LEAD, delta=0.3)

    def test_loud_game_sound_between_sentences_does_not_bring_the_next_chat_along(self):
        # Found 2026-12-22 on a Path of Exile clip: explosions in the pauses kept 30 s of chat after the reaction.
        sound = np.full(int(self.LENGTH * RATE), 0.001, np.float32)
        sound[int(104 * RATE):int(110 * RATE)] = 0.5
        _, end = self.span(talk(70.0, 104.0) + talk(110.0, 130.0), sound=sound)
        self.assertLess(end, 111.0)

    def test_the_clip_is_always_kept_whole(self):
        for words in ([], talk(0, 136.0), talk(80.0, 85.0)):
            start, end = self.span(words, trim=False)
            self.assertLessEqual(start, self.CLIP[0])
            self.assertGreaterEqual(end, self.CLIP[1])


class TheFootageLine(unittest.TestCase):
    def test_it_reads_back_the_same_place(self):
        place = {"video": "2954540792", "a": 4074.52, "b": 4210.52, "cs": 68.0, "ce": 98.016}
        text = "Title: x\nFootage: " + shorts.footage_text(place, (55.25, 104.5)) + "\nGame: GTA VI\n"
        info = shorts.txt_info(text)
        self.assertEqual(shorts.footage_of(info), dict(place, gone=False))
        self.assertEqual(shorts.footage_kept(info), (55.25, 104.5))
        self.assertIn("12.8 s from before the clip, 6.5 s from after it", info["footage"])

    def test_a_short_of_a_clip_alone_has_none(self):
        self.assertIsNone(shorts.footage_of({}))
        self.assertIsNone(shorts.footage_of({"footage": "something else"}))
        self.assertIsNone(shorts.footage_kept({}))


class FetchingTheStream(Stubbed):
    """fetch_clip with Twitch and FFmpeg stood in for: the sounds are made up, the files are empty."""

    def setUp(self):
        super().setUp()
        os.makedirs(shorts.WORK, exist_ok=True)
        rng = np.random.default_rng(3)
        self.stream_sound = rng.standard_normal(int(126.5 * RATE)).astype(np.float32)
        self.clip_start = 68.25  # where the clip really is in what was fetched
        a = int(self.clip_start * RATE)
        self.clip_sound = self.stream_sound[a:a + 30 * RATE].copy()
        self.files, self.asked = {}, []

        def file(kind, sound, length):
            path = os.path.join(shorts.WORK, f"{kind}.{len(self.files)}.mp4")
            open(path, "w").close()
            self.files[path] = (sound, length)
            return path

        def download_stream(video, a, b, name):
            self.asked.append((video, a, b))
            if self.stream_gone or self.no_answer:
                raise RuntimeError("yt-dlp failed: HTTP Error 404")
            return file("stream", self.stream_sound, len(self.stream_sound) / RATE)

        self.stream_gone = self.no_answer = False
        self.stub(shorts, broadcast_gone=lambda video: self.stream_gone, download=lambda url, slug: file("clip", self.clip_sound, 30.0),
                  download_stream=download_stream,
                  decode_audio=lambda p: self.files[p][0], probe=lambda p: (1920, 1080, self.files[p][1]),
                  frozen_around=lambda clip, before, total, name: file("held", None, total))
        self.stub(shorts.camfind, has_live_captions=lambda p: False)

    def left(self):
        return sorted(os.path.basename(p).split(".")[0] for p in self.files if os.path.exists(p))

    def test_the_stream_around_the_clip_is_fetched_and_the_clip_found_in_it(self):
        details = {"video": {"id": "2954540792"}, "videoOffsetSeconds": 4172}
        src, place = shorts.fetch_clip("Abc-123", details)
        start = 4172 - 30 - shorts.FOOTAGE_BEFORE - shorts.FOOTAGE_SLACK
        self.assertEqual(self.asked, [("2954540792", start, 4172 + shorts.FOOTAGE_AFTER + shorts.FOOTAGE_SLACK)])
        self.assertAlmostEqual(place["cs"], self.clip_start, delta=0.001)
        self.assertAlmostEqual(place["ce"], self.clip_start + 30, delta=0.001)
        self.assertEqual((place["a"], place["b"]), (start, start + 126.5))
        self.assertEqual(self.left(), ["stream"])  # the clip itself is not left behind

    def test_a_clip_whose_stream_was_not_saved_is_made_from_the_clip(self):
        src, place = shorts.fetch_clip("Abc-123", {"video": None, "videoOffsetSeconds": None})
        self.assertIsNone(place)
        self.assertEqual(self.left(), ["clip"])
        self.assertEqual(self.asked, [])

    def test_a_stream_that_does_not_sound_like_the_clip_is_not_used(self):
        # A muted stretch of the broadcast, or Twitch's place for the clip far off.
        self.stream_sound = np.random.default_rng(9).standard_normal(int(126.5 * RATE)).astype(np.float32)
        src, place = shorts.fetch_clip("Abc-123", {"video": {"id": "1"}, "videoOffsetSeconds": 4172})
        self.assertIsNone(place)
        self.assertEqual(self.left(), ["clip"])

    def test_a_stream_that_cannot_be_fetched_falls_back_to_the_clip(self):
        self.stream_gone = True
        src, place = shorts.fetch_clip("Abc-123", {"video": {"id": "1"}, "videoOffsetSeconds": 4172})
        self.assertIsNone(place)
        self.assertEqual(self.left(), ["clip"])

    def test_a_clip_with_twitch_subtitles_is_refused_before_anything_else(self):
        self.stub(shorts.camfind, has_live_captions=lambda p: True)
        with self.assertRaises(shorts.SkipClip):
            shorts.fetch_clip("Abc-123", {"video": {"id": "1"}, "videoOffsetSeconds": 4172})
        self.assertEqual(self.asked, [])
        self.assertEqual(self.left(), [])

    def test_a_remake_fetches_exactly_the_same_stretch(self):
        place = {"video": "7", "a": 100.0, "b": 226.5, "cs": 68.25, "ce": 98.25, "gone": False}
        src, again = shorts.fetch_clip("Abc-123", place=place)
        self.assertEqual(self.asked, [("7", 100.0, 226.5)])
        self.assertEqual(again, place)
        self.assertEqual(self.left(), ["stream"])

    def test_once_the_broadcast_is_gone_the_clip_is_held_at_its_place(self):
        self.stream_gone = True
        place = {"video": "7", "a": 100.0, "b": 226.5, "cs": 68.25, "ce": 98.25, "gone": False}
        src, again = shorts.fetch_clip("Abc-123", place=place)
        self.assertTrue(again["gone"])
        self.assertEqual(self.files[src][1], 126.5)  # the same length, so every time in it still holds
        self.assertEqual(self.left(), ["held"])
        self.assertIn(shorts.FOOTAGE_GONE, shorts.footage_text(again))

    PLACE = {"video": "7", "a": 100.0, "b": 226.5, "cs": 68.25, "ce": 98.25, "gone": False}

    def test_a_remake_whose_fetch_fails_fails_and_is_not_made_from_the_clip(self):
        # Review, 2026-12-25: any failed fetch counted as "gone", and the lesser short replaced the good one.
        self.no_answer = True
        with self.assertRaisesRegex(RuntimeError, "nothing was changed"):
            shorts.fetch_clip("Abc-123", place=self.PLACE)
        self.assertEqual(self.left(), [])

        def cannot_ask(video):
            raise OSError("no network")
        self.stub(shorts, broadcast_gone=cannot_ask)
        with self.assertRaisesRegex(RuntimeError, "nothing was changed"):
            shorts.fetch_clip("Abc-123", place=self.PLACE)

    def test_a_short_that_shows_the_stream_is_not_replaced_once_that_is_gone(self):
        self.stream_gone = True
        with self.assertRaisesRegex(RuntimeError, "no longer has the stream"):
            shorts.fetch_clip("Abc-123", place=self.PLACE, kept=(50.0, 104.0), whole=True)
        self.assertEqual(self.left(), [])

    def test_a_stream_muted_since_counts_as_gone(self):
        self.stream_sound[int(60 * RATE):int(90 * RATE)] = 0.0
        src, again = shorts.fetch_clip("Abc-123", place=self.PLACE, kept=(50.0, 104.0))
        self.assertTrue(again["gone"])
        self.assertEqual(self.left(), ["held"])
        with self.assertRaisesRegex(RuntimeError, "has muted it"):
            shorts.fetch_clip("Abc-123", place=self.PLACE, kept=(50.0, 104.0), whole=True)

    def test_a_clip_that_was_always_silent_there_is_not_muted(self):
        self.stream_sound[int(75 * RATE):int(80 * RATE)] = 0.0
        self.clip_sound = self.stream_sound[int(68.25 * RATE):int(98.25 * RATE)].copy()
        src, again = shorts.fetch_clip("Abc-123", place=self.PLACE)
        self.assertEqual((again, self.left()), (self.PLACE, ["stream"]))
        src, place = shorts.fetch_clip("Abc-123", {"video": {"id": "1"}, "videoOffsetSeconds": 4172})
        self.assertIsNotNone(place)

    def test_a_stream_half_muted_over_the_clip_is_not_used(self):
        self.stream_sound[int(70 * RATE):int(80 * RATE)] = 0.0  # still 0.8 alike, over the bar
        src, place = shorts.fetch_clip("Abc-123", {"video": {"id": "1"}, "videoOffsetSeconds": 4172})
        self.assertIsNone(place)
        self.assertEqual(self.left(), ["clip"])

    def test_a_clip_is_not_left_behind_when_its_subtitles_cannot_be_looked_for(self):
        def fails(p):
            raise OSError("no frames")
        self.stub(shorts.camfind, has_live_captions=fails)
        with self.assertRaises(OSError):
            shorts.fetch_clip("Abc-123", {})
        self.assertEqual(self.left(), [])

    def test_a_short_from_before_footage_is_remade_from_the_clip_alone(self):
        src, place = shorts.fetch_clip("Abc-123", {"video": {"id": "1"}, "videoOffsetSeconds": 4172}, alone=True)
        self.assertIsNone(place)
        self.assertEqual(self.asked, [])


class FetchingWhileLive(Stubbed):
    def fetch(self, live):
        ran = []

        def fake_run(args, **kw):
            ran.append(args)
            open(args[args.index("-o") + 1], "w").close()

        self.stub(shorts, run=fake_run, hole=lambda path: 0.0, is_live=live, tool=lambda name: os.path.join(self.tmp.name, name))
        shorts.download_stream("7", 100.0, 236.0, "Abc-123")
        return ran[0]

    def test_while_live_the_footage_comes_slowly_enough_to_leave_the_game_its_connection(self):
        args = self.fetch(lambda: True)
        self.assertEqual(args[args.index("--downloader-args") + 1], f"ffmpeg_i:-readrate {shorts.FOOTAGE_PACE_LIVE}")
        self.assertEqual(args[args.index("--download-sections") + 1], "*100.000-236.000")

    def test_offline_it_comes_at_full_speed_and_unknown_counts_as_live(self):
        self.assertNotIn("--downloader-args", self.fetch(lambda: False))

        def fails():
            raise OSError("no network")
        self.assertIn("--downloader-args", self.fetch(fails))


class AFetchThatGoesWrong(Stubbed):
    def test_a_tool_that_stalls_is_stopped_with_what_it_started(self):
        mark = os.path.join(self.tmp.name, "still going")
        child = f"import time; time.sleep(3); open({mark!r}, 'w').close()"
        stalled = f"import subprocess, sys, time; subprocess.Popen([sys.executable, '-c', {child!r}]); time.sleep(60)"
        began = time.time()
        with self.assertRaisesRegex(RuntimeError, "was stopped"):
            shorts.run([sys.executable, "-c", stalled], limit=1.5)
        self.assertLess(time.time() - began, 20)
        time.sleep(3)
        self.assertFalse(os.path.exists(mark))

    def fetch(self, holes):
        """download_stream with a file each time, `holes` seconds missing from each."""
        limits = []

        def fake_run(args, limit=None, **kw):
            limits.append(limit)
            open(args[args.index("-o") + 1], "w").close()
        self.stub(shorts, run=fake_run, is_live=lambda: False, tool=lambda name: os.path.join(self.tmp.name, name),
                  hole=lambda path: holes.pop(0))
        try:
            return shorts.download_stream("7", 100.0, 236.0, "Abc-123"), limits
        except shorts.Damaged:
            return None, limits

    def left(self):
        return [n for n in os.listdir(shorts.WORK) if ".stream." in n]

    def test_a_stretch_with_a_piece_missing_is_fetched_once_more_then_refused(self):
        out, limits = self.fetch([10.0, 0.02])
        self.assertTrue(os.path.exists(out))
        self.assertEqual(limits, [shorts.FOOTAGE_LIMIT] * 2)
        os.remove(out)
        self.assertEqual(self.fetch([10.0, 10.0])[0], None)
        self.assertEqual(self.left(), [])

    def test_a_missing_piece_shows_in_the_times_of_the_packets(self):
        def packets(kinds, end=30.0):
            return json.dumps({"format": {"duration": str(end)}, "packets": [
                {"codec_type": kind, "pts_time": str(t)} for kind, times in kinds.items() for t in times]}).encode()

        def seconds(a, b):
            return [a + k / 10 for k in range(int((b - a) * 10))]
        for kinds, missing in (({"video": seconds(0, 30), "audio": seconds(0, 30)}, 0.1),
                               ({"video": seconds(0, 10) + seconds(20, 30), "audio": seconds(0, 30)}, 10.1),
                               ({"video": seconds(0, 30), "audio": seconds(6.6, 30)}, 6.6),
                               ({"video": seconds(0, 30), "audio": seconds(0, 20)}, 10.1),
                               ({"video": seconds(0, 30)}, 30.0)):
            self.stub(shorts, tool=lambda name: name, run=lambda args, **kw: mock.Mock(stdout=packets(kinds)))
            self.assertAlmostEqual(shorts.hole("x.mp4"), missing, delta=0.01)

    def test_a_fetch_that_fails_leaves_nothing_behind(self):
        def fake_run(args, limit=None, **kw):
            open(args[args.index("-o") + 1], "w").close()
            raise RuntimeError("yt-dlp failed")
        self.stub(shorts, run=fake_run, is_live=lambda: False, tool=lambda name: os.path.join(self.tmp.name, name))
        with self.assertRaises(RuntimeError):
            shorts.download_stream("7", 100.0, 236.0, "Abc-123")
        self.assertEqual(self.left(), [])

    def test_an_answer_with_an_error_in_it_does_not_mean_gone(self):
        answer = {"data": {"video": None}, "errors": [{"message": "service timeout"}]}
        self.stub(shorts.urllib.request, urlopen=lambda req, timeout=0: io.BytesIO(json.dumps(answer).encode()))
        with self.assertRaisesRegex(RuntimeError, "service timeout"):
            shorts.broadcast_gone("7")
        del answer["errors"]
        self.assertTrue(shorts.broadcast_gone("7"))


class MakingAShortFromFootage(Stubbed):
    def test_the_short_keeps_the_lead_up_and_says_so(self):
        got = {}

        def fake_render(src, ass, cam, out, start=0.0, end=None, plan=None):
            got["cut"] = (start, end)
            open(out, "w").close()

        self.stub(shorts.camfind, has_live_captions=lambda src: False,
                  find_cam=lambda src, window=None: {"crop": None, "face": None})
        heard = [{"start": a, "end": b, "raw": "word"} for a, b in talk(60.0, 100.0)]
        self.stub(shorts, sound_track=lambda *args: None, probe=lambda p: (1920, 1080, 136.0),
                  speech_parts=lambda audio: talk(60.0, 100.0),
                  decode_audio=lambda p: np.zeros(136 * RATE, np.float32), transcribe=lambda p, a=None, **kw: heard,
                  motion_profile=lambda p, window=None: [], render=fake_render, build_ass=lambda *a, **k: "",
                  without_game_voices=lambda v, words, notes=None, window=None: (words, []))
        os.makedirs(shorts.WORK, exist_ok=True)
        place = {"video": "7", "a": 100.0, "b": 236.0, "cs": 68.0, "ce": 98.0}
        info = {"url": "https://clips.twitch.tv/Abc-123", "footage": shorts.footage_text(place)}
        out = shorts.make_short(os.path.join(self.tmp.name, "Abc-123.stream.1.mp4"), info=info, out_dir=self.out,
                                hook=False)
        start, end = got["cut"]
        self.assertAlmostEqual(start, 60.0 - shorts.CONTEXT_LEAD, delta=0.3)
        self.assertGreater(end, 99.0)
        with open(os.path.splitext(out)[0] + ".txt", encoding="utf-8") as f:
            saved = shorts.txt_info(f.read())
        self.assertEqual(shorts.footage_of(saved), dict(place, gone=False))
        self.assertEqual(shorts.footage_kept(saved), (start, end))
        self.assertEqual(saved["trimmed"], "nothing.")
        self.assertTrue(saved["timeline"].startswith(f"{start:.3f} "))  # "Open from here" counts from here


class WhatACutOffShortLeft(Stubbed):
    def test_old_stretches_of_a_stream_go_and_nothing_else(self):
        # About 100 MB each, left for good when the PC or the server stopped partway.
        os.makedirs(shorts.WORK, exist_ok=True)
        old = time.time() - 25 * 3600
        for name, at in (("Abc-123.stream.12.mp4", old), ("Abc-123.held.12.mp4", old), ("Abc-123.stream.99.mp4", time.time()),
                         ("99.3.stream.12.mp4", old), ("drop.12.mp4", old)):
            path = os.path.join(shorts.WORK, name)
            open(path, "wb").close()
            os.utime(path, (at, at))
        self.stub(shorts, SERVER=True, match_priority_to_stream=lambda: "offline", recent_clips=lambda days: [])
        import server
        self.stub(server, waiting_for_pc=lambda place: "")
        shorts.watch_once()
        self.assertEqual(sorted(os.listdir(shorts.WORK)), ["Abc-123.stream.99.mp4", "drop.12.mp4"])


class OnlyTheKeptPartIsWorkedOn(Stubbed):
    """Review finding, 2026-12-22: speech-to-text, the cam and the game's subtitles ran on all 2.5 minutes of
    the stream (157 s against 62 s for the clip), and the cam was looked for in the minute before the clip."""

    def video(self, seconds=8, fps=20):
        """A small video whose brightness tells the second: 20 at 0 s, 40 at 1 s, and so on."""
        import cv2
        path = os.path.join(self.tmp.name, "stream.avi")
        out = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"MJPG"), fps, (64, 48))
        for i in range(seconds * fps):
            out.write(np.full((48, 64, 3), 20 + 20 * (i // fps), np.uint8))
        out.release()
        return path

    def test_the_cam_is_looked_for_only_in_the_window(self):
        frames = shorts.camfind.sample_frames(self.video(), n=6, window=(3.0, 5.0))
        self.assertEqual(len(frames), 6)
        self.assertTrue(all(75 <= f.mean() <= 105 for f in frames), [round(f.mean()) for f in frames])

    def test_motion_is_measured_only_in_the_window_and_still_lines_up_with_the_seconds(self):
        motion = shorts.motion_profile(self.video(), (3.0, 5.0))
        self.assertEqual(motion[:12], [0.0] * 12)  # nothing measured before 3 s
        self.assertLessEqual(len(motion), int(5.0 / shorts.STEP) + 2)
        self.assertGreater(motion[int(4.0 / shorts.STEP)], 10)  # the change at 4 s is at 4 s

    def test_the_game_subtitles_are_read_only_in_the_window(self):
        times = [t for t, _ in shorts.gametext.pictures(self.video(), (3.0, 5.0))]
        self.assertGreaterEqual(min(times), 3.0 - 0.01)
        self.assertLessEqual(max(times), 5.0 + 0.01)

    def test_a_short_from_footage_hears_and_looks_at_only_what_it_keeps(self):
        asked = {}

        def hear(p, audio=None, **kw):
            asked["seconds"] = len(audio) / RATE
            return [{"start": 1.0, "end": 1.5, "raw": "word"}]

        def cam(src, window=None):
            asked["cam"] = window
            return {"crop": None, "face": None}

        self.stub(shorts.camfind, find_cam=cam)
        self.stub(shorts, sound_track=lambda *args: None, probe=lambda p: (1920, 1080, 136.0),
                  speech_parts=lambda audio: talk(60.0, 100.0), decode_audio=lambda p: np.zeros(136 * RATE, np.float32),
                  transcribe=hear, motion_profile=lambda p, window=None: [], build_ass=lambda *a, **k: "",
                  render=lambda src, ass, cam, out, start=0.0, end=None, plan=None: open(out, "w").close(),
                  without_game_voices=lambda v, words, notes=None, window=None: asked.update(read=window) or (words, []))
        os.makedirs(shorts.WORK, exist_ok=True)
        place = {"video": "7", "a": 100.0, "b": 236.0, "cs": 68.0, "ce": 98.0}
        out = shorts.make_short(os.path.join(self.tmp.name, "Abc-123.stream.1.mp4"), out_dir=self.out, hook=False,
                                info={"url": "https://clips.twitch.tv/Abc-123", "footage": shorts.footage_text(place)})
        with open(os.path.splitext(out)[0] + ".txt", encoding="utf-8") as f:
            start, end = shorts.footage_kept(shorts.txt_info(f.read()))
        self.assertAlmostEqual(asked["seconds"], end - start, delta=0.01)
        self.assertEqual(asked["cam"], (start, end))
        self.assertEqual(asked["read"], (start, end))
        with open(os.path.splitext(out)[0] + ".txt", encoding="utf-8") as f:
            self.assertIn("SAID IN IT: WORD", f.read().upper())  # heard 1 s into the kept part: inside it

    def test_a_stream_that_cannot_be_compared_with_the_clip_falls_back_to_the_clip(self):
        # Review finding: an error while matching failed the clip, spent a try and left its file behind.
        made = []
        self.stub(shorts, download=lambda url, slug: made.append("clip") or self.empty("clip.mp4"),
                  download_stream=lambda *a: made.append("stream") or self.empty("stream.mp4"),
                  probe=lambda p: (1920, 1080, 30.0), decode_audio=lambda p: (_ for _ in ()).throw(MemoryError()))
        self.stub(shorts.camfind, has_live_captions=lambda p: False)
        src, place = shorts.fetch_clip("Abc-123", {"video": {"id": "1"}, "videoOffsetSeconds": 4172})
        self.assertIsNone(place)
        self.assertTrue(src.endswith("clip.mp4"))
        self.assertFalse(os.path.exists(os.path.join(self.tmp.name, "stream.mp4")))

    def test_a_new_version_hears_and_zooms_only_in_the_parts_it_shows(self):
        # Review finding, round 2: a re-edit heard the whole stream, and strong reactions in the minute
        # before the clip used up the zooms, which were then dropped as not shown.
        asked = {"subtitles": 0}

        def hear(p, audio=None, **kw):
            asked["seconds"] = len(audio) / RATE
            return [{"start": 1.0, "end": 1.5, "raw": "word"}]

        def zooms(src, start, end, words, cam, tune=None):
            asked["zooms"] = (start, end, [w["start"] for w in words])
            return []

        self.stub(shorts, build_ass=lambda *a, **k: "", join_pieces=lambda s, p: os.path.join(self.tmp.name, "j.mp4"),
                  render=lambda *a, **k: open(a[3], "w").close(), probe=lambda p: (1920, 1080, 136.0),
                  sound_track=lambda *a: None, decode_audio=lambda p: np.zeros(136 * RATE, np.float32),
                  transcribe=hear, find_emphasis=zooms,
                  without_game_voices=lambda v, words, notes=None, window=None: asked.update(read=window) or (words, []))
        self.stub(shorts.camfind, find_cam=lambda s, window=None: {"crop": (0, 0, 10, 10), "face": (1, 1, 2, 2)},
                  has_live_captions=lambda s: asked.update(subtitles=asked["subtitles"] + 1) or False)
        os.makedirs(shorts.WORK, exist_ok=True)
        place = {"video": "7", "a": 100.0, "b": 236.0, "cs": 68.0, "ce": 98.0}
        info = {"url": "https://clips.twitch.tv/Abc-123", "footage": shorts.footage_text(place, (44.0, 104.0))}
        out = shorts.make_version("src.mp4", {"keep": [[50, 70], [80, 104]]}, info, "PoE.mp4", 2, out_dir=self.out)
        with open(os.path.splitext(out)[0] + ".txt", encoding="utf-8") as f:  # review round 3: its own re-edit
            self.assertEqual(shorts.footage_kept(shorts.txt_info(f.read())), (50.0, 104.0))  # starts from it
        self.assertAlmostEqual(asked["seconds"], 54.0, delta=0.01)  # 50 to 104 s, not all 136 s
        self.assertEqual(asked["read"], (50, 104))
        self.assertEqual(asked["zooms"], (50, 104, [1.0]))  # heard at 51 s: 1 s into the part looked at
        self.assertEqual(asked["subtitles"], 0)  # the clip itself was checked when it was fetched

    def test_a_plan_cannot_show_the_still_picture_around_a_clip_whose_stream_is_gone(self):
        self.stub(shorts, probe=lambda p: (1920, 1080, 136.0))
        place = {"video": "7", "a": 100.0, "b": 236.0, "cs": 68.0, "ce": 98.0, "gone": True}
        info = {"url": "https://clips.twitch.tv/Abc-123", "footage": shorts.footage_text(place, (50.0, 104.0))}
        for plan in ({"keep": [[50, 104]]}, {"keep": [[70, 90]], "hook": [60, 62]}):
            with self.assertRaisesRegex(ValueError, "68.0-98.0 s"):
                shorts.make_version("src.mp4", plan, info, "PoE.mp4", 2, out_dir=self.out)

    def test_a_plan_that_keeps_nothing_named_keeps_what_the_first_cut_kept(self):
        # Review finding, round 2: without `keep`, a version showed all 136 s, the dull minute before the clip too.
        self.assertEqual(shorts.plan_pieces({}, 136.0, (44.0, 104.4)), [[44.0, 104.4]])
        self.assertEqual(shorts.plan_pieces({}, 30.0), [[0.0, 30.0]])  # a clip alone: the whole clip, as before

    def empty(self, name):
        path = os.path.join(self.tmp.name, name)
        open(path, "w").close()
        return path


class TheTeaserComesFromTheClip(Stubbed):
    def test_a_stronger_reaction_in_the_lead_up_does_not_become_the_teaser(self):
        # Found 2026-12-22 on a real short: the teaser came from chat 25 s before the clip, not its payoff.
        self.stub(shorts, find_emphasis=lambda *a, **k: [(61.0, 62.5, 9000.0, "face"), (95.0, 96.0, 3000.0, "face")])
        plan, _, _ = shorts.plan_emphasis("footage.mp4", 44.0, 104.0, [], (0, 0, 10, 10), (1, 1, 1, 1),
                                          level=False, hook_from=68.9 - 44.0)
        self.assertGreaterEqual(plan["teaser"][0], 68.9 - 44.0)
        a, _ = plan["pieces"][0]
        self.assertAlmostEqual(a, 95.0 - 0.4, delta=0.01)


class TheWatcherWaitsForTheStreamAfterANewClip(Stubbed):
    def check(self, made_ago):
        made = []
        clip = {"slug": "Abc-123", "url": "https://clips.twitch.tv/Abc-123", "title": "t",
                "ts": int(time.time() - made_ago)}
        self.stub(shorts, is_live=lambda: True, last_stream_title=lambda: "", clip_details=lambda slug: {},
                  recent_clips=lambda days=7: [clip],
                  fetch_clip=lambda slug, details=None, place=None, alone=False, kept=None, whole=False: (os.path.join(self.tmp.name, "s"), None),
                  make_short=lambda *a, **k: made.append(1) or os.path.join(self.out, "s.mp4"))
        open(os.path.join(self.tmp.name, "s"), "w").close()
        shorts.watch_once(quiet=True)
        return made, shorts.load_seen()

    def test_a_clip_made_seconds_ago_waits_without_spending_a_try(self):
        made, seen = self.check(20)
        self.assertEqual(made, [])
        self.assertNotIn("Abc-123", seen)

    def test_a_minute_and_a_half_later_it_is_made(self):
        made, seen = self.check(shorts.FOOTAGE_WAIT + 5)
        self.assertEqual(made, [1])
        self.assertIn("done", seen["Abc-123"])


    def test_a_clip_from_the_last_seconds_of_a_stream_gets_another_check(self):
        # It waited for the next scheduled run, up to 15 minutes away.
        waits, slept = [True, True, False], []
        self.stub(shorts, is_live=lambda: False, switched_off=lambda: False, watch_once=lambda days, quiet: waits.pop(0))
        self.assertTrue(shorts.watch(sleep=slept.append))
        self.assertEqual((waits, slept), ([], [shorts.LIVE_EVERY] * 2))
        waits += [True] * 9
        shorts.watch(sleep=slept.append)
        self.assertEqual(len(waits), 6)  # and no more than two, whatever the clips say

    def test_a_slow_clock_does_not_hold_a_clip_back(self):
        self.assertEqual(self.check(-600)[0], [1])


class RemakesUseTheSameFootage(Stubbed):
    LINE = "Twitch broadcast 7 from 100.000 to 236.000 s; the clip is 68.000-98.000 s of it"

    def test_a_remake_of_a_footage_short_passes_its_footage(self):
        args = app.remake_args({"url": "https://clips.twitch.tv/Abc-123", "footage": self.LINE, "opening": "70.500"})
        self.assertEqual(args[args.index("--footage") + 1], self.LINE)
        self.assertIn("--hook-at", args)  # the chosen opening, in the footage's seconds
        self.assertNotIn("--clip-only", args)

    def test_a_remake_of_an_older_short_stays_with_the_clip_alone(self):
        # Its chosen opening and cuts are in the clip's own seconds.
        args = app.remake_args({"url": "https://clips.twitch.tv/Abc-123", "opening": "12.000"})
        self.assertIn("--clip-only", args)
        self.assertNotIn("--footage", args)

    def test_a_dropped_video_has_neither(self):
        video = os.path.join(self.tmp.name, "v.mp4")
        open(video, "w").close()
        args = app.remake_args({"source": video})
        self.assertNotIn("--clip-only", args)
        self.assertNotIn("--footage", args)

    def test_the_command_line_takes_them_through_to_the_fetch(self):
        asked = {}

        def fetch(slug, details=None, place=None, alone=False, kept=None, whole=False):
            asked.update(place=place, alone=alone)
            raise RuntimeError("stop here")

        self.stub(shorts, fetch_clip=fetch, clip_details=lambda slug: {"createdAt": "2026-12-20T00:00:00Z"})
        with self.assertRaises(RuntimeError):
            shorts.make_one("https://clips.twitch.tv/Abc-123", out_dir=self.out, footage=self.LINE)
        self.assertEqual(asked["place"]["cs"], 68.0)
        with self.assertRaises(RuntimeError):
            shorts.make_one("https://clips.twitch.tv/Abc-123", out_dir=self.out, alone=True)
        self.assertEqual(asked, {"place": None, "alone": True})

    def test_a_remake_that_fails_leaves_the_clip_marked_as_made(self):
        # Marked as failed, the watcher would have made the clip a second short.
        def fetch(*a):
            raise RuntimeError(shorts.FOOTAGE_LATER)
        done = {"done": "x.mp4", "at": "2026-12-20T00:00:00"}
        self.stub(shorts, OUT_DIR=self.out, fetch_clip=fetch, clip_details=lambda slug: {"createdAt": "2026-12-20T00:00:00Z"})
        shorts.mark_seen("Abc-123", done)
        with self.assertRaises(RuntimeError):
            shorts.make_one("https://clips.twitch.tv/Abc-123", out_dir=self.out, footage=self.LINE)
        self.assertEqual(shorts.load_seen()["Abc-123"], done)
        self.assertEqual(app.why_failed("RuntimeError: " + shorts.FOOTAGE_LATER), shorts.FOOTAGE_LATER)
        self.assertEqual(app.why_failed("RuntimeError: " + shorts.FOOTAGE_LOST), shorts.FOOTAGE_LOST)

    def test_only_a_short_that_shows_the_stream_is_kept_from_a_remake_without_it(self):
        self.assertTrue(shorts.shows_around({"footage": self.LINE + ", this short keeps 50.000-104.000 s"}))
        self.assertFalse(shorts.shows_around({"footage": self.LINE + ", this short keeps 68.000-98.200 s"}))
        self.assertFalse(shorts.shows_around({}))

    def test_a_reedit_of_a_stream_that_is_gone_keeps_the_clip_and_says_so(self):
        info = {"url": "https://clips.twitch.tv/Abc-123", "footage": self.LINE + ", this short keeps 50.000-104.000 s"}
        self.assertEqual(shorts.footage_whole(info), (50.0, 104.0))
        self.stub(shorts, fetch_clip=lambda slug, details=None, place=None, alone=False, kept=None, whole=False:
                  (os.path.join(self.tmp.name, "s"), dict(place, gone=True)))
        shorts.source_of(info)
        self.assertIn(shorts.FOOTAGE_GONE, info["footage"])
        self.assertEqual(shorts.footage_whole(info), (68.0, 98.0))  # not 18 s of a still picture first

    def test_a_reedit_fetches_the_footage_and_its_version_keeps_the_line(self):
        fetched = []
        self.stub(shorts, fetch_clip=lambda slug, details=None, place=None, alone=False, kept=None, whole=False:
                  fetched.append((place, alone)) or (os.path.join(self.tmp.name, "s"), place))
        shorts.source_of({"url": "https://clips.twitch.tv/Abc-123", "footage": self.LINE})
        shorts.source_of({"url": "https://clips.twitch.tv/Abc-123"})
        self.assertEqual(fetched[0][0]["video"], "7")
        self.assertEqual(fetched[1], (None, True))


if __name__ == "__main__":
    unittest.main()
