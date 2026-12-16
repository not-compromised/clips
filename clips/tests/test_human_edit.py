"""Tests for the person's notes of 2026-12-15: captions that start where the talking starts and get names
right, titles and the name that look made by a person (a few picked looks, varied per clip), and more
zooms and quick cuts, on the face and on the game. Same rules as test_clips.py: no internet, no FFmpeg,
no speech model."""
import os
import re
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import app  # noqa: E402
import emphasis  # noqa: E402
import shorts  # noqa: E402
from test_features import Stubbed  # noqa: E402


def said(start, text, p=0.9):
    return SimpleNamespace(start=start, end=start + 0.3, word=" " + text, probability=p)


def segment(words, text=None, logprob=-0.2, no_speech=0.01, ratio=1.3):
    return SimpleNamespace(text=text or " ".join(w.word for w in words), words=words, avg_logprob=logprob,
                           no_speech_prob=no_speech, compression_ratio=ratio)


class Listening(Stubbed):
    """Speech-to-text with a stand-in model: what it was asked, and what it answers."""

    def listen(self, answer, seconds=20, fail_whole=False, load_fails=()):
        asked = []

        class Model:
            def __init__(self, name, **kw):
                if name in load_fails:
                    raise RuntimeError("no internet")
                self.name = name

            def transcribe(model, audio, vad_filter=True, **kw):
                asked.append(dict(kw, vad=vad_filter, seconds=len(audio) / 16000, model=model.name))
                if fail_whole and len(audio) > 16000 * shorts.CHUNK + 1:
                    raise IndexError("find_alignment")
                return answer(audio, vad_filter), None

        self.stub(shorts, is_live=lambda: False, set_priority=lambda level: None)
        with patch.dict(sys.modules, faster_whisper=SimpleNamespace(WhisperModel=Model)):
            return shorts.transcribe("v", np.ones(16000 * seconds, np.float32)), asked

    def test_a_failed_word_timing_costs_only_its_own_seconds(self):
        # 2026-12-15: three clips of eight lost their whole second listen to one IndexError, and their
        # captions only began halfway through.
        def answer(audio, vad):
            return [segment([said(1.0, "hey")])] if vad else [segment([said(1.0, "hey"), said(2.0, "there")])]
        got, asked = self.listen(answer, seconds=20, fail_whole=True)
        times = sorted(round(w["start"]) for w in got)
        self.assertIn(1, times)
        self.assertIn(9, times)   # the second piece's words, moved back into place
        self.assertIn(17, times)
        pieces = [a for a in asked if a["seconds"] <= shorts.CHUNK]
        self.assertEqual(len(pieces), 6)  # 20 s in 8 s pieces, for each listen

    def test_real_dialogue_with_two_hint_names_survives_both_listens(self):
        self.stub(shorts, caption_names=lambda: "Skippy, Cal, Migneato")
        first = segment([said(0, "Skippy"), said(.4, "and"), said(.8, "Cal")])
        missed = segment([said(2, "Cal"), said(2.4, "help"), said(2.8, "Skippy")])
        got, _ = self.listen(lambda audio, vad: [first] if vad else [first, missed])
        self.assertEqual([w["raw"] for w in got], "Skippy and Cal Cal help Skippy".split())

    def test_segment_times_rescue_only_the_pieces_that_cannot_align(self):
        def transcribe(audio, word_timestamps=False, **kw):
            if word_timestamps:
                if len(audio) == 8 * 16000:
                    return [segment([said(1, "before")])], None
                raise IndexError("find_alignment")
            line = segment([], "hello there")
            line.start, line.end = 1, 3
            return [line, segment([], "Thanks for watching!")], None

        model = SimpleNamespace(transcribe=transcribe)
        with patch.dict(sys.modules, faster_whisper=SimpleNamespace(WhisperModel=lambda *a, **kw: model)):
            for seconds, expected in [(6, [("hello", 1), ("there", 2)]),
                                      (14, [("before", 1), ("hello", 9), ("there", 10)])]:
                with self.subTest(seconds=seconds):
                    got = shorts.transcribe("v", np.ones(16000 * seconds, np.float32))
                    self.assertEqual([(w["raw"], w["start"]) for w in got], expected)

    def test_clips_use_the_careful_model_with_the_persons_names(self):
        names = os.path.join(self.tmp.name, "names.txt")
        with open(names, "w", encoding="utf-8") as f:
            f.write("# friends\nSkippy\nCal\n\nSkippy\n")
        self.stub(shorts, CAPTION_NAMES=names)
        _, asked = self.listen(lambda audio, vad: [])
        self.assertEqual({a["model"] for a in asked}, {shorts.CAPTION_MODEL})
        self.assertTrue(all(a["hotwords"] == "Skippy, Cal" and a["beam_size"] == 5 for a in asked))

    def test_no_names_file_means_no_hints(self):
        self.stub(shorts, CAPTION_NAMES=os.path.join(self.tmp.name, "none.txt"))
        _, asked = self.listen(lambda audio, vad: [])
        self.assertTrue(all("hotwords" not in a for a in asked))

    def test_long_recordings_are_scanned_with_the_fast_model(self):
        _, asked = self.listen(lambda audio, vad: [], seconds=shorts.MAX_CLIP_SECONDS + 5)
        self.assertEqual([a["model"] for a in asked], [shorts.WHISPER_MODEL])

    def test_without_the_careful_model_the_fast_one_still_captions(self):
        got, asked = self.listen(lambda audio, vad: [segment([said(1.0, "yo")])], load_fails=(shorts.CAPTION_MODEL,))
        self.assertEqual({a["model"] for a in asked}, {shorts.WHISPER_MODEL})
        self.assertEqual([w["raw"] for w in got], ["yo"])

    def test_made_up_lines_are_left_out(self):
        lyrics = segment([said(3.0, "road"), said(3.4, "horizon")], "On the road to my horizon", logprob=-1.3)
        loop = segment([said(6.0, "go"), said(6.4, "go")], "go go go go go go go go go go go", ratio=3.1)
        signoff = segment([said(9.0, "thanks"), said(9.4, "watching")], "Thanks for watching!")
        real = segment([said(12.0, "we"), said(12.4, "won")])
        got, _ = self.listen(lambda audio, vad: [lyrics, loop, signoff, real])
        self.assertEqual([w["raw"] for w in got], ["we", "won"])


    def test_the_hint_names_read_back_over_quiet_are_left_out(self):
        names = os.path.join(self.tmp.name, "names.txt")
        with open(names, "w", encoding="utf-8") as f:
            f.write("Skippy\nCal\nMigneato\n")
        self.stub(shorts, CAPTION_NAMES=names)
        read_back = segment([said(1.0, "Skippy,"), said(1.4, "Migneato,"), said(1.8, "Skippy,"), said(2.2, "Cal")])
        real = segment([said(5.0, "Skippy,"), said(5.4, "get"), said(5.8, "in"), said(6.2, "the"), said(6.6, "car")])
        got, _ = self.listen(lambda audio, vad: [read_back, real])
        self.assertEqual([w["raw"] for w in got], ["Skippy,", "get", "in", "the", "car"])

    def test_a_multiword_hint_is_one_name_when_checking_for_read_back(self):
        self.stub(shorts, caption_names=lambda: "Big Cal, Sam")
        echo = segment([said(i * .4, w) for i, w in enumerate("Big Cal Sam Big Cal".split())])
        real = segment([said(3, "Big"), said(3.4, "Cal"), said(3.8, "Sam")])
        got, _ = self.listen(lambda audio, vad: [echo, real])
        self.assertEqual([(w["raw"], w["start"]) for w in got], [("Big", 3), ("Cal", 3.4), ("Sam", 3.8)])


