"""A saved broadcast's best moments become one horizontal video for YouTube (the person, 2026-12-25), with
its sound evened and mastered so no part is too loud or too quiet. Same rules as test_clips.py: no
internet, no FFmpeg, no speech model, no window."""
import datetime as dt
import json
import os
import subprocess
import sys
import threading
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np  # noqa: E402

import emphasis  # noqa: E402
import locks  # noqa: E402
import shorts  # noqa: E402
import videos  # noqa: E402
import videotab  # noqa: E402
from test_features import Stubbed  # noqa: E402

STEP = videos.STEP
RATE = videos.SOUND_RATE


def talk(start, end, every=0.8):
    """Steady talk, as the speech detector finds it: a stretch every `every` seconds, each 0.5 s long."""
    out, t = [], start
    while t + 0.5 <= end:
        out.append((t, t + 0.5))
        t += every
    return out


def levels(seconds, quiet=-50.0):
    return np.full(int(seconds / STEP), quiet, np.float32)


def put(db, start, end, level):
    db[int(start / STEP):int(end / STEP)] = level
    return db


def clip(end, slug, length=30.0):
    return {"slug": slug, "title": "", "by": "someone", "start": end - length, "end": end}


def stream(length=3600.0, clips=(), chapters=None, muted=()):
    return {"video": "123", "title": "A stream", "length": length, "date": "2026-12-22", "game": "A game",
            "live": False, "muted": list(muted), "clips": list(clips),
            "chapters": chapters or [{"start": 0.0, "end": length, "game": "A game"}]}


class AnotherClips:
    """Another Clips process that holds a lock until told to let go, or is killed."""

    def __init__(self, path):
        script = ("import sys; sys.path.insert(0, sys.argv[1]); import locks\n"
                  "with locks.only_one(sys.argv[2]):\n    print('in', flush=True); sys.stdin.readline()")
        self.p = subprocess.Popen([sys.executable, "-B", "-c", script, HERE, path], stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, text=True)
        self.p.stdout.readline()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.p.kill()
        self.p.communicate()


def silence(a, b):
    return np.zeros(int((b - a) * videos.RATE), np.float32)


def tone(seconds, db, rate=RATE):
    """Two channels of a steady sound at `db` (as emphasis.frame_db measures it)."""
    t = np.arange(int(seconds * rate)) / rate
    wave = np.sqrt(2) * 10 ** (db / 20) * np.sin(2 * np.pi * 220 * t)
    return np.stack([wave, wave], axis=1).astype(np.float32)


def level_of(samples, a, b, rate=RATE):
    """The loudness of seconds a to b, in dB."""
    return float(np.median(emphasis.frame_db(samples[int(a * rate):int(b * rate)], rate)))


class WhichBroadcast(unittest.TestCase):
    def test_a_broadcast_is_named_by_its_link_or_its_number(self):
        for text in ("https://www.twitch.tv/videos/2965603702", "twitch.tv/videos/2965603702?t=1h2m",
                     "v2965603702", " 2965603702 "):
            self.assertEqual(videos.broadcast_id(text), "2965603702", text)

    def test_a_clip_link_or_a_channel_is_not_a_broadcast(self):
        for text in ("https://www.twitch.tv/inviserlive/clip/SomeClip-abc", "https://www.twitch.tv/inviserlive",
                     "", None, "videos"):
            self.assertIsNone(videos.broadcast_id(text), text)

    def test_times_read_as_youtube_writes_them(self):
        self.assertEqual(videos.clock(75), "1:15")
        self.assertEqual(videos.clock(3725.9), "1:02:05")

    def test_a_video_is_of_the_game_played_longest(self):
        s = stream(chapters=[{"start": 0, "end": 2800, "game": "R.E.P.O."}, {"start": 2800, "end": 3600, "game": "PoE"}])
        self.assertEqual(videos.main_chapter(s)["game"], "R.E.P.O.")

    def test_a_video_is_of_the_game_that_was_clipped_before_the_one_played_longest(self):
        def clip(start):
            return {"slug": f"s{start}", "title": "", "by": "", "start": float(start), "end": start + 30.0}
        games = [{"start": 0, "end": 4500, "game": "Chained Together"}, {"start": 4500, "end": 11000, "game": "Tarkov"},
                 {"start": 11000, "end": 11600, "game": "A look at PoE"}]
        s = stream(length=11600.0, chapters=games, clips=[clip(100), clip(900), clip(5000)])
        self.assertEqual(videos.main_chapter(s)["game"], "Chained Together")
        # three clips of one moment are one moment, and ten minutes of a game make no video of it
        s["clips"] = [clip(100), clip(105), clip(110), clip(5000), clip(11100), clip(11200), clip(11300)]
        self.assertEqual(videos.main_chapter(s)["game"], "Tarkov")
        # a video made again stays with the game its moments are in, whatever was clipped since
        self.assertEqual(videos.main_chapter(s, around=100.0)["game"], "Chained Together")

    def test_a_short_stream_of_one_game_still_has_its_game(self):
        self.assertEqual(videos.main_chapter(stream(length=1100.0))["game"], "A game")


class WhereTheVoicesRise(unittest.TestCase):
    def test_raised_voices_make_heat_and_game_noise_alone_makes_none(self):
        db = put(levels(600, -30.0), 300, 320, -12.0)  # voices raised for 20 s
        put(db, 450, 470, -12.0)                       # the game just as loud, nobody talking
        speech = talk(0, 440) + talk(480, 600)
        hot, lift = videos.heat(db, speech)
        self.assertGreater(hot[int(310 / STEP)], 5.0)
        self.assertEqual(float(hot[int(460 / STEP)]), 0.0)
        self.assertEqual(float(lift[int(100 / STEP)]), 0.0)  # ordinary talk is not raised

    def test_a_loud_game_after_a_quiet_one_has_its_own_usual_level(self):
        db = np.concatenate([levels(1800, -35.0), levels(1800, -20.0)])
        hot, _ = videos.heat(db, talk(0, 3600))
        self.assertLess(float(hot[int(2700 / STEP)]), 0.5)  # the second game's ordinary talk is not a moment

    def test_a_laugh_that_goes_on_is_hotter_than_one_shout(self):
        db = put(put(levels(600, -30.0), 100, 101, -10.0), 300, 315, -15.0)
        hot, _ = videos.heat(db, talk(0, 600))
        self.assertGreater(hot[int(307 / STEP)], hot[int(100 / STEP)])


class WhichMoments(unittest.TestCase):
    def test_clips_made_seconds_apart_are_one_moment(self):
        found = videos.clip_moments([clip(412, "a"), clip(418, "b"), clip(572, "c")])
        self.assertEqual([(m["start"], m["end"], m["clips"]) for m in found],
                         [(382.0, 418.0, ["a", "b"]), (542.0, 572.0, ["c"])])

    def test_a_clip_of_another_game_is_left_out(self):
        found = videos.clip_moments([clip(400, "a"), clip(3000, "b")], within=(0.0, 2800.0))
        self.assertEqual([m["clips"] for m in found], [["a"]])

    def test_a_hot_stretch_nobody_clipped_is_found_but_not_one_beside_a_clip(self):
        db = put(put(levels(1800, -30.0), 500, 520, -12.0), 1200, 1220, -12.0)
        hot, _ = videos.heat(db, talk(0, 1800))
        clipped = videos.clip_moments([clip(525, "a")])
        found = videos.heat_moments(hot, clipped)
        self.assertEqual(len(found), 1)
        self.assertAlmostEqual((found[0]["start"] + found[0]["end"]) / 2, 1210, delta=3)
        self.assertEqual(found[0]["clips"], [])

    def test_a_clipped_moment_outscores_any_unclipped_one(self):
        # The quietest clip of the R.E.P.O. stream (2026-12-25) against its loudest unclipped stretch, which
        # was 2.2 times the stream's own scale: ordinary talk, said loudly.
        hot = put(put(np.zeros(3600, np.float32), 1200, 1220, 4.37), 100, 110, 2.0)
        clipped = videos.score({"start": 495.0, "end": 525.0, "clips": ["a"]}, hot, 2.0)
        loud = videos.score({"start": 1200.0, "end": 1220.0, "clips": []}, hot, 2.0)
        self.assertGreater(clipped, loud)
        self.assertGreater(loud, videos.score({"start": 100.0, "end": 110.0, "clips": []}, hot, 2.0))
        twice = videos.score({"start": 495.0, "end": 525.0, "clips": ["a", "b"]}, hot, 2.0)
        self.assertGreater(twice, clipped)


class WhatAMomentKeeps(unittest.TestCase):
    LIMITS = (0.0, 3600.0)

    def shaped(self, speech, moment=(1000.0, 1030.0), limits=LIMITS):
        return videos.shaped({"start": moment[0], "end": moment[1], "clips": ["a"]}, speech, silence, limits)

    def test_talk_that_never_stops_brings_only_a_little_lead_up_from_a_sentences_start(self):
        speech = talk(900.0, 1100.0)
        m = self.shaped(speech)
        self.assertGreaterEqual(m["start"], 1000.0 - videos.LEAD_MOST - 0.01)
        self.assertLess(m["start"], 1000.0 - videos.LEAD_MOST + 1.5)
        self.assertTrue(any(abs(m["start"] + shorts.CONTEXT_LEAD - a) < 0.01 for a, _ in speech))
        self.assertLessEqual(m["end"], 1030.0 + videos.AFTER_MOST)
        self.assertGreater(m["end"], 1030.0 + videos.AFTER_MOST - 1.5)

    def test_quiet_around_the_moment_is_not_kept(self):
        m = self.shaped(talk(1002.0, 1028.0))
        self.assertEqual((m["start"], m["end"]), (1000.0, 1030.0))
        self.assertEqual(m["core"], (1000.0, 1030.0))

    def test_it_never_leaves_the_game_it_is_in(self):
        m = self.shaped(talk(900.0, 1100.0), limits=(995.0, 1033.0))
        self.assertEqual((m["start"], m["end"]), (995.0, 1033.0))


