"""Synthetic footage and judging only. No model, network, installed app or personal shorts."""

import copy
import json
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app
import compare
import editor
import shorts
from test_features import Stubbed


def word(t, text, p=0.9):
    return {"raw": text, "start": t, "end": t + 0.3, "p": p}


def scene(duration=18):
    words = [word(2, "What?"), word(5, "I"), word(5.4, "can"), word(5.8, "win."), word(8, "Oh!")]
    moments = [
        dict(start=9.0, end=10.3, strength=4, kind="face"),
        dict(start=13.0, end=14.5, strength=6, kind="game", at=[0.7, 0.8]),
    ]
    data = editor.suggestions(words, moments, 1, duration)
    data.update(
        start=1,
        duration=duration,
        rows=editor.caption_review(words, [], [], [], []),
        camera=True,
        moments=moments,
        pauses=[[10.8, 12.4]],
    )
    return data


class Planning(unittest.TestCase):
    def test_flags_disagreement_gap_timing_name_and_nearby_game_speech(self):
        heard = [word(0, "Hello"), word(2, "Skipp", 0.33), word(2.1, "there")]
        rows = editor.caption_review(heard, [word(2, "Skip")], [(0, 2.7)], [word(2.6, "Hi")], ["Skippy"])
        self.assertEqual([w["raw"] for w in rows], ["Hello", "", "Skipp", "there"])
        self.assertIn("Possible missing speech", rows[1]["issues"])
        self.assertEqual(
            rows[2]["issues"][:3], ["Uncertain word", "Other listen heard “Skip”", "Name might be Skippy"]
        )
        self.assertIn("Near game dialogue", rows[-1]["issues"])
        self.assertIn("Check timing", rows[-1]["issues"])
        self.assertEqual(editor.caption_review([], [], [(2.6, 2.9)], [word(2.6, "Hi")], []), [])

    def test_failure_of_a_timing_chunk_stays_visible(self):
        audit = {"warnings": []}

        def fail(part):
            raise IndexError

        shorts.in_chunks(fail, np.ones(16000 * 10), audit=audit)
        self.assertEqual(len(audit["warnings"]), 2)
        self.assertIn("8.0 s", audit["warnings"][1])

    def test_setup_payoff_and_non_spoiler_openings(self):
        data = scene()
        self.assertEqual(data["suggestion"], "Comedy")
        self.assertEqual(
            {h["name"] for h in data["hooks"]}, {"Question", "Stakes", "Cold open", "Reaction", "Surprise"}
        )
        self.assertEqual(sum(b["at"] == 8 for b in data["beats"]), 1)
        for h in data["hooks"]:
            pieces = shorts.plan_pieces(dict(hook=h["range"], keep=[[1, 18]]), 18)
            self.assertEqual(pieces[-1], [1, 18])
        self.assertEqual(len(editor.suggestions([], data["moments"], 0, 180)["hooks"]), 1)

    def test_all_six_profiles_are_renderable_and_leave_original_data_alone(self):
        data = scene()
        initial = copy.deepcopy(data)
        for profile in editor.PROFILES:
            plan = editor.make_plan(data, dict(profile=profile, opening="Cold open", rows=data["rows"]))
            shorts.check_plan(plan, {}, 2, "")
            self.assertEqual(plan["keep"], [[1, 18]])
            self.assertEqual(plan["level_audio"], profile != "Cinematic")
            self.assertEqual(plan["profile"], profile)
        self.assertEqual(data, initial)

    def test_manual_point_wins_and_no_face_means_no_fake_zoom(self):
        data = scene()
        m = editor.selected_moments(data, "Gameplay", [[13.2, 0.23, 0.61]], "Style")
        self.assertEqual(len(m), 1)
        self.assertEqual(m[0]["at"], [0.23, 0.61])
        with self.assertRaises(ValueError):
            editor.selected_moments(data, "Comedy", [[10, 2, 0.5]], "Style")
        data["camera"] = False
        self.assertEqual(editor.selected_moments(data, "Chaos", [], "More"), [])

    def test_focus_follows_local_change_and_ignores_global_flash(self):
        still = np.zeros((150, 120), np.uint8)
        moving = still.copy()
        moving[110:122, 91:105] = 230
        x, y = editor.focus([still, moving])
        self.assertGreater(x, 0.7)
        self.assertGreater(y, 0.7)
        self.assertIsNone(editor.focus([still, still + 220]))
        self.assertIsNone(editor.focus([still, still]))

    def test_pacing_preserves_speech_manual_points_and_ending(self):
        data = scene()
        options = dict(profile="Chaos", opening="Stakes", rows=data["rows"], tighten=True)
        self.assertEqual(editor.make_plan(data, options)["keep"], [[1, 10.8], [12.4, 18]])
        options["manual"] = [[11, 0.2, 0.3]]
        self.assertEqual(editor.make_plan(data, options)["keep"], [[1, 18]])
        options["manual"] = []
        options["rows"].append(word(11, "Wait!"))
        self.assertEqual(editor.make_plan(data, options)["keep"], [[1, 18]])

    def test_corrected_words_and_speaker_colour_survive_hook_and_main(self):
        data = scene()
        rows = copy.deepcopy(data["rows"])
        rows[0].update(raw="Who won?", speaker="Chat", accent=True)
        rows[1]["raw"] = ""
        plan = editor.make_plan(data, dict(profile="Classic", opening="Question", rows=rows))
        shown = shorts.words_through(shorts.plan_words(plan), shorts.plan_pieces(plan, 18))
        self.assertEqual([w["raw"] for w in shown].count("Who"), 2)
        self.assertNotIn("I", [w["raw"] for w in shown])
        ass = shorts.build_ass(shown, 19, "")
        self.assertIn(r"\c&H00FFE579&\fscx128", ass)
        rows[0]["end"] = float("nan")
        with self.assertRaises(ValueError):
            editor.make_plan(data, dict(profile="Comedy", opening="Cold open", rows=rows))

    def test_recommendations_need_evidence_and_count_losses(self):
        votes = {str(i): dict(choices={"Style": "Comedy"}, pick="B") for i in range(2)}
        self.assertFalse(compare.recommendations(votes, {}))
        votes["3"] = dict(choices={"Style": "Comedy"}, pick="A")
        self.assertEqual(compare.recommendations(votes, {})[0]["wins"], 2)
        votes["4"] = votes["3"]
        self.assertFalse(compare.recommendations(votes, {}))