class Looks(unittest.TestCase):
    def test_old_recording_picks_the_same_look_as_a_fresh_cut_of_that_moment(self):
        for start in ("5.0", "12.3", "24.5"):
            info = {"source": "recording.mp4", "moment": f"{start} s to 35.0 s"}
            self.assertEqual(shorts.plan_look({}, info), shorts.pick_look(f"recording.mp4@{start}"))

    def test_a_long_replacement_title_keeps_the_colours_but_drops_inherited_hollow_letters(self):
        info = {"look": "Outline, pink-cyan", "title": "Wait"}
        plan = {"title": "Nobody expected that ending"}
        style, colours = shorts.plan_look(plan, info)
        self.assertNotIn(style, ("Neon", "Outline"))
        self.assertEqual(colours, "pink-cyan")
        self.assertEqual(shorts.plan_look(dict(plan, look="Neon"), info), ("Neon", "pink-cyan"))

    def test_each_clip_keeps_its_look_and_clips_differ(self):
        picks = {shorts.pick_look(f"https://clips.twitch.tv/Clip{i}") for i in range(40)}
        self.assertEqual(shorts.pick_look("x"), shorts.pick_look("x"))
        self.assertEqual({p[0] for p in picks}, set(shorts.TITLE_LOOKS))
        self.assertEqual({p[1] for p in picks}, set(shorts.COLOURWAYS))

    def test_long_titles_are_never_hollow(self):
        title = "He really thought he could outrun all of us"
        for i in range(30):
            self.assertNotIn(shorts.pick_look(f"k{i}", title)[0], ("Outline", "Neon"))

    def test_every_look_draws_the_title_and_the_name(self):
        for style in shorts.TITLE_LOOKS:
            for colours, (pop, accent) in shorts.COLOURWAYS.items():
                ass = shorts.build_ass([{"start": 3.5, "end": 3.9, "raw": "yo"}], 8, "Santa's had enough",
                                       look=(style, colours))
                self.assertIn("ENOUGH", ass, style)
                self.assertIn(accent, ass, (style, colours))     # the key word and the lit caption word
                self.assertIn(pop, ass, (style, colours))
                self.assertIn(shorts.TAG_TEXT, ass)
                self.assertNotIn("Bangers", ass)

    def test_the_name_slides_in_once(self):
        ass = shorts.build_ass([], 20.0, "Big jump", bodies=[(8.0, 11.0)], look=("Stack", "pink-cyan"))
        self.assertEqual(ass.count("\\move("), 2)  # the tab and its coloured edge, only the first time
        self.assertIn(f"\\move(-560,{shorts.TAG_Y - shorts.TAG_H // 2},270,", ass)

    def test_titles_fit_the_width_and_short_ones_stay_on_one_big_line(self):
        for title in ["Wait for it", "He did NOT just do that to me", "W" * 30,
                      "I cannot believe what just happened in this lobby"]:
            lines, size = shorts.title_lines(title)
            self.assertLessEqual(len(lines), 3)
            self.assertEqual(" ".join(lines), title.upper())
            for line in lines:
                self.assertLessEqual(shorts.text_width(line, size), shorts.TITLE_ROOM + 1)
        self.assertEqual(shorts.title_lines("Wait for it"), (["WAIT FOR IT"], 180))

    def test_a_plan_can_change_the_look_and_a_wrong_one_is_refused(self):
        info = {"look": "Slam, red-yellow"}
        self.assertEqual(shorts.plan_look({}, info), ("Slam", "red-yellow"))
        self.assertEqual(shorts.plan_look({"colours": "pink-cyan"}, info), ("Slam", "pink-cyan"))
        self.assertEqual(shorts.plan_look({"look": "neon"}, info), ("Neon", "red-yellow"))
        with self.assertRaises(ValueError):
            shorts.plan_look({"look": "Sparkle"}, info)
        with self.assertRaises(ValueError):
            shorts.check_plan({"colours": "green"}, info, 2, "")

    def test_the_look_is_read_back_from_the_txt_and_kept_on_a_remake(self):
        info = {"look": "Fill, purple-gold", "caption_font": "Classic"}
        self.assertEqual(shorts.parse_look(info["look"]), ("Fill", "purple-gold"))
        self.assertEqual(shorts.parse_look("Fill"), None)
        self.assertIn("Fill, purple-gold", app.edit_args(info))