def heard_in(moment, *spans):
    """What there is to hear, step by step, for a stream of an hour: only the (start, end) spans."""
    busy = np.zeros(int(3600 / STEP), bool)
    for a, b in spans:
        busy[int(a / STEP):int(b / STEP)] = True
    return videos.tightened({"start": moment[0], "end": moment[1], "clips": ["a"]}, busy)


class WhatIsCutOutOfAMoment(unittest.TestCase):
    """The person, 2026-12-25: "the quiet parts cut out", and no part of a video too quiet."""
    MOMENT = (1000.0, 1040.0)

    def test_a_quiet_lead_in_is_cut_to_two_seconds_before_it_picks_up(self):
        # A clip is the half minute before someone pressed Clip: 20 s of sneaking, then the scream.
        m = heard_in(self.MOMENT, (1020, 1040))
        self.assertEqual(m["parts"], [(1018.0, 1040.0)])
        self.assertEqual((m["start"], m["end"]), (1018.0, 1040.0))

    def test_quiet_of_five_seconds_or_more_in_the_middle_is_cut_down(self):
        m = heard_in(self.MOMENT, (1000, 1010), (1018, 1040))
        self.assertEqual(m["parts"], [(1000.0, 1011.5), (1016.0, 1040.0)])
        self.assertAlmostEqual(videos.shown(m), 35.5)

    def test_a_pause_of_four_seconds_stays(self):
        m = heard_in(self.MOMENT, (1000, 1010), (1014, 1040))
        self.assertEqual(m["parts"], [(1000.0, 1040.0)])

    def test_one_word_in_the_quiet_is_not_things_picking_up(self):
        m = heard_in(self.MOMENT, (1005, 1005.5), (1020, 1040))
        self.assertEqual(m["parts"], [(1018.0, 1040.0)])

    def test_a_moment_with_nothing_to_hear_has_no_parts(self):
        self.assertEqual(heard_in(self.MOMENT)["parts"], [])
        self.assertEqual(heard_in(self.MOMENT, (1005, 1005.5))["parts"], [])

    def test_talk_counts_as_something_to_hear_and_so_does_a_scream_but_not_the_game_alone(self):
        db = put(put(levels(600, -45.0), 100, 130, -30.0), 300, 310, -12.0)
        busy = videos.heard(db, talk(100, 130) + talk(308, 312))
        self.assertTrue(busy[int(110 / STEP)])       # someone talks
        self.assertTrue(busy[int(308.5 / STEP)])     # a scream
        self.assertFalse(busy[int(302 / STEP)])      # the game as loud, nobody near it talking
        self.assertFalse(busy[int(200 / STEP)])      # nothing

    def test_a_murmur_far_under_the_talking_level_is_not_something_to_hear(self):
        # 36:56 of the R.E.P.O. stream (2026-12-25): a second of "talk" 12 to 18 dB under the rest at the
        # start of a pause made the pause look 4 s long. It was 5.5 s, and stayed in.
        db = put(put(levels(600, -45.0), 100, 130, -30.0), 130, 131, -43.0)
        busy = videos.heard(db, [(100.0, 131.0)])
        self.assertTrue(busy[int(129 / STEP)])
        self.assertFalse(busy[int(130.5 / STEP)])
        quieter = videos.heard(put(db.copy(), 110, 120, -40.0), [(100.0, 131.0)])
        self.assertTrue(quieter[int(115 / STEP)])  # someone talking quietly still counts


class WhichMomentsMakeTheVideo(unittest.TestCase):
    def moment(self, start, length, score, parts=None):
        return {"start": start, "end": start + length, "clips": [], "score": score, "core": (start, start + length),
                "parts": [(start, start + length)] if parts is None else parts}

    def test_the_best_fill_the_video_and_play_in_the_order_they_happened(self):
        found = [self.moment(100, 60, 1.0), self.moment(900, 60, 3.0), self.moment(500, 60, 2.0),
                 self.moment(1500, 60, 0.5)]
        kept = videos.pick(found, 120)
        self.assertEqual([m["start"] for m in kept], [500, 900])

    def test_one_too_long_to_fit_is_passed_over_for_a_shorter_one(self):
        found = [self.moment(100, 60, 3.0), self.moment(500, 90, 2.0), self.moment(900, 40, 1.0)]
        kept = videos.pick(found, 100)
        self.assertEqual([m["start"] for m in kept], [100, 900])

    def test_a_moment_counts_for_what_is_shown_of_it(self):
        # 90 s of stream with 50 s of quiet cut out of it fits where a full 90 s would not
        cut = self.moment(500, 90, 2.0, parts=[(500, 520), (570, 590)])
        kept = videos.pick([self.moment(100, 60, 3.0), cut], 100)
        self.assertEqual([m["start"] for m in kept], [100, 500])

    def test_a_moment_with_nothing_to_hear_is_never_kept(self):
        kept = videos.pick([self.moment(100, 60, 9.0, parts=[]), self.moment(500, 60, 1.0)], 600)
        self.assertEqual([m["start"] for m in kept], [500])

    def test_moments_seconds_apart_play_as_one_with_what_is_between_them(self):
        # 27:10-27:45 and 27:47-28:35 of the R.E.P.O. stream (2026-12-25): a fade over 2 s of the same fight
        a, b = self.moment(100, 40, 2.0), self.moment(142, 30, 1.0)
        a["clips"], b["clips"] = ["x"], ["y"]
        kept = videos.pick([a, b, self.moment(180, 30, 1.5)], 600)
        self.assertEqual([(m["start"], m["end"], m["clips"], m["parts"]) for m in kept],
                         [(100, 172, ["x", "y"], [(100, 172)]), (180, 210, [], [(180, 210)])])

    def test_moments_that_overlap_never_show_the_same_seconds_twice(self):
        first = {"start": 0.0, "end": 50.0, "parts": [(0.0, 10.0), (20.0, 50.0)], "score": 3.0, "clips": ["a"], "core": (0.0, 40.0)}
        second = {"start": 5.0, "end": 60.0, "parts": [(5.0, 12.0), (30.0, 35.0), (48.0, 60.0)], "score": 2.5,
                  "clips": ["b"], "core": (45.0, 55.0)}
        kept = videos.joined([second, first])
        self.assertEqual(len(kept), 1)
        self.assertEqual(kept[0]["parts"], [(0.0, 12.0), (20.0, 60.0)])
        self.assertEqual((kept[0]["end"], kept[0]["clips"]), (60.0, ["a", "b"]))

    def test_a_stream_gets_8_to_20_minutes_by_its_length(self):
        self.assertEqual(videos.aim(3600), 8 * 60)
        self.assertAlmostEqual(videos.aim(4 * 3600), 14.4 * 60)
        self.assertEqual(videos.aim(10 * 3600), 20 * 60)
        self.assertEqual(videos.aim(3600, minutes=5), 300)

    def test_the_opening_is_from_one_part_never_across_a_cut(self):
        lift = np.zeros(int(3600 / STEP), np.float32)
        lift[int(103 / STEP):int(105 / STEP)] = 15.0   # the loudest, in a part too short for an opening
        lift[int(130 / STEP):int(136 / STEP)] = 6.0
        best = self.moment(100, 50, 3.0, parts=[(100, 106), (120, 150)])
        a, b = videos.teaser_of([best, self.moment(900, 60, 1.0)], lift, [])
        self.assertAlmostEqual(b - a, videos.TEASER)
        self.assertTrue(120 <= a and b <= 150)
        self.assertTrue(a <= 130 and b >= 136)
        self.assertIsNone(videos.teaser_of([self.moment(100, 50, 3.0, parts=[(100, 106), (120, 127)])], lift, []))


class ThePlan(unittest.TestCase):
    def plan(self, **changes):
        db = put(put(put(levels(3600, -30.0), 590, 600, -12.0), 1975, 1995, -10.0), 2600, 2620, -12.0)
        s = stream(clips=[clip(600, "a"), clip(2000, "b"), clip(2006, "c"), clip(3300, "poe")],
                   chapters=[{"start": 0.0, "end": 2800.0, "game": "R.E.P.O."},
                             {"start": 2800.0, "end": 3600.0, "game": "Path of Exile 2"}], **changes)
        return videos.plan(s, db, talk(0, 3600), silence)

    def test_clipped_moments_and_a_loud_unclipped_one_are_kept_in_order(self):
        made = self.plan()
        self.assertEqual([m["clips"] for m in made["keep"]], [["a"], ["b", "c"], []])
        self.assertAlmostEqual(sum(made["keep"][2]["core"]) / 2, 2610, delta=3)
        self.assertEqual(made["chapter"]["game"], "R.E.P.O.")

    def test_nothing_of_the_other_game_is_in_it(self):
        self.assertFalse([m for m in self.plan()["candidates"] if m["end"] > 2800])

    def test_the_opening_is_eight_seconds_of_the_best_moment(self):
        made = self.plan()
        a, b = made["teaser"]
        best = made["keep"][1]  # clipped twice
        self.assertAlmostEqual(b - a, videos.TEASER)
        self.assertTrue(best["start"] <= a and b <= best["end"])
        self.assertTrue(a < 1995 and b > 1975)  # where the voices were raised

    def test_a_stretch_twitch_muted_is_never_shown(self):
        made = self.plan(muted=[(580.0, 640.0)])
        self.assertEqual([m["clips"] for m in made["keep"]], [["b", "c"], []])

    def test_a_moments_lead_up_and_what_comes_after_stop_at_a_muted_stretch_too(self):
        first = self.plan()["keep"][0]
        self.assertLess(first["start"], 566.0)  # with nothing muted it reaches further both ways
        self.assertGreater(first["end"], 603.0)
        first = self.plan(muted=[(540.0, 566.0), (603.0, 640.0)])["keep"][0]
        self.assertEqual(first["clips"], ["a"])
        self.assertEqual((first["start"], first["end"]), (566.0, 603.0))