class Experiments(Stubbed):
    def setUp(self):
        super().setUp()
        self.stub(app, TRIAL=True, REEDITS=os.path.join(self.tmp.name, "reedits.json"))
        self.api = app.Api()
        self.file = Path(self.short("First", "https://clips.twitch.tv/Example"))
        self.directory = compare.folder(self.file)
        self.directory.mkdir(parents=True)
        self.api.note("Example", self.file.name, "keep this")
        self.api.score("Example", self.file.name, "Hook", 9)
        self.original = Path(app.SCORES).read_bytes()

    def preview(self):
        path = self.directory / "Trial.mp4"
        path.write_bytes(b"second")
        path.with_suffix(".txt").write_text("Version: 2\nTwitch clip: https://clips.twitch.tv/Example\n")
        result = compare.save_preview(shorts, self.directory, path, dict(profile="Comedy", opening="Cold open"), 8)
        return dict(
            id=self.directory.name,
            preview=result["name"],
            pick="B",
            ratings={s: {k: 8 for k in app.CATEGORIES} for s in ("A", "B")},
        )

    def action(self, cmd, payload):
        return self.api.cut_preview(self.file.name, cmd, payload)

    def test_a_render_and_vote_change_no_original_judging_then_opt_in_adds_v2(self):
        request = self.preview()
        self.assertFalse(self.action("use", request)["ok"])
        self.assertTrue(self.action("vote", request)["ok"])
        self.assertEqual(Path(app.SCORES).read_bytes(), self.original)
        self.assertEqual(list(Path(self.out).glob("*.mp4")), [self.file])
        r = self.action("use", request)
        self.assertTrue(r["ok"], r)
        self.assertEqual((Path(self.out) / r["name"]).read_bytes(), b"second")
        self.assertEqual(self.file.read_bytes(), b"video")
        self.assertEqual(Path(app.SCORES).read_bytes(), self.original)
        self.assertFalse(self.action("use", request)["ok"])
        self.api.score("Example", r["name"], "Hook", 6)
        item = app.load_scores()["Example"]
        self.assertEqual(item["rounds"][0]["note"], "keep this")
        self.assertEqual(item["rounds"][0]["scores"]["Hook"], 9)
        self.assertEqual(item["scores"]["Hook"], 6)

    def test_a_vote_keeps_its_clip_game_and_pace_for_whats_working(self):
        request = self.preview()
        self.assertTrue(self.action("vote", request)["ok"])
        vote = json.loads(Path(app.SCORES).with_name("cut-choices.json").read_text(encoding="utf-8"))[self.directory.name]
        self.assertEqual((vote["key"], vote["game"]), ("Example", "GTA VI"))
        self.assertNotIn("pace", vote)  # this preview's options never said
        preview = json.loads((self.directory / "preview.json").read_text(encoding="utf-8"))
        preview["options"]["tighten"] = True
        (self.directory / "preview.json").write_text(json.dumps(preview), encoding="utf-8")
        votes = Path(app.SCORES).with_name("cut-choices.json")
        # Chaos ticks the box by itself; with no still stretches in the clip, nothing was shortened.
        (self.directory / "analysis.json").write_text(json.dumps({"pauses": []}), encoding="utf-8")
        self.assertTrue(self.action("vote", request)["ok"])
        self.assertEqual(json.loads(votes.read_text(encoding="utf-8"))[self.directory.name]["pace"], "Normal pace")
        (self.directory / "analysis.json").write_text(json.dumps({"pauses": [[2.0, 4.0]]}), encoding="utf-8")
        self.assertTrue(self.action("vote", request)["ok"])
        self.assertEqual(json.loads(votes.read_text(encoding="utf-8"))[self.directory.name]["pace"], "Shorten still stretches")

    def test_preferring_original_never_opens_version_two(self):
        request = self.preview()
        request["pick"] = "A"
        self.assertTrue(self.action("vote", request)["ok"])
        self.assertFalse(self.action("use", request)["ok"])
        self.assertEqual(Path(app.SCORES).read_bytes(), self.original)

    def test_incomplete_votes_and_stale_previews_are_rejected(self):
        request = self.preview()
        invalid = copy.deepcopy(request)
        del invalid["ratings"]["B"]["Hook"]
        self.assertFalse(self.action("vote", invalid)["ok"])
        self.assertTrue(self.action("vote", request)["ok"])
        newer = self.preview()
        self.assertFalse(self.action("use", request)["ok"])
        self.assertFalse(self.action("use", newer)["ok"])
        self.file.write_bytes(b"remade")
        self.assertFalse(self.action("vote", newer)["ok"])

    def test_failed_render_keeps_previous_preview(self):
        request = self.preview()
        data = scene()
        compare.write(self.directory / "analysis.json", data)
        with patch.object(shorts, "make_version", side_effect=RuntimeError("encoder failed")):
            with self.assertRaises(RuntimeError):
                compare.render(
                    shorts,
                    "src",
                    self.file.name,
                    {},
                    self.directory,
                    dict(profile="Chaos", rows=data["rows"], opening="Cold open"),
                )
        self.assertEqual(self.action("open", {})["preview"]["name"], request["preview"])

    def test_failed_publication_rolls_back_sidecar_and_keeps_footage(self):
        request = self.preview()
        self.action("vote", request)
        with patch.object(os, "link", side_effect=OSError("busy")):
            self.assertFalse(self.action("use", request)["ok"])
        self.assertEqual(list(Path(self.out).glob("*.txt")), [self.file.with_suffix(".txt")])
        self.assertEqual(self.file.read_bytes(), b"video")

    def test_no_edit_while_sent_posted_or_with_t3(self):
        for field in ["sent", "posted", "changes"]:
            app.save_scores({"Example": {field: True}})
            self.assertFalse(self.action("open", {})["ok"])
        app.save_scores({})
        app.save_reedits([dict(key="Example", status="working")])
        self.assertFalse(self.action("open", {})["ok"])

    def test_names_are_local_explicit_and_deduplicated(self):
        for word in ("Kiwi", "kiwi"):
            self.assertTrue(self.action("remember", dict(id=self.directory.name, word=word))["ok"])
        self.assertEqual(shorts.caption_names(Path(app.SCORES).with_name("caption names.txt")), "Kiwi")
        self.assertFalse(self.action("remember", dict(id=self.directory.name, word="two\nlines"))["ok"])

    def test_comparison_checks_offline_before_fetching_source(self):
        for status in ("live", "unknown"):
            with (
                patch.object(shorts, "match_priority_to_stream", return_value=status),
                patch.object(shorts, "source_of") as source,
            ):
                with self.assertRaises(ValueError):
                    compare.run(shorts, self.file, self.directory.name)
                source.assert_not_called()

    def test_performance_modes_are_opt_in(self):
        self.assertFalse(compare.light(shorts.STATE, "live"))
        self.api.stream_editing("Balanced")
        with patch.object(compare, "headroom", return_value=True):
            self.assertFalse(compare.light(shorts.STATE, "live"))
            self.assertTrue(compare.light(shorts.STATE, "unknown"))
        with patch.object(compare, "headroom", return_value=False):
            self.assertTrue(compare.light(shorts.STATE, "live"))
        self.api.stream_editing("Performance")
        self.assertTrue(compare.light(shorts.STATE, "live"))
        self.assertFalse(compare.light(shorts.STATE, "offline"))
        self.assertFalse(self.api.stream_editing("bad")["ok"])

    def test_offline_retry_after_restart_runs_once_and_never_replaces(self):
        with self.file.with_suffix(".txt").open("a") as f:
            f.write("Preview: waiting\n")
        compare.enqueue(self.file)

        def source(info):
            dest = Path(self.tmp.name) / "src.mp4"
            dest.write_bytes(b"source")
            return str(dest)

        def render(src, title, info, directory, **kw):
            dest = Path(directory) / "full.mp4"
            dest.write_bytes(b"second")
            dest.with_suffix(".txt").write_text("Twitch clip: https://clips.twitch.tv/Example\n")
            return str(dest)

        with (
            patch.object(
                shorts,
                "match_priority_to_stream",
                side_effect=["unknown", "offline", "live", "offline", "offline"],
            ),
            patch.object(shorts, "source_of", source),
            patch.object(shorts, "make_short", side_effect=render) as make,
        ):
            compare.recover(shorts)
            compare.recover(shorts)
            make.assert_not_called()
            compare.recover(shorts)
            compare.recover(shorts)
            make.assert_called_once()
        self.assertEqual(self.file.read_bytes(), b"video")
        self.assertEqual(self.action("open", {})["preview"]["options"]["profile"], "Classic")
        self.assertEqual(Path(app.SCORES).read_bytes(), self.original)

    def test_checked_source_must_still_be_the_same_at_render(self):
        data = scene()
        data["fingerprint"] = compare.fingerprint(self.file)
        compare.write(self.directory / "analysis.json", data)
        self.file.write_bytes(b"different source")
        with self.assertRaisesRegex(ValueError, "source changed"):
            compare.render(shorts, self.file, self.file.name, {}, self.directory, {})

    def test_a_light_edit_marker_alone_does_not_queue_any_work(self):
        with self.file.with_suffix(".txt").open("a") as f:
            f.write("Preview: waiting\n")
        with patch.object(shorts, "source_of") as source:
            compare.recover(shorts)
            source.assert_not_called()

    def test_results_count_one_vote_per_original(self):
        vote = self.preview()
        self.assertTrue(self.action("vote", vote)["ok"])
        vote.update(pick="A")
        vote["ratings"]["B"]["Overall"] = 5
        self.assertTrue(self.action("vote", vote)["ok"])
        self.assertEqual(self.action("open", {})["record"], dict(total=1, wins=0, A=8, B=5))

    def test_a_manual_preview_requires_a_matching_first_cut(self):
        wrong = self.preview()
        wrong["id"] = "other"
        with patch.object(app.Api, "_job") as job:
            self.assertFalse(self.action("prepare", wrong)["ok"])
            job.assert_not_called()
            self.assertTrue(self.action("prepare", self.preview())["ok"])
            self.assertTrue(job.call_args.kwargs["compare"])  # the window never calls it a remake

    def test_light_render_is_marked_and_queued_only_after_it_succeeds(self):
        def render(src, ass, cam, out, *args, **kwargs):
            self.assertFalse(list((Path(self.out) / "cut previews").glob("*/queued.json")))
            Path(out).write_bytes(b"quick")

        self.stub(shorts.camfind, has_live_captions=lambda p: False, find_cam=lambda p: dict(crop=None, face=None))
        self.stub(shorts, probe=lambda s: (1920, 1080, 12), decode_audio=lambda s: np.zeros(16000), render=render)
        with (
            patch.object(shorts, "transcribe", return_value=[]) as speech,
            patch.object(shorts, "plan_emphasis", wraps=shorts.plan_emphasis) as effect,
        ):
            path = shorts.make_short("src.mp4", "Quick", info={"source": "src.mp4"}, trim=False, quick=True)
            self.assertTrue(speech.call_args.kwargs["quick"])
            self.assertEqual(speech.call_args.kwargs["model_name"], shorts.WHISPER_MODEL)
            self.assertEqual(effect.call_args.args[6:9], (False, False, False))
        self.assertTrue((compare.folder(path) / "queued.json").exists())
        info = app.read_txt(str(Path(path).with_suffix(".txt")))
        self.assertIn("preview", info)
        # A light pass skips the teaser only for now: a later remake must not read that as "no opening".
        self.assertNotIn("--no-hook", app.edit_args(info))
        # The creator's own "no opening" is still kept for remakes.
        self.stub(shorts, render=lambda src, ass, cam, out, *a, **k: Path(out).write_bytes(b"plain"))
        with patch.object(shorts, "transcribe", return_value=[]):
            path = shorts.make_short("src.mp4", "Plain", info={"source": "src.mp4"}, trim=False, hook=False)
        self.assertIn("--no-hook", app.edit_args(app.read_txt(str(Path(path).with_suffix(".txt")))))

    def test_full_analysis_uses_both_listens_and_preserves_failed_checks(self):
        from types import SimpleNamespace

        self.stub(shorts.camfind, has_live_captions=lambda p: False, find_cam=lambda p, window=None: dict(crop=None, face=None))
        self.stub(shorts, probe=lambda s: (1920, 1080, 12), decode_audio=lambda s: np.ones(16000))

        def listen(*args, audit, **kw):
            audit["other"] = [word(0, "Two")]
            return [word(0, "One")]

        vad = SimpleNamespace(get_speech_timestamps=lambda a: [{"start": 0, "end": 48000}])
        with (
            patch.dict(sys.modules, {"faster_whisper.vad": vad}),
            patch.object(shorts, "transcribe", listen),
            patch.object(shorts.gametext, "read_screen_text", side_effect=OSError),
            patch.object(compare, "proxy"),
            patch.object(editor, "inspect_picture", return_value=[]),
        ):
            data = compare.analyze(shorts, "source", {}, self.directory, str(self.directory / "names.txt"))
            # Of a stream that is gone only the clip is looked at, and its footage is not asked for Twitch's subtitles.
            self.stub(shorts.camfind, has_live_captions=lambda p: True)
            line = ("Twitch broadcast 7 from 100.000 to 112.000 s; the clip is 3.000-10.000 s of it, "
                    "this short keeps 1.000-11.000 s. This copy: " + shorts.FOOTAGE_GONE)
            gone = compare.analyze(shorts, "source", {"footage": line}, self.directory, str(self.directory / "names.txt"))
        self.assertEqual((gone["start"], gone["duration"]), (3.0, 10.0))
        self.assertIn("Game subtitles could not be checked.", data["warnings"])
        self.assertIn("Other listen", data["rows"][0]["issues"][0])
        self.assertIn("Possible missing speech", data["rows"][1]["issues"])

    def test_only_what_the_cut_can_show_is_listened_to_and_twitch_is_asked_as_it_goes(self):
        # A stream around a clip is 2.5 minutes: all of it was listened to, into a stream that had started since.
        from types import SimpleNamespace

        order = []
        self.stub(shorts.camfind, has_live_captions=lambda p: False, find_cam=lambda p, window=None: dict(crop=None, face=None))
        self.stub(shorts, probe=lambda s: (1920, 1080, 136), decode_audio=lambda s: np.ones(136 * 16000))
        line = ("Twitch broadcast 7 from 100.000 to 236.000 s; the clip is 68.000-98.000 s of it, "
                "this short keeps 60.000-101.500 s.")

        def listen(src, audio, **kw):
            order.append(("speech", len(audio) / 16000))
            return [word(70, "One")]

        def screen(src, require_engine=False, window=None):
            order.append(("screen", window))
            return []
        with (
            patch.dict(sys.modules, {"faster_whisper.vad": SimpleNamespace(get_speech_timestamps=lambda a: [])}),
            patch.object(shorts, "transcribe", listen),
            patch.object(shorts.gametext, "read_screen_text", screen),
            patch.object(compare, "proxy", lambda *a: order.append(("video", None))),
            patch.object(editor, "inspect_picture", return_value=[]),
        ):
            compare.analyze(shorts, "source", {"footage": line}, self.directory, str(self.directory / "names.txt"),
                            live=lambda: order.append(("live?", None)))
        self.assertEqual(order[0], ("speech", 101.5))
        self.assertIn(("screen", (0, 101.5)), order)
        for step in ("screen", "video"):
            at = next(i for i, (what, _) in enumerate(order) if what == step)
            self.assertEqual(order[at - 1][0], "live?")

    def test_a_look_that_began_offline_stops_when_the_stream_starts(self):
        # It asked Twitch and went on whatever the answer: reading the screen, the zooms and a video, into the stream.
        from types import SimpleNamespace

        said, went_on = ["offline", "offline", "live"], []
        src = str(self.directory / "source.mp4")
        path = self.directory / "x.mp4"
        path.write_bytes(b"video")
        path.with_suffix(".txt").write_text("Title: x\n", encoding="utf-8")
        open(src, "wb").close()
        self.stub(shorts, match_priority_to_stream=lambda: said.pop(0), source_of=lambda info: src,
                  probe=lambda s: (1920, 1080, 30), decode_audio=lambda s: np.ones(16000),
                  transcribe=lambda *a, **kw: [word(2, "One")])
        self.stub(shorts.camfind, has_live_captions=lambda p: False)
        self.stub(shorts.gametext, read_screen_text=lambda *a, **kw: went_on.append("screen") or [])
        vad = {"faster_whisper": SimpleNamespace(), "faster_whisper.vad": SimpleNamespace(get_speech_timestamps=lambda a: [])}
        with patch.dict(sys.modules, vad), patch.object(compare, "proxy", lambda *a: went_on.append("video")):
            with self.assertRaisesRegex(ValueError, "Try again when Twitch"):
                compare.run(shorts, path, compare.folder(path).name)
        self.assertEqual((went_on, said, os.path.exists(src)), ([], [], False))
        self.stub(shorts, match_priority_to_stream=lambda: "unknown")
        compare.stop_if_live(shorts)  # no answer is not a stream

    def test_different_profiles_leave_zoom_and_pacing_opt_in(self):
        self.assertIn("zoompan", shorts.gradual_zoom(1080, 608, (512, 275), [(2, 3)]))
        self.assertNotIn("zoompan", shorts.zoom_graph("a", "b", 1080, 608, (512, 275), [(2, 3)]))
        data = scene()
        options = dict(profile="Classic", opening="Cold open", rows=data["rows"])
        data["moments"] = [dict(kind="game", start=3, end=5, strength=3, visual=True)]
        self.assertEqual(editor.make_plan(data, options)["emphasis"], [])