class CaptionSize(unittest.TestCase):
    def test_dialogue_dashes_do_not_join_sentences_or_bridge_pauses(self):
        for first, start in [("you?", 0.3), ("you", 1.5)]:
            words = [{"start": 0, "end": 0.3, "raw": first}, {"start": start, "end": start + .3, "raw": "-Yeah"}]
            self.assertEqual([[w["text"] for w in c] for c in shorts.chunk_words(words)], [["YOU"], ["YEAH"]])

    def test_the_whole_hyphenated_word_moves_to_the_next_caption_when_it_wont_fit(self):
        words = [{"start": i * .3, "end": i * .3 + .3, "raw": word}
                 for i, word in enumerate(["It's", "non", "-existent"])]
        self.assertEqual([[w["text"] for w in c] for c in shorts.chunk_words(words)], [["IT'S"], ["NON-EXISTENT"]])

    def test_three_long_words_are_split_so_the_caption_stays_big(self):
        # 2026-12-15: "BIG SANTA'S BEEN" was drawn at 85 px, two thirds of the usual size
        words = [{"start": t, "end": t + 0.25, "raw": w} for t, w in ((0, "big"), (0.3, "Santa's"), (0.6, "been"))]
        chunks = [[w["text"] for w in c] for c in shorts.chunk_words(words)]
        self.assertEqual(chunks, [["BIG", "SANTA'S"], ["BEEN"]])
        self.assertTrue(all(len(" ".join(c)) <= 13 for c in chunks))

    def test_a_hyphen_inside_a_word_stays(self):
        # 2026-12-15: "Uh-oh" was drawn UHOH and "Woo-hoo!" WOOHOO
        self.assertEqual(shorts.clean_word("Uh-oh,"), "UH-OH")
        self.assertEqual(shorts.clean_word("Woo-hoo!"), "WOO-HOO")
        self.assertEqual(shorts.clean_word("-"), "")
        self.assertEqual(shorts.clean_word("-oh,"), "OH")

    def test_a_split_hyphenated_word_is_one_word_on_screen(self):
        words = [{"start": 0, "end": 0.3, "raw": " non"}, {"start": 0.3, "end": 0.8, "raw": "-existent."}]
        chunks = [[w["text"] for w in c] for c in shorts.chunk_words(words)]
        self.assertEqual(chunks, [["NON-EXISTENT"]])