class TheSound(unittest.TestCase):
    """The person, 2026-12-25: "mixed and mastered professionally ... not too loud, too quiet in any parts"."""

    def test_a_quiet_moment_and_a_loud_one_end_near_the_same_talking_level(self):
        quiet, loud = (tone(20, -34.0), [(0.0, 20.0)]), (tone(20, -12.0), [(0.0, 20.0)])
        ordinary = (tone(40, -22.0), [(0.0, 40.0)])
        usual = videos.usual_of([quiet, ordinary, loud])
        self.assertAlmostEqual(usual, -22.0, delta=0.5)
        out = [level_of(videos.evened(s, t, usual), 2, 18) for s, t in (quiet, ordinary, loud)]
        self.assertLess(max(out) - min(out), 5.0)  # they were 22 dB apart
        self.assertAlmostEqual(out[1], -22.0, delta=0.5)

    def test_ordinary_talk_is_not_turned_down_for_the_screams_after_it(self):
        # A moment that is talk and then screams (2026-12-25): matching the whole moment to the others
        # turned its talk down 9 dB with the screams.
        sound = np.concatenate([tone(15, -22.0), tone(10, -6.0)])
        out = videos.evened(sound, [(0.0, 25.0)], -22.0)
        self.assertAlmostEqual(level_of(out, 2, 12), -22.0, delta=0.5)
        self.assertLess(level_of(out, 17, 23), -22.0 + videos.OVER_TALK + 1.5)

    def test_inside_a_moment_a_shout_comes_down_and_a_mumble_comes_up(self):
        sound = np.concatenate([tone(10, -22.0), tone(4, -8.0), tone(10, -22.0), tone(4, -34.0), tone(10, -22.0)])
        out = videos.evened(sound, [(0.0, 38.0)], -22.0)
        self.assertLess(level_of(out, 11, 13), -8.0 - 6)   # the shout: at least 6 dB down
        self.assertGreater(level_of(out, 25, 27), -34.0 + 6)  # the mumble: at least 6 dB up
        self.assertAlmostEqual(level_of(out, 2, 8), -22.0, delta=0.5)  # ordinary talk left alone

    def test_a_blast_between_sentences_does_not_stay_far_above_the_talk(self):
        sound = np.concatenate([tone(10, -22.0), tone(3, -2.0), tone(10, -22.0)])
        out = videos.evened(sound, [(0.0, 9.5), (13.5, 23.0)], -22.0)
        self.assertLess(level_of(out, 10.5, 12.5), -22.0 + videos.OVER_TALK + 2.5)  # it was 20 dB over
        self.assertGreater(level_of(out, 10.5, 12.5), -22.0)  # still louder than the talk: it is a blast

    def test_quiet_game_sound_between_sentences_is_not_turned_up(self):
        sound = np.concatenate([tone(10, -22.0), tone(5, -45.0), tone(10, -22.0)])
        out = videos.evened(sound, [(0.0, 10.0), (15.0, 25.0)], -22.0)
        self.assertLess(level_of(out, 11, 14), -44.0)

    def test_each_piece_fades_in_and_out_like_its_picture(self):
        out = videos.evened(tone(5, -20.0), [(0.0, 5.0)], -20.0)
        self.assertEqual(float(np.abs(out[0]).max()), 0.0)
        self.assertLess(float(np.abs(out[-1]).max()), 1e-6)
        self.assertEqual(len(out), 5 * RATE)

    def test_a_cut_inside_a_moment_does_not_fade_the_sound(self):
        sound = tone(5, -20.0)
        whole, early = float(np.abs(sound).max()), slice(int(0.02 * RATE), int(0.1 * RATE))
        late = slice(len(sound) - int(0.1 * RATE), len(sound) - int(0.02 * RATE))
        out = videos.faded(sound, fade_in=False, fade_out=False)
        self.assertGreater(float(np.abs(out[early]).max()), 0.95 * whole)
        self.assertGreater(float(np.abs(out[late]).max()), 0.95 * whole)
        self.assertLess(float(np.abs(out[0]).max()), 0.01)   # but no click either
        self.assertLess(float(np.abs(out[-1]).max()), 0.01)
        self.assertLess(float(np.abs(videos.faded(sound)[early]).max()), 0.75 * whole)

    def test_with_nobody_talking_the_sound_is_left_as_it_was(self):
        sound = tone(5, -20.0)
        self.assertIsNone(videos.usual_of([(sound, [])]))
        self.assertAlmostEqual(level_of(videos.evened(sound, [], None), 1, 4), -20.0, delta=0.2)


READING = ("[Parsed_ebur128_0 @ 000001d2] t: {t:<10.6g} TARGET:-23 LUFS    M:{s:6.1f} S:{s:6.1f}     I: -14.3 LUFS"
           "       LRA:   1.0 LU  FTPK:  -3.2  -3.1 dBFS  TPK:  -1.9  -2.0 dBFS\n")
SUMMARY = """[Parsed_ebur128_0 @ 000001d2] Summary:

  Integrated loudness:
    I:         {whole} LUFS
    Threshold: -24.4 LUFS

  Loudness range:
    LRA:         4.6 LU
    Threshold: -34.4 LUFS
    LRA low:   -18.0 LUFS
    LRA high:  -13.4 LUFS

  True peak:
    Peak:       {peak} dBFS
"""


def meter(*parts, whole="-14.0", peak="-1.4"):
    """What FFmpeg's loudness meter prints for a sound whose 3-second readings are `parts`, each (seconds,
    level), one after the other: a reading every 0.1 s. 30 s at -14 when no parts are given."""
    lines, n = [], 0
    for seconds, level in parts or [(30, -14.0)]:
        for _ in range(int(round(seconds * 10))):
            n += 1
            lines.append(READING.format(t=n / 10, s=level))
    return "".join(lines) + SUMMARY.format(whole=whole, peak=peak)


class TheFinishedSoundIsMeasured(unittest.TestCase):
    def test_the_meter_is_read_for_the_whole_video_and_over_time(self):
        report = videos.sound_report(meter((10, -14.0), (10, -12.5), (10, -20.0)))
        self.assertEqual(report, {"lufs": -14.0, "peak": -1.4, "range": 4.6, "high": 1.5, "low": -6.0,
                                  "pause": 0.0, "loud": [], "quiet": [], "moments": []})

    def test_a_whole_moment_quieter_than_the_rest_is_named(self):
        # 9:00 of the first R.E.P.O. video (the review, 2026-12-25): 15 s that never dropped 10 dB under
        # the rest, so nothing was flagged, but were 4.2 dB quieter from start to end.
        spans = [(0.0, 20.0), (20.0, 35.0), (35.0, 55.0)]
        report = videos.sound_report(meter((20, -14.0), (15, -18.5), (20, -14.0)), spans)
        self.assertEqual(report["moments"], [[0.0, 0.0], [20.0, -4.5], [35.0, 0.0]])
        self.assertEqual(videos.sound_faults(report), ["the moment at 0:20 is 4.5 dB quieter than the rest"])
        line = videos.sound_line(report)
        self.assertIn("Its quietest moment is 4.5 dB under the rest and its loudest 0.0 over", line)
        self.assertIn("NEEDS A LOOK", line)
        louder = videos.sound_report(meter((20, -14.0), (15, -10.5), (20, -14.0)), spans)
        self.assertEqual(videos.sound_faults(louder), ["the moment at 0:20 is 3.5 dB louder than the rest"])

    def test_a_moment_is_measured_by_what_is_heard_in_it_not_by_its_pauses(self):
        report = videos.sound_report(meter((20, -14.0), (10, -14.0), (5, -40.0), (20, -14.0)),
                                     [(0.0, 20.0), (20.0, 35.0), (35.0, 55.0)])
        self.assertEqual(report["moments"][1], [20.0, 0.0])

    def test_a_few_seconds_are_no_measure_of_a_moment(self):
        report = videos.sound_report(meter((20, -14.0), (6, -20.0), (20, -14.0)),
                                     [(0.0, 20.0), (20.0, 26.0), (26.0, 46.0)])
        self.assertEqual([a for a, _ in report["moments"]], [0.0, 26.0])
        self.assertEqual(videos.sound_faults(report), [])

    def test_a_good_video_has_nothing_to_look_at(self):
        report = videos.sound_report(meter())
        self.assertEqual(videos.sound_faults(report), [])
        line = videos.sound_line(report)
        self.assertIn("-14.0 LUFS overall", line)
        self.assertIn("loudest peak -1.4 dB", line)
        self.assertNotIn("NEEDS A LOOK", line)

    def test_seconds_much_louder_than_the_rest_are_named_with_where_they_are(self):
        report = videos.sound_report(meter((70, -14.0), (2, -7.9), (20, -14.0)))
        self.assertEqual(report["loud"], [(67.1, 4.9, 6.1)])
        self.assertEqual(videos.sound_faults(report), ["too loud for 5 s from 1:07 (6.1 dB over the rest)"])
        self.assertIn("NEEDS A LOOK", videos.sound_line(report))

    def test_half_a_second_of_it_is_not_a_fault(self):
        report = videos.sound_report(meter((70, -14.0), (0.5, -7.9), (20, -14.0)))
        self.assertEqual(videos.sound_faults(report), [])
        self.assertEqual(report["high"], 6.1)

    def test_a_stretch_too_quiet_for_too_long_is_named_with_where_it_is(self):
        report = videos.sound_report(meter((70, -14.0), (4, -31.0), (20, -14.0)))
        self.assertEqual(report["quiet"], [(67.1, 6.9, -17.0)])
        self.assertEqual(videos.sound_faults(report), ["too quiet for 7 s from 1:07 (17.0 dB under the rest)"])

    def test_a_pause_between_sentences_is_not_a_fault_and_its_length_is_told(self):
        report = videos.sound_report(meter((70, -14.0), (1.5, -31.0), (20, -14.0)))
        self.assertEqual(videos.sound_faults(report), [])
        self.assertEqual(report["pause"], 4.4)
        self.assertIn("its longest quiet stretch is 4.4 s (6 or more is too quiet)", videos.sound_line(report))

    def test_a_video_too_loud_overall_or_peaking_is_named(self):
        faults = videos.sound_faults(videos.sound_report(meter((30, -11.0), whole="-11.0", peak="-0.2")))
        self.assertEqual(len(faults), 2)
        self.assertIn("-11.0 LUFS", faults[0])
        self.assertIn("-0.2 dB", faults[1])

    def test_a_meter_that_says_nothing_is_an_error_not_a_pass(self):
        with self.assertRaises(RuntimeError):
            videos.sound_report("no loudness here")
        with self.assertRaises(RuntimeError):
            videos.sound_report(SUMMARY.format(whole="-14.0", peak="-1.4"))  # the whole, but nothing over time


