"""Tests for the person's notes of 2026-11-28 and 29: big reactions shown bigger (the whole person for
arms and hands, a punch-in for a face), the strongest moment first, the talking evened out, and the
second listen for missed lines. Same rules as test_clips.py: no internet, no FFmpeg, no speech model."""
import os
import re
import sys
import unittest

import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import emphasis  # noqa: E402
import shorts  # noqa: E402
from test_features import Stubbed  # noqa: E402


def word(start, raw, length=0.3):
    return {"start": start, "end": start + length, "raw": raw}


def calm_track(seconds, seed=1):
    """A person sitting and talking: small, steady movement."""
    rng = np.random.default_rng(seed)
    n = int(seconds / emphasis.STEP)
    return {"change": 2 + rng.random(n), "mouth": 0.1 + 0.05 * rng.random(n),
            "shift": 1 + rng.random(n), "away": 1.5 + 0.5 * rng.random(n)}


def steady_voice(seconds, level=0.1):
    t = np.arange(int(seconds * 16000)) / 16000
    return (level * np.sin(2 * np.pi * 200 * t)).astype(np.float32)


class FindingBigMoments(unittest.TestCase):
    def moments(self, track, words, seconds=40.0, audio=None):
        audio = steady_voice(seconds) if audio is None else audio
        score, body, talking = emphasis.score_moments(audio, words, track, seconds)
        return emphasis.find_moments(score, body, talking, seconds, words)

    def talking_throughout(self, seconds=40.0):
        return [word(t, "and") for t in np.arange(0.0, seconds - 0.5, 0.5)]

    def test_arms_thrown_up_with_the_head_still_is_a_body_moment(self):
        track = calm_track(40)
        track["away"][240:252] = 15.0  # 24.0-25.2 s: the arms go up; the head stays where it was
        found = self.moments(track, self.talking_throughout())
        self.assertTrue(found)
        start, end, _, kind = max(found, key=lambda m: m[2])
        self.assertEqual(kind, "body")
        self.assertLessEqual(abs(start - 24.0), 0.6)
        # held on after the movement, for the pose (hands on the head)
        self.assertGreaterEqual(end - start, emphasis.BODY_SECONDS - 0.01)

    def test_turning_the_chair_is_not_a_reaction(self):
        arms, chair = calm_track(40), calm_track(40)
        arms["away"][240:252] = 15.0
        chair["away"][240:252] = 15.0
        chair["shift"][236:256] = 40.0  # the head moves as much: the whole person turning
        talk = self.talking_throughout()
        s_arms, b_arms, _ = emphasis.score_moments(steady_voice(40), talk, arms, 40)
        s_chair, b_chair, _ = emphasis.score_moments(steady_voice(40), talk, chair, 40)
        self.assertLess(b_chair[246], b_arms[246] / 2)

    def test_a_calm_clip_has_no_big_moments(self):
        self.assertEqual(self.moments(calm_track(40), self.talking_throughout()), [])

    def test_a_blurted_word_counts_but_the_same_word_mid_sentence_does_not(self):
        track = calm_track(20)
        alone = [word(2.0, "Okay"), word(2.4, "then"), word(10.0, "What?!")]
        within = [word(2.0, "Okay"), word(2.4, "then"), word(9.7, "but"), word(10.0, "no"), word(10.3, "I"),
                  word(10.6, "got"), word(10.9, "it")]
        s_alone, _, _ = emphasis.score_moments(steady_voice(20), alone, track, 20)
        s_within, _, _ = emphasis.score_moments(steady_voice(20), within, track, 20)
        self.assertGreater(s_alone[101], s_within[101] + 0.5)

    def test_moments_never_overlap_and_there_are_about_one_per_ten_seconds(self):
        track = calm_track(30)
        for at in (50, 90, 130, 170, 210, 250):
            track["away"][at:at + 8] = 20.0
        found = self.moments(track, self.talking_throughout(30), 30.0)
        self.assertLessEqual(len(found), 3)
        for (a1, b1, _, _), (a2, _, _, _) in zip(found, found[1:]):
            self.assertLessEqual(b1, a2)

    def test_a_movement_steps_land_every_step(self):
        """One measurement in five used to be lost to rounding, which weakened every movement."""
        ks = [min(99, int(round((i / 60) / emphasis.STEP))) for i in range(0, 600, 6)]
        self.assertEqual(ks, list(range(100)))


