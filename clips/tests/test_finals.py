"""Tests for checking every minute while live, and for judging rounds: re-edited A/B versions, Finished.
Same rules as test_clips.py: no internet, no FFmpeg, no speech model, no window."""
import datetime as dt
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import app  # noqa: E402
import shorts  # noqa: E402
from test_features import Stubbed  # noqa: E402
from test_window import LINK, Window  # noqa: E402

SIX = {"Moment": 8, "Hook": 2, "Framing": 9, "Captions": 3, "Title": 6, "Overall": 4}


class EveryMinuteWhileLive(Stubbed):
    """The person asked: every 15 minutes, and once live, check for clips every minute."""

    def run_watch(self, live_answers):
        checks, sleeps = [], []
        answers = iter(live_answers)

        def live():
            a = next(answers)
            if isinstance(a, Exception):
                raise a
            return a
        self.stub(shorts, watch_once=lambda days=7, quiet=False: checks.append(quiet), is_live=live,
                  switched_off=lambda: False)
        ok = shorts.watch(sleep=sleeps.append)
        return checks, sleeps, ok

    def test_offline_it_checks_once_and_ends(self):
        checks, sleeps, ok = self.run_watch([False])
        self.assertEqual(checks, [False])
        self.assertEqual(sleeps, [])
        self.assertTrue(ok)

    def test_live_it_checks_every_minute_until_the_stream_ends(self):
        checks, sleeps, _ = self.run_watch([True, True, True, False])
        self.assertEqual(len(checks), 4)
        self.assertEqual(sleeps, [60, 60, 60])
        self.assertEqual(checks, [False, True, True, True])  # only the first one writes "nothing new"

    def test_twitch_not_answering_ends_the_run_until_the_next_start(self):
        checks, sleeps, _ = self.run_watch([True, OSError("no internet")])
        self.assertEqual(len(checks), 2)

    def test_a_failed_check_while_live_does_not_stop_the_minute_checks(self):
        calls = []

        def flaky(days=7, quiet=False):
            calls.append(quiet)
            if len(calls) == 2:
                raise RuntimeError("Twitch list failed")
        answers = iter([True, True, False])
        self.stub(shorts, watch_once=flaky, is_live=lambda: next(answers), switched_off=lambda: False)
        self.assertTrue(shorts.watch(sleep=lambda s: None))
        self.assertEqual(len(calls), 3)

    def test_switching_the_watcher_off_stops_the_minute_checks(self):
        """Review finding: the switch said "Nothing checks Twitch" while a run kept going all stream."""
        checks = []
        self.stub(shorts, watch_once=lambda days=7, quiet=False: checks.append(quiet), is_live=lambda: True,
                  switched_off=lambda: True)
        shorts.watch(sleep=lambda s: self.fail("it waited for another check"))
        self.assertEqual(len(checks), 1)

    def test_a_failed_clip_waits_ten_minutes_before_its_next_try(self):
        """Review finding: checks every minute spent a clip's three tries in three minutes."""
        made = []
        clip = {"slug": "Abc-123", "url": "https://clips.twitch.tv/Abc-123", "title": "t", "ts": 1}
        src = os.path.join(self.tmp.name, "src.mp4")

        def fake_download(url, slug):
            open(src, "w").close()
            return src
        self.stub(shorts, is_live=lambda: True, set_priority=lambda level: None, recent_clips=lambda days=7: [clip],
                  clip_details=lambda slug: {}, last_stream_title=lambda: "", download=fake_download,
                  make_short=lambda *a, **k: made.append(1) or os.path.join(self.out, "s.mp4"))
        just_now = dt.datetime.now().isoformat(timespec="seconds")
        shorts.mark_seen("Abc-123", {"failed": "x", "tries": 1, "at": just_now})
        shorts.watch_once(quiet=True)
        self.assertEqual(made, [])
        long_ago = (dt.datetime.now() - dt.timedelta(minutes=11)).isoformat(timespec="seconds")
        shorts.mark_seen("Abc-123", {"failed": "x", "tries": 1, "at": long_ago})
        shorts.watch_once(quiet=True)
        self.assertEqual(made, [1])

    def test_a_quiet_check_with_nothing_new_leaves_the_log_alone(self):
        self.stub(shorts, is_live=lambda: True, set_priority=lambda level: None, recent_clips=lambda days=7: [])
        shorts.watch_once(quiet=True)
        self.assertFalse(os.path.exists(shorts.LOG))
        with open(os.path.join(shorts.STATE, "last.json"), encoding="utf-8") as f:
            self.assertIn("checking every minute", json.load(f)["text"])

    def test_check_now_in_the_app_is_one_check_even_while_live(self):
        made = []
        self.stub(app.Api, _job=lambda api, label, args, after=None, key=None: made.append(args) or "1")
        app.Api().check_now()
        self.assertEqual(made[0][-2:], ["watch", "--once"])