class TheLoudestStretchesAreTurnedDown(Stubbed):
    """A scream tamed by its level can still read 6 dB over the video on a loudness meter (2026-12-25), so
    the mix is heard through the meter and turned down where 3 seconds of it are too far over the rest."""

    def test_three_seconds_too_far_over_come_down_by_what_they_are_over_and_nothing_else_moves(self):
        _, frames = videos.readings(meter((20, -14.0), (2, -8.0), (20, -14.0)))
        gain = videos.ride_gains(frames, 42.0)
        at = lambda t: float(gain[int(round(t / videos.METER_STEP))])  # noqa: E731
        down = videos.RIDE_OVER - 6.0
        for t in (17.2, 19.0, 21.9):  # the 3 seconds before each reading that was over
            self.assertAlmostEqual(at(t), down, places=6)
        for t in (5.0, 16.0, 23.5, 40.0):
            self.assertEqual(at(t), 0.0)
        self.assertLessEqual(float(gain.max()), 0.0)  # never up
        self.assertLess(float(np.abs(np.diff(gain)).max()), -down / 8)  # slid, not jumped

    def test_a_mix_with_nothing_too_loud_is_not_touched(self):
        _, frames = videos.readings(meter((40, -14.0), (5, -11.0), (20, -30.0)))
        self.assertFalse(videos.ride_gains(frames, 65.0).any())

    def test_the_mix_itself_is_turned_down_there(self):
        path = os.path.join(self.tmp.name, "mixed.f32")
        tone(42, -20.0).tofile(path)
        self.stub(videos, measure=lambda path, raw=False, gain=None: meter((20, -14.0), (2, -8.0), (20, -14.0)))
        self.assertEqual(videos.ride(path), (0.0, 2.5))
        out = np.fromfile(path, np.float32).reshape(-1, 2)
        self.assertEqual(len(out), 42 * RATE)
        self.assertAlmostEqual(level_of(out, 18, 21), -22.5, delta=0.1)
        self.assertAlmostEqual(level_of(out, 2, 14), -20.0, delta=0.1)
        self.assertAlmostEqual(level_of(out, 26, 40), -20.0, delta=0.1)

    def test_a_whole_moment_quieter_than_the_rest_is_turned_up_but_never_one_down(self):
        spans = [(0.0, 20.0), (20.0, 35.0), (35.0, 55.0), (55.0, 61.0), (61.0, 81.0)]
        heard = meter((20, -14.0), (15, -18.5), (20, -10.0), (6, -25.0), (20, -30.0), whole="-14.0")
        gains = videos.lift_gains(heard, spans)
        self.assertEqual(gains[0], 0.0)
        self.assertAlmostEqual(gains[1], 3.5)                 # to 1 dB under the rest
        self.assertEqual(gains[2], 0.0)                        # louder than the rest: not turned down here
        self.assertEqual(gains[3], 0.0)                        # too short to measure
        self.assertEqual(gains[4], videos.MOMENT_UP)           # and never by more than that

    def test_the_mix_itself_is_turned_up_there_and_only_there(self):
        path = os.path.join(self.tmp.name, "mixed.f32")
        tone(55, -20.0).tofile(path)
        self.stub(videos, measure=lambda path, raw=False, gain=None: meter((20, -14.0), (15, -18.5), (20, -14.0)))
        self.assertEqual(videos.ride(path, [(0.0, 20.0), (20.0, 35.0), (35.0, 55.0)]), (3.5, 0.0))
        out = np.fromfile(path, np.float32).reshape(-1, 2)
        self.assertEqual(len(out), 55 * RATE)
        self.assertAlmostEqual(level_of(out, 21, 34), -16.5, delta=0.1)
        self.assertAlmostEqual(level_of(out, 1, 19), -20.0, delta=0.1)
        self.assertAlmostEqual(level_of(out, 36, 54), -20.0, delta=0.1)

    def test_moments_are_where_their_pieces_are_in_the_video(self):
        show = [piece(480), piece(600, fade_out=False), piece(300, fade_in=False), piece(1200)]
        self.assertEqual(videos.moment_spans(show), [(0.0, 8.0), (8.0, 23.0), (23.0, 43.0)])

    def test_the_gain_makes_up_for_what_the_limiter_takes(self):
        heard = []

        def measure(path, raw=False, gain=None):
            heard.append(gain)
            return meter(whole="-20.0" if gain is None else "-14.4")
        self.stub(videos, measure=measure)
        self.assertAlmostEqual(videos.gain_for("mixed.f32"), 6.4)
        self.assertEqual(heard, [None, 6.0])


def piece(frames, fade_in=True, fade_out=True, file="a.mp4", at=0.0):
    return {"file": file, "at": at, "stream": 100.0 + at, "frames": frames, "fade_in": fade_in, "fade_out": fade_out}


class ThePicture(unittest.TestCase):
    def test_each_piece_is_cut_to_its_exact_pictures_and_all_are_joined_in_order(self):
        g = videos.graph([piece(480), piece(3000), piece(2400)])
        self.assertEqual(g.count("trim=end_frame="), 3)
        self.assertIn("[0:v]fps=60,", g)
        self.assertIn("trim=end_frame=480,", g)
        self.assertIn("fade=t=out:st=7.850:d=0.15[v0];", g)
        self.assertTrue(g.endswith("[v0][v1][v2]concat=n=3:v=1:a=0[v]"))
        self.assertIn("scale=1920:1080", g)

    def test_a_moment_fades_from_and_to_black_but_a_cut_inside_it_just_cuts(self):
        chains = videos.graph([piece(600, fade_out=False), piece(900, fade_in=False)]).split(";")
        self.assertIn("fade=t=in", chains[0])
        self.assertNotIn("fade=t=out", chains[0])
        self.assertNotIn("fade=t=in", chains[1])
        self.assertIn("fade=t=out", chains[1])

    def test_a_piece_is_never_longer_in_pictures_than_its_file(self):
        self.assertEqual(videos.frames_in(8.0), 480)
        self.assertEqual(videos.frames_in(45.2166), 2712)