class CarriedThroughTheEdit(unittest.TestCase):
    def test_a_moment_in_the_hook_shows_there_and_again_later(self):
        pieces = [(24.0, 27.0), (5.0, 40.0)]  # the hook, then the clip from 5 s
        got = shorts.emphasis_through([(24.4, 27.2, 4.0, "body"), (11.4, 14.5, 3.0, "face")], pieces)
        self.assertEqual(got, [(0.4, 3.0, "body"), (9.4, 12.5, "face"), (22.4, 25.2, "body")])

    def test_a_moment_in_a_cut_part_is_gone(self):
        self.assertEqual(shorts.emphasis_through([(2.0, 4.0, 1.0, "face")], [(5.0, 20.0)]), [])

    def test_a_plan_can_name_the_big_moments_or_leave_them_to_the_program(self):
        self.assertIsNone(shorts.plan_emphasis_list({}))
        self.assertEqual(shorts.plan_emphasis_list({"emphasis": False}), [])
        self.assertEqual(shorts.plan_emphasis_list({"emphasis": [{"start": 24.4, "end": 28.4, "kind": "body"},
                                                                 [12, 14, "face"]]}),
                         [(12.0, 14.0, "face"), (24.4, 28.4, "body")])
        for bad in ([{"start": 1, "end": 9, "kind": "body"}], [{"start": 1, "end": 2, "kind": "spin"}], "yes",
                    [{"start": "a", "end": 2}]):
            with self.assertRaises(ValueError):
                shorts.check_plan({"emphasis": bad}, {}, 2, "A")


class OneReaction(unittest.TestCase):
    def test_body_moments_close_together_are_one_so_the_cam_does_not_drop_back(self):
        got = emphasis.join_close([(24.5, 27.3, 4.6, "body"), (29.7, 32.5, 4.9, "body"), (41.8, 46.0, 4.8, "body")])
        self.assertEqual([(a, b) for a, b, _, _ in got], [(24.5, 32.5), (41.8, 46.0)])
        self.assertGreater(got[0][2], 4.9)  # a longer reaction counts for more as the hook
        self.assertEqual(emphasis.pick_hook(got, [], 50.0)[0], 24.1)

    def test_a_face_moment_inside_the_bigger_cam_is_left_out(self):
        got = emphasis.join_close([(10.0, 16.0, "body"), (12.0, 14.0, "face"), (15.0, 18.0, "face")])
        self.assertEqual(got, [(10.0, 16.0, "body"), (16.5, 18.0, "face")])

    def test_named_moments_close_together_are_one_on_the_short_too(self):
        got = shorts.emphasis_through([(24.4, 28.6, "body"), (29.8, 33.0, "body")], [(24.4, 28.4), (0.0, 50.2)])
        self.assertEqual(got, [(0.0, 4.0, "body"), (28.4, 37.0, "body")])


class OnScreen(Stubbed):
    def graph_for(self, stressed, face=(250, 720, 80, 80)):
        ran = []
        self.stub(shorts, probe=lambda p: (1920, 1080, 30.0), run=lambda args, **kw: ran.append(args))
        os.makedirs(shorts.WORK, exist_ok=True)
        out = os.path.join(self.tmp.name, "o.mp4")
        try:
            shorts.render("src.mp4", os.path.join(shorts.WORK, "c.ass"), (18, 686, 518, 290), out,
                          plan={"emphasis": stressed, "face": face})
        except OSError:  # nothing was really made, so the finished file cannot be moved into place
            pass
        return ran[0][ran[0].index("-filter_complex") + 1]

    def test_a_body_moment_shows_the_cam_bigger_over_the_game(self):
        graph = self.graph_for([(3.0, 6.0, "body")])
        self.assertIn(f"scale={shorts.W}:{shorts.BODY_CAM_H}", graph)
        self.assertIn(f"scale={shorts.W}:{shorts.H - shorts.BODY_CAM_H}", graph)
        self.assertIn("overlay=0:0:enable='between(t,3.00,6.00)'", graph)
        crop = re.search(r"\[c1\]crop=(\d+):(\d+):(\d+):(\d+)", graph)
        w, h, x, _ = (int(v) for v in crop.groups())
        self.assertEqual(h, 290)  # the cam's full height: hands on the head stay in
        self.assertTrue(18 <= x and x + w <= 18 + 518)  # inside the cam
        self.assertLessEqual(abs(x + w / 2 - 290), 1)  # centred on the person
        self.assertNotIn("cam0", graph)

    def test_a_face_moment_punches_in_and_the_layout_stays(self):
        graph = self.graph_for([(1.0, 2.5, "face")])
        self.assertIn("[cam0z]overlay=0:0:enable='between(t,1.00,2.50)'", graph)
        self.assertNotIn("bodyview", graph)

    def test_no_moments_no_change(self):
        graph = self.graph_for([])
        self.assertNotIn("enable=", graph)

    def test_without_evening_the_hook_and_the_clip_both_keep_their_sound(self):
        ran = []
        self.stub(shorts, probe=lambda p: (1920, 1080, 30.0), run=lambda args, **kw: ran.append(args),
                  has_sound=lambda p: True)
        os.makedirs(shorts.WORK, exist_ok=True)
        try:
            shorts.render("src.mp4", os.path.join(shorts.WORK, "c.ass"), (18, 686, 518, 290),
                          os.path.join(self.tmp.name, "o.mp4"), plan={"pieces": [(24.0, 27.0), (0.0, 30.0)]})
        except OSError:
            pass
        args = ran[0]
        self.assertIn("[0:a][1:a]concat=n=2:v=0:a=1[aout]", args[args.index("-filter_complex") + 1])
        self.assertEqual(args[args.index("-map", args.index("[v]")) + 1], "[aout]")

    def test_the_tag_moves_down_with_the_join_while_the_cam_is_bigger(self):
        ass = shorts.build_ass([], 20.0, None, [(5.0, 8.0)], [(5.0, 8.0)])
        tags = [l for l in ass.splitlines() if l.startswith("Dialogue: 2,")]
        ys = [(l.split(",")[1], int(re.search(r"\\pos\(\d+,(\d+)\)", l).group(1))) for l in tags]
        self.assertEqual([y for _, y in ys], [shorts.TAG_Y, shorts.BODY_CAM_H, shorts.TAG_Y])
        self.assertEqual(ys[1][0], "0:00:05.00")