class PageCache(Stubbed):
    def test_new_window_files_clear_the_page_cache_once_and_keep_local_storage(self):
        """Found at switch-in: the new program showed the old screens from the browser's cache."""
        storage = os.path.join(self.tmp.name, "webview")
        default = os.path.join(storage, "EBWebView", "Default")
        for folder in ("Cache", "Code Cache", "Local Storage"):
            os.makedirs(os.path.join(default, folder))
        self.assertTrue(app.fresh_page_cache(storage))
        self.assertEqual(os.listdir(default), ["Local Storage"])
        os.makedirs(os.path.join(default, "Cache"))
        self.assertFalse(app.fresh_page_cache(storage))  # same files: left alone
        self.assertIn("Cache", os.listdir(default))


class Plans(unittest.TestCase):
    def test_the_hook_comes_first_then_the_kept_parts(self):
        pieces = shorts.plan_pieces({"hook": [21, 23.4], "keep": [[8, 30]]}, 30.0)
        self.assertEqual(pieces, [[21.0, 23.4], [8.0, 30.0]])

    def test_no_keep_means_the_whole_clip(self):
        self.assertEqual(shorts.plan_pieces({}, 30.0), [[0.0, 30.0]])

    def test_a_plan_that_would_break_something_is_refused(self):
        for plan in ({"keep": [[10, 20], [15, 25]]},      # overlapping
                     {"keep": [[20, 25], [5, 10]]},       # out of order
                     {"hook": [0, 6]},                    # hook too long
                     {"keep": [[0, 3]]},                  # too short a final
                     {"keep": [[40, 50]]},                # outside the clip
                     {"keep": "all of it"}):
            with self.assertRaises(ValueError, msg=plan):
                shorts.plan_pieces(plan, 30.0)

    def test_captions_move_with_their_part_and_a_cut_part_loses_its_words(self):
        words = [{"start": 2.0, "end": 2.5, "raw": "cut"}, {"start": 10.0, "end": 10.5, "raw": "go"},
                 {"start": 22.0, "end": 22.4, "raw": "boom"}]
        out = shorts.words_through(words, [[21.0, 23.0], [8.0, 30.0]])
        self.assertEqual([w["raw"] for w in out], ["boom", "go", "boom"])
        self.assertAlmostEqual(out[0]["start"], 1.0)    # in the hook
        self.assertAlmostEqual(out[1]["start"], 4.0)    # 10 s is 2 s into the kept part, which starts at 2 s
        self.assertAlmostEqual(out[2]["start"], 16.0)

    def test_the_caption_to_paste_gets_the_new_big_text(self):
        self.assertEqual(shorts.version_caption({"caption": "#gta #twitch #gaming"}, "MISSED THE TURN"),
                         "MISSED THE TURN #gta #twitch #gaming")
        self.assertEqual(shorts.version_caption({"title": "old one", "caption": "old one #gta"}, "NEW"), "NEW #gta")
        self.assertEqual(shorts.version_caption({"title": "old one", "caption": "old one #gta"}, None), "#gta")

    def test_big_text_is_kept_changed_or_taken_off(self):
        info = {"title": "Mine"}
        self.assertEqual(shorts.plan_title({}, info), "Mine")
        self.assertEqual(shorts.plan_title({"title": "New"}, info), "New")
        self.assertIsNone(shorts.plan_title({"title": ""}, info))
        with self.assertRaises(ValueError):
            shorts.plan_title({"title": "x" * 61}, info)

    def test_names_and_versions(self):
        self.assertEqual(shorts.base_name("GTA 2026-11-23 Jazzy v3 B (2).mp4"), "GTA 2026-11-23 Jazzy")
        self.assertEqual(shorts.version_of({"version": "2 A"}), (2, "A"))
        self.assertEqual(shorts.version_of({}), (1, ""))

    def test_a_style_must_be_one_of_the_named_ones(self):
        with self.assertRaises(ValueError):
            shorts.check_plan({"style": "Wild"}, {}, 2, "A")
        with self.assertRaises(ValueError):
            shorts.check_plan({}, {}, 1, "A")  # version 1 is the first short
        shorts.check_plan({"style": "Teaser first"}, {}, 2, "B")