class Making(Stubbed):
    """make_video with Twitch, FFmpeg and the speech detector stood in for."""

    def setUp(self):
        super().setUp()
        self.videos_out = os.path.join(self.tmp.name, "videos")
        self.fetched, self.rendered = [], []
        self.db = db = put(put(levels(3600, -30.0), 590, 600, -12.0), 1975, 1995, -10.0)
        s = stream(clips=[clip(600, "a"), clip(2000, "b")])
        s["title"] = "R.E.P.O. what: to expect?"

        def fetch_sound(video, length=0.0):
            path = os.path.join(shorts.WORK, "sound.mp4")
            os.makedirs(shorts.WORK, exist_ok=True)
            open(path, "wb").close()
            return path

        def download_stream(video, a, b, name):
            path = os.path.join(shorts.WORK, f"{name}.mp4")
            with open(path, "w") as f:
                f.write(f"{a} {b}")
            self.fetched.append((a, b))
            return path

        def length_of(path):
            with open(path) as f:
                a, b = (float(x) for x in f.read().split())
            return b - a

        def render(show, sound_file, gain, out_file):
            self.rendered.append({"show": show, "sound": os.path.getsize(sound_file), "gain": gain})
            with open(out_file, "wb") as f:
                f.write(b"video")
            return out_file

        # No FFmpeg here, as on GitHub: asking where it is fails on a PC without one.
        self.stub(shorts, is_live=lambda: False, download_stream=download_stream, tool=lambda name: name,
                  probe=lambda path: (1920, 1080, length_of(path)),
                  sound_track=lambda path, a, b: tone(b - a, -24.0),
                  run=lambda args, **kw: type("P", (), {"stdout": b"", "stderr": b""})())
        self.stub(videos, about=lambda video: s, fetch_sound=fetch_sound,
                  sound_profile=lambda path, a, b: (db, talk(0, 3600)), render=render,
                  measure=self.measure)

    def measure(self, path, raw=False, gain=None):
        """The mix reads -20 before it is mastered, -14.4 under the limiter, and the finished video -14."""
        whole = -14.0 if not raw else -20.0 if gain is None else -14.4
        return meter((30, whole), whole=f"{whole:.1f}")

    def test_the_video_lands_with_its_txt_and_the_work_files_are_gone(self):
        out = videos.make_video("https://www.twitch.tv/videos/123", self.videos_out)
        self.assertEqual(sorted(os.listdir(self.videos_out)),
                         ["R.E.P.O. what to expect (2026-12-22).moments.json",
                          "R.E.P.O. what to expect (2026-12-22).mp4", "R.E.P.O. what to expect (2026-12-22).txt"])
        self.assertEqual(os.path.basename(out), "R.E.P.O. what to expect (2026-12-22).mp4")
        self.assertEqual(os.listdir(shorts.WORK), [])
        with open(os.path.splitext(out)[0] + ".txt", encoding="utf-8") as f:
            text = f.read()
        self.assertIn("Title: R.E.P.O. what: to expect?\n", text)
        self.assertIn("Twitch broadcast: https://www.twitch.tv/videos/123\n", text)
        self.assertIn("Sound: evened and mastered. -14.0 LUFS overall", text)
        self.assertIn("Opening: off\n", text)
        self.assertIn("0:00  moment 1: ", text)
        self.assertEqual(shorts.txt_info(text)["title"], "R.E.P.O. what: to expect?")

    def test_the_moments_play_in_the_order_they_happened_with_sound_exactly_as_long(self):
        videos.make_video("123", self.videos_out)
        made = self.rendered[0]
        self.assertEqual(len(made["show"]), 2)  # the two moments, and no opening: nobody asked for one
        self.assertEqual([round(a) for a, _ in self.fetched], [round(a) for a, _ in sorted(self.fetched)])
        self.assertEqual([p["stream"] for p in made["show"]], [a for a, _ in self.fetched])
        pictures = sum(p["frames"] for p in made["show"])
        self.assertEqual(made["sound"], pictures * videos.SAMPLES * 2 * 4)  # two channels of 4-byte samples
        self.assertAlmostEqual(made["gain"], 6.4)  # from -20 to YouTube's -14, and what the limiter takes

    def test_an_opening_asked_for_plays_first_and_the_txt_says_where_everything_then_is(self):
        out = videos.make_video("123", self.videos_out, opening=True)
        show = self.rendered[0]["show"]
        self.assertEqual(len(show), 3)
        self.assertEqual(show[0]["frames"], videos.frames_in(videos.TEASER))
        self.assertTrue(1975 - videos.TEASER < show[0]["stream"] < 1995)  # where the voices were raised
        self.assertEqual(show[0]["file"], show[2]["file"])  # from the best moment, fetched once
        with open(os.path.splitext(out)[0] + ".txt", encoding="utf-8") as f:
            text = f.read()
        self.assertIn("0:00  opening: 8 s of the best moment", text)
        self.assertIn("0:08  moment 1: ", text)
        self.assertNotIn("Opening: off", text)

    def test_a_moment_with_a_quiet_middle_is_fetched_once_and_shown_in_two_pieces_that_just_cut(self):
        quiet_middle = talk(0, 574) + talk(590, 3600)  # nobody says anything from 9:34 to 9:50
        self.stub(videos, sound_profile=lambda path, a, b: (self.db, quiet_middle))
        out = videos.make_video("123", self.videos_out)
        show = self.rendered[0]["show"]
        self.assertEqual(len(self.fetched), 2)
        self.assertEqual(len(show), 3)  # the first moment in two pieces, then the second
        first, second = show[0], show[1]
        self.assertEqual(first["file"], second["file"])
        self.assertEqual((first["fade_in"], first["fade_out"], second["fade_in"], second["fade_out"]),
                         (True, False, False, True))
        self.assertGreater(second["stream"] - (first["stream"] + first["frames"] / videos.FPS), 5.0)  # what was cut
        self.assertAlmostEqual(second["at"] - first["at"], second["stream"] - first["stream"])
        with open(os.path.splitext(out)[0] + ".txt", encoding="utf-8") as f:
            self.assertIn("s of quiet cut out of it", f.read())

    def test_nothing_is_fetched_or_made_while_live_or_when_twitch_cannot_be_asked(self):
        def no_answer():
            raise OSError("no internet")
        for answer in (lambda: True, no_answer):
            self.stub(shorts, is_live=answer)
            self.stub(videos, about=lambda video: self.fail("asked Twitch for the broadcast while live"))
            with self.assertRaises(RuntimeError) as e:
                videos.make_video("123", self.videos_out)
            self.assertIn("Not while live", str(e.exception))
            self.assertFalse(os.path.exists(self.videos_out))

    def test_a_failed_render_leaves_no_video_txt_or_work_files(self):
        def broken(show, sound_file, gain, out_file):
            open(out_file, "wb").close()
            raise RuntimeError("ffmpeg failed")
        self.stub(videos, render=broken)
        with self.assertRaises(RuntimeError):
            videos.make_video("123", self.videos_out)
        self.assertEqual(os.listdir(self.videos_out), [])
        self.assertEqual(os.listdir(shorts.WORK), [])

    def test_the_moments_looked_at_are_kept_beside_the_video_for_a_later_re_edit(self):
        out = videos.make_video("123", self.videos_out)
        with open(os.path.splitext(out)[0] + ".moments.json", encoding="utf-8") as f:
            kept = json.load(f)
        self.assertEqual(kept["video"], "123")
        self.assertEqual([m["clips"] for m in kept["kept"]], [["a"], ["b"]])
        self.assertEqual(kept["sound"]["lufs"], -14.0)
        self.assertEqual([len(m["parts"]) for m in kept["kept"]], [1, 1])

    def test_going_live_stops_it_and_leaves_nothing_behind(self):
        def went_live(show, sound_file, gain, out_file):
            open(out_file, "wb").close()
            raise videos.WentLive("You went live, so the video was stopped.")
        self.stub(videos, render=went_live)
        with self.assertRaises(videos.WentLive):
            videos.make_video("123", self.videos_out)
        self.assertEqual((os.listdir(self.videos_out), os.listdir(shorts.WORK)), ([], []))
        self.assertFalse(os.path.exists(videos.lock_path()))
        self.assertIsNone(shorts.KEEP_GOING)  # a short made after it in the same run is not stopped by going live

    def test_only_one_video_is_made_at_a_time(self):
        # Two that looked at the same moment both began, and each cleared away the other's work.
        with AnotherClips(videos.guard_path()):
            self.assertTrue(videos.being_made())
            with self.assertRaises(videos.NotNow):
                videos.make_video("123", self.videos_out)
        self.assertEqual(self.fetched, [])

    def test_one_that_was_killed_is_not_in_the_way_whatever_has_its_number_now(self):
        with AnotherClips(videos.guard_path()):
            with open(videos.lock_path(), "w") as f:
                f.write(str(os.getppid()))  # a number that is in use, by something else
        self.stub(shorts, checking=lambda lock=None: True)
        self.assertFalse(videos.being_made())
        self.assertTrue(os.path.isfile(videos.make_video("123", self.videos_out)))

    def test_what_twitch_muted_since_is_not_in_the_next_version(self):
        self.stub(videos, FOLDER=self.videos_out)
        first = videos.make_video("123")
        starts = [m["start"] for m in videos.read_moments(first)["candidates"]]
        one, two = videos.read_moments(first)["kept"]
        s = videos.about("123")
        self.stub(videos, about=lambda video: dict(s, muted=[(one["start"] - 5, one["end"] + 5), (two["end"] - 4, two["end"])]))
        out = videos.make_video("123", moments=starts)
        kept = videos.read_moments(out)["kept"]
        self.assertEqual([m["start"] for m in kept], [two["start"]])
        self.assertAlmostEqual(kept[0]["parts"][-1][1], two["end"] - 4)
        left = videos.read_about(out)["left_out"]
        self.assertIn(f"the moment at {videos.clock(one['start'])} of the stream, which Twitch has muted since", left)
        self.assertIn(f"part of the moment at {videos.clock(two['start'])} of the stream, which Twitch has muted since", left)
        with open(os.path.splitext(out)[0] + ".txt", encoding="utf-8") as f:
            self.assertIn("4 s cut out of it, muted by Twitch or quiet", f.read())
        self.stub(videos, about=lambda video: dict(s, muted=[(0.0, 3600.0)]))
        with self.assertRaisesRegex(RuntimeError, "Twitch has muted every moment"):
            videos.make_video("123", moments=starts)
        self.assertTrue(videotab.SAID_WHY and "Twitch has muted every moment you chose. Choose others.".startswith(videotab.SAID_WHY))

    def test_a_video_whose_making_could_not_be_noted_is_made_and_found_later(self):
        self.stub(videos, FOLDER=self.videos_out)
        real = videos.record

        def refused(video, **said):
            raise PermissionError(13, "in use")
        self.stub(videos, record=refused)
        out = videos.make_video("123")
        self.assertTrue(os.path.isfile(out))
        self.assertEqual(videos.records()["streams"], {})
        videos.save_records({"auto": True, "since": "2026-01-01T00:00:00+00:00", "streams": {}})
        ended = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=2)
        self.stub(videos, record=real, make_video=lambda video: self.fail("made it again"),
                  saved_broadcasts=lambda: [dict(stream(), ended=ended)])
        self.assertIsNone(videos.after_stream())
        self.assertEqual(videos.records()["streams"]["123"]["done"], os.path.basename(out))

    def test_while_it_is_made_every_tool_asks_whether_they_went_live_and_the_lock_says_who_makes_it(self):
        seen = {}

        def sound(video, length=0.0):
            with open(videos.lock_path()) as f:
                seen.update(lock=f.read(), asks=shorts.KEEP_GOING, making=videos.records().get("making"))
            raise videos.WentLive("You went live")
        self.stub(videos, fetch_sound=sound)
        with self.assertRaises(videos.WentLive):
            videos.make_video("123", self.videos_out)
        self.assertEqual(seen["lock"], str(os.getpid()))
        self.assertTrue(callable(seen["asks"]))
        self.assertEqual((seen["making"]["video"], seen["making"]["title"]), ("123", "R.E.P.O. what: to expect?"))
        self.assertNotIn("making", videos.records())
        self.assertFalse(os.path.exists(videos.lock_path()))

    def test_a_video_made_into_the_folder_is_noted_so_its_stream_gets_no_second_one(self):
        self.stub(videos, FOLDER=self.videos_out)
        out = videos.make_video("123")
        self.assertEqual(videos.records()["streams"]["123"]["done"], os.path.basename(out))

    def test_a_moment_twitch_gives_with_a_piece_missing_is_left_out_and_the_rest_made(self):
        whole = shorts.download_stream

        def damaged(video, a, b, name):
            if name.endswith(".0"):
                raise shorts.Damaged("Twitch gave the broadcast with 10.0 s missing")
            return whole(video, a, b, name)
        self.stub(shorts, download_stream=damaged)
        out = videos.make_video("123", self.videos_out)
        self.assertEqual(len(videos.read_moments(out)["kept"]), 1)
        self.assertEqual(len(videos.read_moments(out)["candidates"]), 2)

        def all_damaged(*a):
            raise shorts.Damaged("missing")
        self.stub(shorts, download_stream=all_damaged)
        with self.assertRaisesRegex(RuntimeError, "none of that broadcast's moments whole"):
            videos.make_video("123", self.videos_out)

    def test_a_made_video_stays_made_when_the_list_cannot_be_written_at_the_end(self):
        # It counted as failed: an hour later the watcher would have made it again.
        real = videos.save_records

        def refused(data):
            if not data.get("making") and not os.path.exists(videos.lock_path()):
                raise PermissionError(13, "in use")
            real(data)
        self.stub(videos, save_records=refused, FOLDER=self.videos_out)
        self.assertTrue(os.path.isfile(videos.make_video("123")))
        self.assertIn("done", videos.records()["streams"]["123"])
        self.assertFalse(os.path.exists(videos.lock_path()))

    def test_the_list_is_written_once_the_tab_lets_go_of_it(self):
        real, refused = os.replace, []

        def held(a, b):
            if len(refused) < 3:
                refused.append(a)
                raise PermissionError(13, "in use")
            real(a, b)
        with mock.patch.object(videos.os, "replace", held):
            videos.save_records({"auto": False, "streams": {}})
        self.assertFalse(videos.records()["auto"])

    def test_the_window_that_started_it_may_close(self):
        # The next line it logged went to a window no longer there, and the video ended without a word.
        class Closed:
            def write(self, text):
                raise BrokenPipeError(32, "Broken pipe")

            def flush(self):
                pass
        with mock.patch.object(sys, "stdout", Closed()):
            self.assertTrue(os.path.isfile(videos.make_video("123", self.videos_out)))
            sys.stdout.close()
        with mock.patch.object(sys, "stdout", Closed()), self.assertRaises(OSError):
            shorts.log("  failed: you went live")
        with open(shorts.LOG, encoding="utf-8") as f:
            self.assertIn("you went live", f.read())  # said in Activity even with nobody there to print it to

    def test_what_a_cut_off_video_left_is_cleared_and_nothing_else(self):
        os.makedirs(shorts.WORK, exist_ok=True)
        os.makedirs(self.videos_out)
        for name in ("99.sound.12.mp4", "99.mixed.12.f32", "99.3.stream.12.mp4", "SomeClip.stream.12.mp4", "SomeClip.12.mp4"):
            open(os.path.join(shorts.WORK, name), "wb").close()
        for name in ("Old (2026-12-01).part.mp4", "Mine.mp4"):
            open(os.path.join(self.videos_out, name), "wb").close()
        videos.make_video("123", self.videos_out)
        self.assertEqual(sorted(os.listdir(shorts.WORK)), ["SomeClip.12.mp4", "SomeClip.stream.12.mp4"])
        left = os.listdir(self.videos_out)
        self.assertIn("Mine.mp4", left)
        self.assertNotIn("Old (2026-12-01).part.mp4", left)

    def test_a_full_disk_is_said_before_anything_is_fetched(self):
        self.stub(videos, ROOM=10 ** 18)
        with self.assertRaises(videos.NotNow) as e:
            videos.make_video("123", self.videos_out)
        self.assertIn("enough room", str(e.exception))
        self.assertEqual(self.fetched, [])

    def test_the_moments_chosen_make_the_next_version_and_the_first_stays(self):
        first = videos.make_video("123", self.videos_out)
        looked_at = videos.read_moments(first)["candidates"]
        self.fetched.clear()
        second = videos.make_video("123", self.videos_out, moments=[looked_at[1]["start"]])
        self.assertEqual(os.path.basename(second), "R.E.P.O. what to expect (2026-12-22) v2.mp4")
        self.assertTrue(os.path.isfile(first))
        self.assertEqual([round(a, 3) for a, _ in self.fetched], [looked_at[1]["start"]])
        self.assertEqual(videos.read_about(second)["version"], 2)
        self.assertEqual(len(videos.read_moments(second)["candidates"]), len(looked_at))  # the rest can still be ticked

    def test_a_moment_that_is_not_in_the_list_makes_nothing(self):
        videos.make_video("123", self.videos_out)
        self.fetched.clear()
        with self.assertRaises(RuntimeError):
            videos.make_video("123", self.videos_out, moments=[1.0])
        self.assertEqual(self.fetched, [])