class GameMoments(unittest.TestCase):
    def test_a_nearby_game_zoom_cannot_erase_the_reaction_before_hook_selection(self):
        with patch.object(shorts.cv2.FaceDetectorYN, "create"), patch.object(emphasis, "cam_track"), \
                patch.object(shorts, "decode_audio", return_value=self.bang(9.6)), \
                patch.object(emphasis, "score_moments", return_value=(np.zeros(300), [], [])), \
                patch.object(emphasis, "find_moments", return_value=[(9, 10.5, 4.8, "face")]):
            plan, _, _ = shorts.plan_emphasis("v", 0, 30, [], True, True, level=False)
        self.assertEqual(plan["teaser"], (8.6, 11.6))

    def test_game_sounds_can_zoom_but_only_a_reaction_opens_the_short(self):
        game = self.bang(20)
        moments = emphasis.game_moments(game, [], 30)
        with patch.object(shorts, "find_emphasis", return_value=moments):
            def plan(**options):
                return shorts.plan_emphasis("v", 0, 30, [], True, True, level=False, **options)[0]

            self.assertIsNone(plan()["teaser"])
            self.assertEqual(plan(hook_at=20)["teaser"], (20, 23))
            moments.insert(0, (9, 10.5, 4.8, "face"))
            self.assertEqual(plan(zoom=False)["teaser"], (8.6, 11.6))
            self.assertIn("game", [kind for _, kind in plan()["moments"]])

    def bang(self, at, seconds=30.0):
        audio = np.full(int(seconds * 16000), 0.01, np.float32)
        audio[int(at * 16000):int((at + 0.4) * 16000)] = 0.6
        return audio

    def test_a_sudden_blast_while_no_one_talks_is_a_game_punch_in(self):
        found = emphasis.game_moments(self.bang(14.0), [], 30.0)
        self.assertEqual(len(found), 1)
        a, b, _, kind = found[0]
        self.assertEqual(kind, "game")
        self.assertLessEqual(abs(a - 14.0), 0.3)
        self.assertAlmostEqual(b - a, emphasis.GAME_SECONDS, places=1)

    def test_shouting_is_the_persons_not_the_games(self):
        words = [{"start": 14.0, "end": 14.4, "raw": "WHAT"}]
        self.assertEqual(emphasis.game_moments(self.bang(14.0), words, 30.0), [])
        quiet = np.ones(300, bool)
        quiet[138:146] = False  # the cam shows a reaction there: an uncaptioned laugh
        self.assertEqual(emphasis.game_moments(self.bang(14.0), [], 30.0, quiet_face=quiet), [])

    def test_more_punch_ins_than_before(self):
        self.assertGreaterEqual(emphasis.MAX_ZOOMS, 8)
        self.assertLess(emphasis.KEEP, 3.0)


class GameZoomRender(Stubbed):
    def test_a_game_moment_punches_in_on_the_game_toward_its_point(self):
        ran = []
        self.stub(shorts, tool=lambda name: name, probe=lambda p: (1920, 1080, 30.0),
                  run=lambda args, **kw: ran.append(args))
        os.makedirs(shorts.WORK, exist_ok=True)
        stressed = [(1.0, 2.5, "face"), (4.0, 5.5, "game"), (7.0, 8.5, "game@0.25,0.70")]
        try:
            shorts.render("src.mp4", os.path.join(shorts.WORK, "c.ass"), (18, 686, 518, 290),
                          os.path.join(self.tmp.name, "o.mp4"), plan={"emphasis": stressed, "face": (250, 720, 80, 80)})
        except OSError:
            pass
        graph = ran[0][ran[0].index("-filter_complex") + 1]
        self.assertIn("[cam0z]overlay=0:0:enable='between(t,1.00,2.50)'", graph)
        self.assertIn("enable='between(t,4.00,5.50)'", graph)
        self.assertIn("enable='between(t,7.00,8.50)'", graph)
        self.assertEqual(len(re.findall(r"\[game\d\]split", graph)), 2)
        self.assertIn("[cam][game]vstack", graph)

    def test_a_plan_can_aim_a_game_punch_in(self):
        got = shorts.plan_emphasis_list({"emphasis": [{"start": 2, "end": 3.5, "kind": "game", "at": [0.3, 0.6]}]})
        self.assertEqual(got, [(2.0, 3.5, "game@0.30,0.60")])
        with self.assertRaises(ValueError):
            shorts.plan_emphasis_list({"emphasis": [{"start": 2, "end": 3.5, "kind": "game", "at": [3, 0.6]}]})
        with self.assertRaises(ValueError):
            shorts.plan_emphasis_list({"emphasis": [{"start": 2, "end": 3.5, "kind": "gamer"}]})


if __name__ == "__main__":
    unittest.main()