def write_short(folder, name, url=LINK, extra=""):
    path = os.path.join(folder, name + ".mp4")
    with open(path, "w") as f:
        f.write("video")
    with open(os.path.join(folder, name + ".txt"), "w", encoding="utf-8") as f:
        f.write(f"Title: none yet.\nGame: GTA VI\nTwitch clip: {url}\n{extra}")
    return path


class MakingAVersion(Stubbed):
    def test_a_version_lands_beside_the_short_with_its_style_and_changes(self):
        first = write_short(self.out, "Gta 2026-11-23 Jazzy")
        got = {}

        def fake_render(src, ass, cam, out, start=0.0, end=None, level=False, plan=None):
            got["level"] = level
            open(out, "w").close()

        def fake_ass(words, duration, title, big=(), bodies=(), font="Classic", look=None, tune=None):
            got.update(words=words, duration=duration, title=title, font=font)
            return ""
        self.stub(shorts.camfind, has_live_captions=lambda src: False, find_cam=lambda src: {"crop": None, "face": None})
        self.stub(shorts, probe=lambda p: (1920, 1080, 30.0), render=fake_render, build_ass=fake_ass,
                  join_pieces=lambda src, pieces: os.path.join(shorts.WORK, "joined.mp4"),
                  sound_track=lambda *args: None,
                  caption_words=lambda src, language="en": [{"start": 22.0, "end": 22.4, "raw": "boom"}])
        os.makedirs(shorts.WORK, exist_ok=True)
        plan = {"hook": [21, 23.4], "keep": [[8, 30]], "title": "MISSED THE TURN", "style": "Teaser first",
                "changes": ["Opens on the crash as a teaser", "Cut 8 s of driving."]}
        out = shorts.make_version(os.path.join(self.tmp.name, "src.mp4"), plan,
                                  dict(app.read_txt(first[:-4] + ".txt"), caption_font="Respawn"),
                                  os.path.basename(first), 2, "A", self.out)
        self.assertEqual(os.path.basename(out), "Gta 2026-11-23 Jazzy v2 A.mp4")
        self.assertTrue(os.path.exists(first))
        self.assertEqual(got["font"], "Respawn")
        self.assertTrue(got["level"])
        self.assertAlmostEqual(got["duration"], 24.4)
        info = app.read_txt(out[:-4] + ".txt")
        self.assertEqual(shorts.version_of(info), (2, "A"))
        self.assertEqual(info["style"], "Teaser first")
        self.assertEqual(info["caption_font"], "Respawn")
        self.assertTrue(info["made_from"].startswith("Gta 2026-11-23 Jazzy.mp4"))
        self.assertEqual(info["changes"], "Opens on the crash as a teaser; Cut 8 s of driving")
        self.assertEqual(app.short_key(os.path.basename(out), info), "Abc-123")  # one clip, one judging
        self.assertEqual(info["caption"], "MISSED THE TURN #twitch #gaming")

    def test_a_bad_plan_is_refused_before_anything_is_downloaded(self):
        write_short(self.out, "s")
        plan = os.path.join(self.tmp.name, "plan.json")
        with open(plan, "w") as f:
            json.dump({"hook": [0, 9]}, f)
        fetched = []
        self.stub(shorts, source_of=lambda info, out=None: fetched.append(info))
        with self.assertRaises(ValueError):
            shorts.make_version_of("s.mp4", plan, 2, "A", self.out)
        self.assertEqual(fetched, [])

    def test_a_moment_of_a_long_video_is_fetched_from_its_source_file(self):
        video = os.path.join(self.tmp.name, "stream.mp4")
        open(video, "w").close()
        cuts = []
        self.stub(shorts, cut_segment=lambda v, s, e: cuts.append((v, s, e)) or "piece.mp4")
        self.assertEqual(shorts.source_of({"source": video, "moment": "939.8 s to 990.0 s"}), "piece.mp4")
        self.assertEqual(cuts, [(video, 939.8, 990.0)])