class ChoosingByHand(unittest.TestCase):
    def test_a_moment_left_out_does_not_come_back_between_two_that_are_close(self):
        def at(a, b):
            return {"start": a, "end": b, "parts": [(a, b)], "score": 1.0, "clips": [], "core": (a, b)}
        looked_at = [at(0.0, 20.0), at(21.0, 24.0), at(25.0, 40.0)]
        self.assertEqual([m["parts"] for m in videos.chosen(looked_at, [0.0, 25.0])], [[(0.0, 20.0)], [(25.0, 40.0)]])
        self.assertEqual(len(videos.chosen(looked_at, [0.0, 21.0, 25.0])), 1)


class StoppingWhenLive(Stubbed):
    def test_many_short_tools_in_a_row_ask_too(self):
        def live():
            raise videos.WentLive("You went live")
        self.stub(shorts, KEEP_GOING=live)
        with self.assertRaises(videos.WentLive):
            shorts.run([sys.executable, "-c", "pass"])

    def test_a_tool_of_a_video_that_runs_long_asks_while_it_runs(self):
        asked = []

        def live():
            asked.append(1)
            if len(asked) > 1:
                raise videos.WentLive("You went live")
        self.stub(shorts, KEEP_GOING=live)
        began = time.time()
        with self.assertRaises(videos.WentLive):
            shorts.run([sys.executable, "-c", "import time; time.sleep(60)"])
        self.assertLess(time.time() - began, 30)

    def test_a_long_command_goes_through_a_file(self):
        ran = []

        def run(args, **kw):
            ran.append(args)
            with open(args[args.index("-/filter_complex") + 1], encoding="utf-8") as f:
                self.assertIn("concat", f.read())
        self.stub(shorts, run=run, encoders=lambda: [["-c:v", "a"]], tool=lambda name: name)
        show = [{"file": "C:/Users/someone/AppData/Local/Clips data/work/2967507716.99.stream.123456.mp4", "at": 1.0,
                 "stream": 0.0, "frames": 60, "fade_in": True, "fade_out": True}] * 120
        mixed = os.path.join(self.tmp.name, "x.f32")
        videos.render(show, mixed, 0.0, os.path.join(self.tmp.name, "o.mp4"))
        self.assertLess(len(" ".join(ran[0])), 32767)
        self.assertFalse(os.path.exists(mixed + ".graph"))

    def test_twitch_is_asked_now_and_then_and_live_raises(self):
        now, asked = [0.0], []
        self.stub(shorts, is_live=lambda: asked.append(now[0]) or now[0] >= 60)
        check = videos.staying_offline(ask_every=30, clock_now=lambda: now[0])
        check()
        now[0] = 29.0
        check()
        self.assertEqual(asked, [])
        now[0] = 31.0
        check()
        self.assertEqual(asked, [31.0])
        now[0] = 62.0
        with self.assertRaises(videos.WentLive):
            check()

    def test_twitch_not_answering_for_a_while_stops_it_but_one_hiccup_does_not(self):
        now = [0.0]

        def no_answer():
            raise OSError("no internet")
        self.stub(shorts, is_live=no_answer)
        check = videos.staying_offline(ask_every=30, clock_now=lambda: now[0])
        now[0] = 31.0
        check()
        with self.assertRaises(videos.WentLive):  # asked again at once, not half a minute later: they may be live
            for _ in range(videos.UNSURE_MOST - 1):
                now[0] += videos.ASK_AGAIN
                check()
        self.assertLess(now[0], 45)

    def test_a_running_tool_is_stopped_with_what_it_started(self):
        started = time.time()

        def live():
            raise videos.WentLive("You went live")
        script = ("import subprocess, sys, time; p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']); "
                  "print(p.pid, flush=True); time.sleep(60)")
        with self.assertRaises(videos.WentLive):
            shorts.run_watched([sys.executable, "-c", script], live, every=1)
        self.assertLess(time.time() - started, 30)

    def test_a_tool_that_ends_by_itself_gives_what_it_printed(self):
        p = shorts.run_watched([sys.executable, "-c", "print('x' * 200000)"], lambda: None, every=5)
        self.assertEqual((p.returncode, len(p.stdout.strip())), (0, 200000))

    def test_the_next_encoder_is_not_tried_when_the_person_went_live(self):
        tried = []

        def run(args, **kw):
            tried.append(args)
            raise videos.WentLive("You went live")
        self.stub(shorts, run=run, encoders=lambda: [["-c:v", "a"], ["-c:v", "b"]], tool=lambda name: name)
        show = [{"file": "x.mp4", "at": 0.0, "stream": 0.0, "frames": 60, "fade_in": True, "fade_out": True}]
        with self.assertRaises(videos.WentLive):
            videos.render(show, os.path.join(self.tmp.name, "x.f32"), 0.0, os.path.join(self.tmp.name, "o.mp4"))
        self.assertEqual(len(tried), 1)


NOW = dt.datetime(2026, 12, 26, 2, 0, tzinfo=dt.timezone.utc)


def saved(video, hours_ago, length=3 * 3600.0, live=False):
    """One of Twitch's saved broadcasts that ended hours_ago before NOW."""
    return {"video": video, "title": f"Stream {video}", "length": length, "date": "2026-12-25", "game": "A game",
            "ended": NOW - dt.timedelta(hours=hours_ago), "live": live}