class CaptionWords(unittest.TestCase):
    def test_y_all_is_one_word_on_screen(self):
        words = [word(26.0, " Did"), word(26.4, " y"), word(26.8, "'all"), word(27.5, " see"), word(28.0, " that?")]
        shown = [[w["text"] for w in c] for c in shorts.chunk_words(words)]
        self.assertEqual(shown[0][:2], ["DID", "Y'ALL"])
        self.assertNotIn("'ALL", sum(shown, []))

    def test_no_caption_runs_across_the_cut_after_the_hook(self):
        words = [word(26.5, "queuing"), word(0.0, "Okay"), word(0.4, "I")]
        shown = shorts.words_through(words, [(24.1, 27.1), (0.0, 30.0)])
        self.assertEqual([[w["text"] for w in c] for c in shorts.chunk_words(shown)][:2], [["QUEUING"], ["OKAY", "I"]])

    def test_cause_and_em_stay_words_of_their_own(self):
        words = [word(1.0, " go"), word(1.3, " left"), word(1.6, " 'cause"), word(2.0, " get"), word(2.3, " 'em")]
        texts = sum([[w["text"] for w in c] for c in shorts.chunk_words(words)], [])
        self.assertIn("'CAUSE", texts)
        self.assertIn("'EM", texts)

    def test_the_second_listen_only_fills_in_lines_the_first_missed(self):
        """The GTA clip (2026-11-28): the first listen heard only "that" of "Did y'all see that?"."""
        first = [dict(word(1.3, "Put"), p=0.2), dict(word(1.7, "your"), p=0.9), dict(word(1.9, "bag"), p=0.4),
                 dict(word(2.1, "all"), p=0.5), dict(word(2.5, "the"), p=0.9), dict(word(2.6, "way"), p=0.9),
                 dict(word(27.9, "that", 0.4), p=0.9)]
        lines = [[dict(word(1.7, "it,"), p=0.6), dict(word(2.1, "babe."), p=0.8), dict(word(2.3, "All"), p=0.9),
                  dict(word(2.5, "the"), p=0.9), dict(word(2.6, "way."), p=0.9)],
                 [dict(word(26.0, "Did"), p=0.7), dict(word(26.4, "y"), p=0.7), dict(word(26.8, "'all"), p=0.9),
                  dict(word(27.5, "see"), p=0.9), dict(word(28.0, "that?"), p=0.9)]]
        merged, added = shorts.fill_gaps(first, lines)
        self.assertEqual([w["raw"] for w in merged][-5:], ["Did", "y", "'all", "see", "that?"])
        self.assertEqual([w["raw"] for w in merged][:6], ["Put", "your", "bag", "all", "the", "way"])  # first stands
        self.assertEqual(len(added), 5)


if __name__ == "__main__":
    unittest.main()