class Rounds(Window):
    """The person's flow (2026-11-29): judge, send for changes, judge A and B, pick, ... , Finished."""

    def setUp(self):
        super().setUp()
        # TRIAL keeps state() from starting its own send in the background, which could hold the
        # sending lock when a test calls _send_due itself. The wake-up is stubbed below either way.
        self.stub(app, REEDITS=os.path.join(self.tmp.name, "state", "reedits.json"), TRIAL=True)
        self.woken = []
        self.wake(lambda service, body, what: self.woken.append((service, body)) or None)
        self.short("Clip one", LINK)

    def wake(self, fn):
        """Stand in for the call to T3. Put back as it was: a static method, not a plain function."""
        original = app.Api.__dict__["_wake"]
        app.Api._wake = staticmethod(fn)
        self.addCleanup(setattr, app.Api, "_wake", original)

    def edits(self):
        return app.load_reedits()

    def judge(self, name="Clip one.mp4", which="", note="better hook please", value=None):
        for c, v in SIX.items():
            self.api.score("Abc-123", name, c, value or v, which)
        if which != "final":
            self.api.note("Abc-123", name, note, which)

    def due_now(self):
        edits = self.edits()
        for e in edits:
            e["due"] = "2000-01-01T00:00:00"
        app.save_reedits(edits)

    def ab(self, version=2):
        for label, style in (("A", "Teaser first"), ("B", "Straight in")):
            write_short(self.out, f"Clip one v{version} {label}", extra=f"Version: {version} {label}\nStyle: {style}\n")

    def item(self):
        return self.api.state()["items"][0]

    def test_send_for_changes_needs_six_scores_and_a_note(self):
        for c, v in SIX.items():
            self.api.score("Abc-123", "Clip one.mp4", c, v)
        r = self.api.send_changes("Abc-123", "Clip one.mp4")
        self.assertFalse(r["ok"])
        self.assertIn("note", r["error"])
        self.assertEqual(self.edits(), [])

    def test_send_for_changes_waits_a_minute_then_goes_to_t3(self):
        self.judge()
        self.assertTrue(self.api.send_changes("Abc-123", "Clip one.mp4")["ok"])
        item = self.item()
        self.assertFalse(item["sent"])                     # still in To judge
        self.assertTrue(item["changes"])
        self.assertEqual(item["scores"], {})               # the next version starts blank
        self.assertEqual(item["rounds"][0]["note"], "better hook please")
        self.assertEqual(self.edits()[0]["version"], 2)
        self.api._send_due()
        self.assertEqual(self.woken, [])                   # not before the minute is up
        self.due_now()
        self.api._send_due()
        self.assertEqual(self.woken, [(app.REEDIT_SERVICE, {"reedit": self.edits()[0]["id"]})])
        self.assertEqual(self.edits()[0]["status"], "sent")

    def test_undo_within_the_minute_brings_the_judging_back(self):
        self.judge()
        self.api.send_changes("Abc-123", "Clip one.mp4")
        self.assertTrue(self.api.take_back("Abc-123")["ok"])
        self.due_now()
        self.api._send_due()
        self.assertEqual(self.woken, [])
        item = self.item()
        self.assertEqual(item["scores"]["Hook"], 2)
        self.assertEqual(item["note"], "better hook please")
        self.assertFalse(item["changes"])
        self.assertEqual(item["rounds"], [])

    def test_undo_pressed_while_it_goes_to_t3_is_refused(self):
        """The minute is up and the app is waking T3: an Undo in that moment must not report the
        scores and note back while the re-edit still goes."""
        self.judge()
        self.api.send_changes("Abc-123", "Clip one.mp4")
        self.due_now()
        undo = []
        self.wake(lambda service, body, what: undo.append(self.api.take_back("Abc-123")) or None)
        self.api._send_due()
        self.assertFalse(undo[0]["ok"])
        self.assertEqual(self.edits()[0]["status"], "sent")
        self.assertTrue(self.item()["changes"])

    def test_a_t3_run_that_takes_it_during_the_wake_up_keeps_it(self):
        """A T3 run already going can claim the re-edit ("working") before the wake-up answers; the
        answer must not put it back to "sent" for another run to take."""
        self.judge()
        self.api.send_changes("Abc-123", "Clip one.mp4")
        self.due_now()

        def t3_takes_it(service, body, what):
            edits = self.edits()
            edits[0]["status"] = "working"
            app.save_reedits(edits)
        self.wake(t3_takes_it)
        self.api._send_due()
        self.assertEqual(self.edits()[0]["status"], "working")

    def test_a_t3_run_that_takes_the_next_one_of_a_batch_keeps_it(self):
        """Two re-edits due at once: the first wake-up starts a run that takes the second before the
        app gets to it. The app must not wake T3 for it again or put it back to "sent"."""
        self.judge()
        self.api.send_changes("Abc-123", "Clip one.mp4")
        edits = self.edits()
        second = dict(edits[0], id="second", key="Other-1")
        app.save_reedits(edits + [second])
        data = app.load_scores()
        data["Other-1"] = {"changes": "2026-11-30T00:00:00"}
        app.save_scores(data)
        self.due_now()

        def t3_takes_the_second(service, body, what):
            self.woken.append(body)
            edits = self.edits()
            for e in edits:
                if e["id"] == "second":
                    e["status"] = "working"
            app.save_reedits(edits)
        self.wake(t3_takes_the_second)
        self.api._send_due()
        self.assertEqual([e["status"] for e in self.edits()], ["sent", "working"])
        self.assertEqual(len(self.woken), 1)

    def test_a_note_for_a_version_that_moved_away_is_refused(self):
        """B lost the pick and moved to "other versions": a late note for B must not land anywhere."""
        self.ab()
        for name in ("Clip one v2 A.mp4", "Clip one v2 B.mp4"):
            self.judge(name, which=name[-5], value=7)
        self.api.pick("Abc-123", "A")
        before = app.load_scores()
        r = self.api.note("Abc-123", "Clip one v2 B.mp4", "late B", "B")
        self.assertFalse(r["ok"])
        self.assertEqual(app.load_scores(), before)
        self.assertFalse(self.api.score("Abc-123", "Clip one v2 B.mp4", "Hook", 3, "B")["ok"])

    def test_a_late_note_for_an_older_version_is_refused(self):
        """Version 2 is on screen and judged; a note for version 1, still in the folder, must not roll the
        judging back to version 1."""
        write_short(self.out, "Clip one v2", extra="Version: 2\n")
        self.judge("Clip one v2.mp4", note="v2 note")
        before = app.load_scores()
        r = self.api.note("Abc-123", "Clip one.mp4", "late v1 note")
        self.assertTrue(r.get("gone"))
        self.assertEqual(app.load_scores(), before)

    def test_a_late_note_for_an_older_render_of_a_side_is_refused(self):
        """B was remade as "v2 B (2)": the window shows the newer one, so a note for the first B is refused."""
        self.ab()
        os.utime(os.path.join(self.out, "Clip one v2 B.mp4"), ns=(1, 1))
        write_short(self.out, "Clip one v2 B (2)", extra="Version: 2 B\nStyle: Straight in\n")
        self.assertTrue(self.api.note("Abc-123", "Clip one v2 B.mp4", "late", "B").get("gone"))
        self.assertTrue(self.api.note("Abc-123", "Clip one v2 B (2).mp4", "on screen", "B")["ok"])

    def test_a_note_never_takes_the_judging_back_a_version(self):
        """Judging stands at version 2; a note for version 1 (its newer file not in the folder yet, say) is
        refused rather than rolling the judging back."""
        data = app.load_scores()
        data["Abc-123"] = {"version": 2, "scores": {"Hook": 9}, "note": "v2 note"}
        app.save_scores(data)
        self.assertTrue(self.api.note("Abc-123", "Clip one.mp4", "late v1").get("gone"))
        self.assertEqual(app.load_scores()["Abc-123"]["note"], "v2 note")

    def test_once_with_t3_it_cannot_be_taken_back_or_sent_twice(self):
        self.judge()
        self.api.send_changes("Abc-123", "Clip one.mp4")
        self.api._send_due(all_waiting=True)
        self.assertFalse(self.api.take_back("Abc-123")["ok"])
        self.judge()
        self.assertFalse(self.api.send_changes("Abc-123", "Clip one.mp4")["ok"])

    def test_closing_the_window_sends_what_is_still_waiting(self):
        self.judge()
        self.api.send_changes("Abc-123", "Clip one.mp4")
        self.api._send_due(all_waiting=True)
        self.assertEqual(len(self.woken), 1)

    def test_a_and_b_come_back_to_to_judge_side_by_side(self):
        self.judge()
        self.api.send_changes("Abc-123", "Clip one.mp4")
        self.ab()
        item = self.item()
        self.assertFalse(item["sent"])
        self.assertEqual(item["version"], 2)
        self.assertEqual([p["label"] for p in item["pair"]], ["A", "B"])
        self.assertEqual(item["pair"][0]["info"]["style"], "Teaser first")

    def test_both_are_scored_then_one_is_picked_and_the_rest_moves_out(self):
        self.judge()
        self.api.send_changes("Abc-123", "Clip one.mp4")
        self.ab()
        self.judge("Clip one v2 A.mp4", "A", "teaser works")
        self.assertFalse(self.api.pick("Abc-123", "B")["ok"])  # B not scored yet
        self.judge("Clip one v2 B.mp4", "B", "too slow", value=4)
        r = self.api.pick("Abc-123", "A", "the crash first grabs you")
        self.assertTrue(r["ok"])
        item = self.item()
        self.assertIsNone(item["pair"])
        self.assertEqual(item["name"], "Clip one v2 A.mp4")
        self.assertEqual(item["note"], "teaser works")        # the winner's judging is the short's now
        self.assertEqual(sorted(os.listdir(self.out)), ["Clip one v2 A.mp4", "Clip one v2 A.txt", "other versions"])
        self.assertEqual(sorted(os.listdir(os.path.join(self.out, "other versions"))),
                         ["Clip one v2 B.mp4", "Clip one v2 B.txt", "Clip one.mp4", "Clip one.txt"])
        styles = self.api.state()["stats"]["styles"]
        self.assertEqual(styles, {"Teaser first": {"won": 1, "lost": 0}, "Straight in": {"won": 0, "lost": 1}})

    def test_both_styles_are_counted_even_if_one_was_scored_before_its_style_was_known(self):
        self.ab()
        app.save_scores({"Abc-123": {"ab": {"2": {"A": {"scores": dict(SIX)}}}, "v": 3}})
        self.judge("Clip one v2 B.mp4", "B", "slow")
        self.assertTrue(self.api.pick("Abc-123", "A")["ok"])
        self.assertEqual(self.api.state()["stats"]["styles"],
                         {"Teaser first": {"won": 1, "lost": 0}, "Straight in": {"won": 0, "lost": 1}})

    def test_finished_takes_six_scores_again_and_moves_it_to_post(self):
        self.judge()
        self.assertFalse(self.api.finish("Abc-123", "Clip one.mp4")["ok"])
        self.judge(which="final", value=9)
        self.assertTrue(self.api.finish("Abc-123", "Clip one.mp4")["ok"])
        item = self.item()
        self.assertTrue(item["sent"])
        self.assertEqual(item["finalScores"]["Overall"], 9)
        self.assertEqual(item["scores"]["Overall"], 4)       # the round's own scores stay too
        self.assertEqual(self.api.state()["stats"]["overall"], 9)

    def test_older_judging_counts_as_finished_with_its_scores(self):
        app.save_scores({"Abc-123": {"scores": dict(SIX), "note": "x", "sent": "2026-11-28T17:00:00", "v": 2}})
        app.migrate_scores()
        entry = app.load_scores()["Abc-123"]
        self.assertEqual(entry["final_scores"], SIX)
        self.assertEqual(entry["v"], 3)
        self.assertTrue(self.item()["sent"])

    def test_the_t3_button_opens_a_thread_at_once(self):
        r = self.api.talk("Abc-123", "Clip one.mp4")
        self.assertTrue(r["ok"])
        self.assertEqual(self.woken, [(app.TALK_SERVICE, {"talk": self.edits()[0]["id"]})])
        self.assertEqual(self.item()["talk"]["status"], "sent")
        self.assertIsNone(self.item()["reedit"])

    def test_t3_not_reachable_is_kept_for_send_again(self):
        self.wake(lambda service, body, what: "not sent: couldn't reach T3")
        r = self.api.talk("Abc-123", "Clip one.mp4")
        self.assertFalse(r["ok"])
        self.assertEqual(self.edits()[0]["status"], "not sent: couldn't reach T3")
        self.wake(lambda service, body, what: None)
        self.assertTrue(self.api.resend_reedit(self.edits()[0]["id"])["ok"])

    def test_a_re_edit_stuck_with_t3_for_three_hours_can_be_sent_again(self):
        self.judge()
        self.api.send_changes("Abc-123", "Clip one.mp4")
        self.api._send_due(all_waiting=True)
        edit = self.edits()[0]["id"]
        self.assertFalse(self.api.resend_reedit(edit)["ok"])
        edits = self.edits()
        edits[0]["sent_at"] = (dt.datetime.now() - dt.timedelta(hours=4)).isoformat(timespec="seconds")
        app.save_reedits(edits)
        self.assertTrue(self.item()["reedit"]["stuck"])
        self.assertTrue(self.api.resend_reedit(edit)["ok"])
        self.assertEqual(len(self.woken), 2)

    def test_big_text_and_trim_are_not_remade_on_a_re_edited_version(self):
        write_short(self.out, "Clip one v2 A", extra="Version: 2 A\n")
        for r in (self.api.retitle("Clip one v2 A.mp4", "NEW"), self.api.untitle("Clip one v2 A.mp4"),
                  self.api.retrim("Clip one v2 A.mp4"), self.api.untrim("Clip one v2 A.mp4")):
            self.assertFalse(r["ok"])
            self.assertIn("send it for changes", r["error"])
        self.assertEqual(self.made, [])

    def sent_and_ended(self, status):
        self.judge()
        self.api.send_changes("Abc-123", "Clip one.mp4")
        self.api._send_due(all_waiting=True)
        edits = self.edits()
        edits[-1]["status"] = status
        app.save_reedits(edits)

    def test_back_to_judging_after_a_re_edit_that_ended_without_a_and_b(self):
        """Review finding: after skipped, failed or not sent the short was stuck at Being re-edited."""
        for status in ("skipped", "failed", "not sent: you went live"):
            self.sent_and_ended(status)
            self.assertTrue(self.api.take_back("Abc-123")["ok"], status)
            item = self.item()
            self.assertFalse(item["changes"])
            self.assertEqual(item["note"], "better hook please")
            self.assertEqual(item["rounds"], [])

    def test_back_to_judging_after_only_a_was_made_shows_the_judged_version(self):
        """Review finding, round 2: the half-made A showed blank in place of the version judged."""
        self.sent_and_ended("failed")
        write_short(self.out, "Clip one v2 A", extra="Version: 2 A\nStyle: Teaser first\n")
        self.assertTrue(self.api.take_back("Abc-123")["ok"])
        item = self.item()
        self.assertEqual((item["name"], item["note"]), ("Clip one.mp4", "better hook please"))
        self.assertTrue(os.path.exists(os.path.join(self.out, "other versions", "Clip one v2 A.mp4")))

    def test_no_back_to_judging_while_t3_works_on_it(self):
        self.sent_and_ended("working")
        self.assertFalse(self.api.take_back("Abc-123")["ok"])

    def test_a_remade_a_beside_the_first_try_still_makes_a_pair(self):
        """Review finding: v2 A, v2 A (2) and v2 B showed no A/B screen at all."""
        self.judge()
        self.api.send_changes("Abc-123", "Clip one.mp4")
        self.ab()
        write_short(self.out, "Clip one v2 A (2)", extra="Version: 2 A\nStyle: Teaser first\n")
        os.utime(os.path.join(self.out, "Clip one v2 A.mp4"), (1, 1))
        pair = self.item()["pair"]
        self.assertEqual([p["name"] for p in pair], ["Clip one v2 A (2).mp4", "Clip one v2 B.mp4"])

    def test_a_version_made_in_a_t3_thread_starts_with_blank_judging(self):
        """Review finding: it arrived with the old version's scores and note, one Enter from being sent."""
        self.judge()
        write_short(self.out, "Clip one v2", extra="Version: 2\n")
        item = self.item()
        self.assertEqual((item["name"], item["scores"], item["note"]), ("Clip one v2.mp4", {}, ""))
        self.assertFalse(self.api.send_changes("Abc-123", "Clip one v2.mp4")["ok"])
        self.api.score("Abc-123", "Clip one v2.mp4", "Hook", 9)
        item = self.item()
        self.assertEqual(item["scores"], {"Hook": 9})
        self.assertEqual(item["rounds"][0]["note"], "better hook please")  # the old judging is kept as history
        self.assertEqual(item["rounds"][0]["version"], 1)

    def test_a_trial_folder_keeps_its_own_re_edit_list(self):
        real = app.REEDITS
        trial = os.path.join(self.tmp.name, "trial")
        os.makedirs(trial)
        for name in ("SCORES", "OLD_SCORES", "DROPS", "REEDITS", "IDS", "TRIAL"):
            self.stub(app, **{name: getattr(app, name)})
        self.stub(shorts, OUT_DIR=shorts.OUT_DIR)
        app.use_folder(trial)
        self.assertEqual(app.REEDITS, os.path.join(trial, "reedits.json"))
        self.assertNotEqual(app.REEDITS, real)


if __name__ == "__main__":
    unittest.main()