class TheWholeStreamsSound(Stubbed):
    def test_a_fetch_that_stalls_ends_and_leaves_no_pieces(self):
        # It had no limit: one stalled connection, and no video and no check for clips ever again.
        limits = []

        def stalls(args, limit=None, **kw):
            limits.append(limit)
            for left in ("", "-Frag7", ".ytdl"):
                open(args[args.index("-o") + 1] + left, "wb").close()
            raise RuntimeError("yt-dlp was stopped: not done")
        self.stub(shorts, run=stalls, tool=lambda name: name)
        for length in (3600.0, 36000.0):
            with self.assertRaises(RuntimeError):
                videos.fetch_sound("123", length)
        self.assertEqual(limits, [1800.0, 7200.0])
        self.assertEqual(os.listdir(shorts.WORK), [])


class TheRecords(Stubbed):
    def setUp(self):
        super().setUp()
        self.stub(videos, RECORDS=None)

    def test_a_file_that_cannot_be_read_is_never_written_over(self):
        # Taken for an empty one, it switched the videos back on and forgot which streams had theirs.
        os.makedirs(shorts.STATE, exist_ok=True)
        with open(videos.records_path(), "w") as f:
            f.write('{"auto": false, "streams": {"1": {"do')
        videos.making("123", "A stream")
        videos.making()
        self.assertRaises(ValueError, videos.record, "123", done="x.mp4")
        with open(videos.records_path()) as f:
            self.assertEqual(f.read(), '{"auto": false, "streams": {"1": {"do')
        self.assertFalse(videos.records()["auto"])
        self.stub(videos, make_video=lambda video: self.fail("made one"), saved_broadcasts=lambda: self.fail("asked"))
        self.assertIsNone(shorts.videos_after_stream())

    def test_two_that_change_it_at_once_both_count(self):
        def many(n):
            for i in range(20):
                videos.record(f"{n}{i:02}", done="x.mp4")
        both = [threading.Thread(target=many, args=(n,)) for n in (1, 2, 3)]
        for t in both:
            t.start()
        for t in both:
            t.join()
        self.assertEqual(len(videos.records()["streams"]), 60)


class AfterAStream(Stubbed):
    def setUp(self):
        super().setUp()
        self.stub(videos, FOLDER=None, RECORDS=None)
        self.data = {"auto": True, "since": (NOW - dt.timedelta(hours=24)).isoformat(), "streams": {}}

    def due(self, *broadcasts):
        return [b["video"] for b in videos.due(broadcasts, self.data, NOW)]

    def test_a_stream_that_ended_gets_one_the_oldest_first(self):
        self.assertEqual(self.due(saved("2", 3), saved("1", 9)), ["1", "2"])

    def test_not_a_short_one_nor_one_still_on_nor_one_that_just_ended(self):
        self.assertEqual(self.due(saved("1", 3, length=19 * 60.0), saved("2", 3, live=True), saved("3", 0.3)), [])

    def test_the_streams_from_before_it_was_there_are_left_alone(self):
        self.assertEqual(self.due(saved("1", 30), saved("2", 200)), [])

    def test_one_made_or_with_nothing_in_it_is_not_made_again_and_a_failed_one_three_times_at_most(self):
        old = (NOW - dt.timedelta(hours=2)).isoformat()
        for had, again in (({"done": "x.mp4", "at": old}, False), ({"skipped": "nothing", "at": old}, False),
                           ({"failed": "x", "tries": 1, "at": old}, True), ({"failed": "x", "tries": 3, "at": old}, False),
                           ({"failed": "x", "tries": 1, "at": NOW.isoformat()}, False),
                           ({"waits": "no room", "tries": 0, "at": NOW.isoformat()}, True)):
            self.data["streams"] = {"1": had}
            self.assertEqual(bool(self.due(saved("1", 3))), again, had)

    def after(self, make, broadcasts):
        self.stub(videos, make_video=make, saved_broadcasts=lambda: broadcasts, SETTLE=dt.timedelta(0))
        return videos.after_stream()

    def soon(self, video):
        b = saved(video, 0)
        b["ended"] = dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=5)
        return b

    def test_the_first_run_only_marks_where_it_begins(self):
        made = []
        self.after(made.append, [self.soon("1")])
        self.assertEqual(made, [])
        self.assertTrue(videos.records()["since"])

    def begin(self, **more):
        videos.save_records(dict({"auto": True, "since": "2026-01-01T00:00:00+00:00", "streams": {}}, **more))

    def test_switched_off_it_does_not_even_ask_twitch(self):
        self.begin(auto=False)
        self.stub(videos, saved_broadcasts=lambda: self.fail("asked Twitch"))
        self.assertIsNone(videos.after_stream())

    def test_one_a_run_and_a_failure_is_counted_and_said(self):
        self.begin()
        made = []

        def fails(video):
            made.append(video)
            raise RuntimeError("ffmpeg failed")
        self.after(fails, [self.soon("1"), self.soon("2")])
        self.assertEqual(made, ["1"])
        had = videos.records()
        self.assertEqual((had["streams"]["1"]["tries"], had["streams"]["1"]["failed"]), (1, "ffmpeg failed"))
        self.assertNotIn("making", had)

    def test_going_live_is_no_try_and_the_minute_checks_start_again(self):
        self.begin()

        def live(video):
            raise videos.WentLive("You went live")
        self.assertEqual(self.after(live, [self.soon("1")]), "live")
        self.assertEqual(videos.records()["streams"], {})

    def test_nothing_in_a_stream_is_said_once_and_not_tried_again(self):
        self.begin()

        def nothing(video):
            raise videos.NothingToKeep("No moment worth keeping")
        self.after(nothing, [self.soon("1")])
        self.assertIn("skipped", videos.records()["streams"]["1"])

    def test_a_broadcast_twitch_gives_no_answer_about_is_tried_again(self):
        # An empty answer was taken for "gone": no video, no second try, and nothing said in the tab.
        self.stub(shorts, gql=lambda query, strict=False: {"video": None})
        with self.assertRaises(RuntimeError) as e:
            videos.about("1")
        self.assertNotIsInstance(e.exception, videos.NothingToKeep)
        self.begin()

        def gone(video):
            raise e.exception
        self.after(gone, [self.soon("1")])
        self.assertEqual(videos.records()["streams"]["1"]["tries"], 1)

    def test_nothing_is_begun_while_another_video_is_being_made(self):
        self.begin()
        made = []
        with AnotherClips(videos.guard_path()):
            self.after(made.append, [self.soon("1")])
        self.assertEqual(made, [])
        self.after(made.append, [self.soon("1")])
        self.assertEqual(made, ["1"])

    def test_the_stream_that_is_on_when_clips_updates_gets_its_video(self):
        # Where it begins was set at the first check after the stream, so that stream had none.
        live, seen = iter([True, False]), []

        def ends(seconds):
            seen.append(videos.records().get("since"))
        self.stub(videos, saved_broadcasts=lambda: [], make_video=lambda video: None)
        self.stub(shorts, watch_once=lambda days, quiet=False: None, is_live=lambda: next(live), switched_off=lambda: False)
        self.assertTrue(shorts.watch(sleep=ends))
        self.assertTrue(seen[0])
        self.assertEqual(videos.records()["since"], seen[0])
        self.stub(shorts, SERVER=True)
        self.stub(videos, begin=lambda: self.fail("the server looked at videos"))
        shorts.videos_from_now_on()

    def test_no_room_waits_and_does_not_use_up_a_try(self):
        self.begin(streams={"1": {"failed": "x", "tries": 1, "at": "2026-01-01T00:00:00"}})

        def full(video):
            raise videos.NotNow("There isn't enough room")
        self.after(full, [self.soon("1")])
        self.assertEqual(videos.records()["streams"]["1"]["tries"], 1)

    def test_the_watcher_makes_it_only_once_offline_and_goes_back_to_checking_when_live(self):
        order, live = [], iter([True, False, True, False])
        answers = iter(["live", None])
        self.stub(shorts, watch_once=lambda days, quiet=False: order.append("clips"), is_live=lambda: next(live),
                  switched_off=lambda: False, videos_after_stream=lambda: order.append("video") or next(answers))
        self.assertTrue(shorts.watch(sleep=lambda s: None))
        self.assertEqual(order, ["clips", "clips", "video", "clips", "clips", "video"])

    def test_the_server_makes_no_videos_and_a_failure_never_stops_the_watcher(self):
        self.stub(videos, after_stream=lambda: self.fail("the server made a video"))
        self.stub(shorts, SERVER=True)
        self.assertIsNone(shorts.videos_after_stream())

        def broken():
            raise OSError("no internet")
        self.stub(shorts, SERVER=False)
        self.stub(videos, after_stream=broken)
        self.assertIsNone(shorts.videos_after_stream())


class Tab(videotab.VideoTab):
    def __init__(self):
        self.started, self.busy = [], set()

    def _busy(self, key):
        return key in self.busy

    def _shorts(self):
        return ["shorts"]

    def _start(self, label, args, after=None, key=None):
        self.started.append((label, args, after, key))
        return "job"


class TheTab(Stubbed):
    def setUp(self):
        super().setUp()
        self.where = os.path.join(self.tmp.name, "videos to post")
        self.stub(videos, FOLDER=self.where, RECORDS=None)
        self.stub(videotab, JUDGING=None)
        self.api = Tab()

    def video(self, number="123", version=1, name=None, moments=True):
        os.makedirs(self.where, exist_ok=True)
        name = name or f"A stream{f' v{version}' if version > 1 else ''}.mp4"
        path = os.path.join(self.where, name)
        with open(path, "wb") as f:
            f.write(b"video")
        s = stream(clips=[clip(600, "a")])
        s["video"] = number
        one = {"start": 100.0, "end": 130.0, "parts": [(100.0, 130.0)], "score": 3.0, "clips": ["a"], "core": (100.0, 130.0)}
        two = {"start": 500.0, "end": 540.0, "parts": [(500.0, 510.0), (520.0, 540.0)], "score": 1.0, "clips": [], "core": (500.0, 540.0)}
        with open(os.path.splitext(path)[0] + ".txt", "w", encoding="utf-8") as f:
            f.write(videos.description(s, {"chapter": s["chapters"][0]}, [one], None,
                                       videos.sound_line(videos.sound_report(meter())), version))
        if moments:
            with open(os.path.splitext(path)[0] + ".moments.json", "w", encoding="utf-8") as f:
                json.dump({"video": number, "teaser": None, "kept": [one], "candidates": [one, two]}, f)
        return name

    def judge(self, name, **scores):
        for row in videotab.ROWS:
            self.assertTrue(self.api.video_score("123", name, row, scores.get(row, 7))["ok"])

    def test_two_windows_that_save_at_once_both_count(self):
        name = self.video()
        with videotab.judging_alone():
            other = threading.Thread(target=self.api.video_score, args=("123", name, "Sound", 9))
            other.start()
            time.sleep(0.2)
            videotab.save_judging({"123": {"versions": {"1": {"scores": {"Pacing": 4}}}}})
        other.join()
        self.assertEqual(videotab.load_judging()["123"]["versions"]["1"]["scores"], {"Pacing": 4, "Sound": 9})

    def test_the_tab_says_when_the_list_of_streams_cannot_be_read(self):
        os.makedirs(shorts.STATE, exist_ok=True)
        with open(videos.records_path(), "w") as f:
            f.write("{")
        self.assertIn("videos.json", self.api.videos()["problem"])
        self.assertFalse(self.api.video_auto(True)["ok"])
        with open(videos.records_path()) as f:
            self.assertEqual(f.read(), "{")

    def test_a_video_shows_with_its_moments_and_what_to_paste(self):
        self.video()
        item = self.api.videos()["items"][0]
        self.assertEqual((item["key"], item["version"], item["finished"]), ("123", 1, False))
        self.assertEqual([(m["in"], m["at"], m["seconds"]) for m in item["moments"]], [(True, 0.0, 30.0), (False, None, 30.0)])
        self.assertEqual(item["title"], "A stream")
        self.assertIn("from December 22, 2026", item["text"])
        self.assertIn(f"twitch.tv/{shorts.CHANNEL}", item["text"])

    def test_it_is_finished_only_with_every_row_scored_and_can_go_back(self):
        name = self.video()
        self.api.video_score("123", name, "Moments", 8)
        self.assertFalse(self.api.video_finish("123", name, True)["ok"])
        self.assertEqual(self.api.video_count()["todo"], 1)
        self.judge(name)
        self.assertTrue(self.api.video_finish("123", name, True)["ok"])
        self.assertEqual(self.api.video_count()["todo"], 0)
        self.api.video_finish("123", name, False)
        self.assertEqual(self.api.videos()["items"][0]["scores"]["Overall"], 7)

    def test_a_new_version_starts_blank_and_a_late_score_for_the_old_one_is_refused(self):
        old = self.video()
        self.judge(old)
        self.api.video_finish("123", old, True)
        self.api.video_posted("123", old, True)
        self.api.video_text("123", old, "title", "My own title")
        new = self.video(version=2)
        item = self.api.videos()["items"][0]
        self.assertEqual((item["name"], item["scores"], item["finished"], item["posted"]), (new, {}, False, None))
        self.assertEqual(item["title"], "My own title")
        self.assertFalse(self.api.video_score("123", old, "Overall", 1)["ok"])

    def test_scores_that_cannot_be_read_are_never_written_over(self):
        name = self.video()
        os.makedirs(os.path.dirname(videotab.judging_path()), exist_ok=True)
        with open(videotab.judging_path(), "w") as f:
            f.write("{half")
        self.assertTrue(self.api.videos()["problem"])
        self.assertFalse(self.api.video_score("123", name, "Overall", 9)["ok"])
        with open(videotab.judging_path()) as f:
            self.assertEqual(f.read(), "{half")

    def test_the_moments_ticked_make_the_next_version_and_then_the_old_one_moves(self):
        name = self.video()
        self.assertFalse(self.api.remake_video("123", name, [])["ok"])
        self.assertTrue(self.api.remake_video("123", name, [500.0, 100.0])["ok"])
        _, args, after, key = self.api.started[0]
        self.assertEqual(args, ["shorts", "video", "make", "123", "--out", self.where, "--moments", "100.000,500.000"])
        self.assertEqual(key, "video:123")
        new = self.video(version=2)
        after(os.path.join(self.where, new))
        self.assertEqual(sorted(os.listdir(self.where)), ["A stream v2.moments.json", "A stream v2.mp4", "A stream v2.txt", "other versions"])
        self.assertEqual(len(os.listdir(os.path.join(self.where, "other versions"))), 3)

    def test_a_version_left_behind_goes_to_the_older_ones_later(self):
        self.video()
        new = self.video(version=2)
        self.api.busy.add("video:123")
        self.api.videos()
        self.assertEqual(len([n for n in os.listdir(self.where) if n.endswith(".mp4")]), 2)
        self.api.busy.clear()
        self.assertEqual([i["name"] for i in self.api.videos()["items"]], [new])
        self.assertTrue(self.api.video_aside("123", new)["ok"])
        self.assertEqual(self.api.videos()["items"], [])  # version 1 does not come back

    def test_a_note_still_being_typed_when_the_new_version_lands_stays_with_the_old_one(self):
        old = self.video()
        self.api.video_score("123", old, "Moments", 5)
        new = self.video(version=2)
        self.api.videos()
        self.assertTrue(self.api.video_note("123", old, "Too much walking")["ok"])
        self.assertEqual(self.api.videos()["items"][0]["note"], "")
        with open(videotab.judging_path(), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["123"]["versions"]["1"]["note"], "Too much walking")
        self.assertTrue(self.api.video_score("123", old, "Moments", 5)["gone"])
        self.assertTrue(self.api.video_note("123", new, "Better")["ok"])
        self.assertTrue(self.api.video_note("123", "Never.mp4", "x")["gone"])

    def test_a_video_the_player_holds_for_a_moment_still_moves(self):
        name, real, refused = self.video(), os.rename, []

        def held(a, b):
            if len(refused) < 2:
                refused.append(a)
                raise PermissionError(13, "in use")
            real(a, b)
        self.stub(videotab.time, sleep=lambda s: None)
        self.stub(videotab.os, rename=held)
        self.assertTrue(self.api.video_aside("123", name)["ok"])

    def test_a_video_that_cannot_move_whole_stays_whole(self):
        name, real = self.video(), os.rename

        def held(a, b):
            if a.endswith(".moments.json"):
                raise PermissionError(13, "in use")
            real(a, b)
        self.stub(videotab.time, sleep=lambda s: None)
        self.stub(videotab.os, rename=held)
        self.assertFalse(self.api.video_aside("123", name)["ok"])
        self.assertEqual(len([n for n in os.listdir(self.where) if n.startswith("A stream")]), 3)

    def test_a_file_that_cannot_be_read_never_takes_the_window_with_it(self):
        good = self.video()
        self.video(number="456", name="Other.mp4")
        with open(os.path.join(self.where, "Other.txt"), "wb") as f:
            f.write(b"Title: caf\xe9\nTwitch broadcast: https://www.twitch.tv/videos/456\n")
        with open(os.path.join(self.where, "Other.moments.json"), "w") as f:
            f.write('{"kept": [1], "candidates": [{"start": 2}]}')
        self.assertEqual(self.api.video_count()["todo"], 2)
        self.assertEqual({i["name"]: len(i["moments"]) for i in self.api.videos()["items"]}, {good: 2, "Other.mp4": 0})

        def refused(*a):
            raise PermissionError(13, "in use")
        self.stub(videotab, load_judging=refused)
        self.assertEqual(self.api.video_count()["todo"], 2)
        self.assertTrue(self.api.videos()["problem"])

    def test_an_old_failure_is_no_longer_said(self):
        now = dt.datetime.now()
        videos.save_records({"auto": True, "streams": {
            "1": {"failed": "x", "tries": 1, "at": now.isoformat()},
            "2": {"failed": "x", "tries": 3, "at": (now - dt.timedelta(days=5)).isoformat()}}})
        self.assertEqual([t["video"] for t in self.api.videos()["trouble"]], ["1"])

    def test_a_stream_with_a_video_or_one_being_made_is_not_made_twice(self):
        self.video()
        self.assertFalse(self.api.make_video("123")["ok"])
        self.api.busy.add("video:456")
        self.assertFalse(self.api.make_video("456")["ok"])
        self.assertFalse(self.api.make_video("https://www.twitch.tv/inviserlive")["ok"])
        self.assertTrue(self.api.make_video("789", "Fun")["ok"])

    def test_set_aside_and_brought_back_whole(self):
        name = self.video()
        self.assertTrue(self.api.video_aside("123", name)["ok"])
        self.assertEqual(self.api.videos()["items"], [])
        self.assertEqual(self.api.videos()["aside"][0]["name"], name)
        self.assertTrue(self.api.video_restore(name)["ok"])
        self.assertEqual(len(self.api.videos()["items"][0]["moments"]), 2)

    def test_switching_it_on_again_leaves_the_streams_from_while_it_was_off(self):
        videos.save_records({"auto": False, "since": "2026-01-01T00:00:00+00:00", "streams": {}})
        self.api.video_auto(True)
        self.assertGreater(videos.records()["since"], "2026-02")

    def test_the_streams_twitch_has_say_which_have_a_video(self):
        self.video()
        self.stub(videos, saved_broadcasts=lambda: [saved("456", 3), saved("123", 9)])
        self.assertEqual([(s["video"], s["here"]) for s in self.api.saved_streams()["streams"]], [("456", False), ("123", True)])


if __name__ == "__main__":
    unittest.main()
