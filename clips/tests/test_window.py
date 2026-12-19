"""Tests for what the Clips window does with the shorts: judging, posting marks, setting aside,
replacing, and the plain words it shows. Same rules as test_clips.py: no internet, no window."""
import json
import os
import sys
import time
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import app  # noqa: E402
import shorts  # noqa: E402
from test_features import Stubbed  # noqa: E402

LINK = "https://clips.twitch.tv/Abc-123"


class Window(Stubbed):
    def setUp(self):
        super().setUp()
        self.stub(app, DROPS=os.path.join(self.tmp.name, "state", "drops.json"), _jobs={}, _asks={},
                  task_state=lambda: {"exists": False, "on": False})
        self.api = app.Api()
        self.made = []
        self.stub(app.Api, _job=lambda api, label, args, after=None, key=None: self.made.append(args) or "1")

    def scores(self):
        return app.load_scores().get("Abc-123", {})


class CaptionFonts(Window):
    def test_font_change_keeps_title_trim_and_chosen_teaser(self):
        self.short("one", LINK, title="Watch this")
        with open(os.path.join(self.out, "one.txt"), "a", encoding="utf-8") as f:
            f.write("Opening: 18.500\nTrimmed: off\n")
        self.assertTrue(self.api.set_caption_font("one.mp4", "Apex")["ok"])
        args = self.made[0]
        self.assertIn("--no-trim", args)
        for flag, value in [("--title", "Watch this"), ("--hook-at", "18.500"), ("--caption-font", "Apex")]:
            self.assertEqual(args[args.index(flag)+1], value)

    def test_keep_font_on_retitle_and_trim_and_allow_switch_back_to_classic(self):
        self.short("one", LINK)
        with open(os.path.join(self.out, "one.txt"), "a", encoding="utf-8") as f:
            f.write("Caption font: Mochi\n")
        self.api.retitle("one.mp4", "New words")
        self.api.retrim("one.mp4")
        self.api.make(LINK, "", replace=True)
        self.assertEqual(len(self.made), 3)
        for args in self.made:
            self.assertEqual(args[args.index("--caption-font")+1], "Mochi")
        self.assertTrue(self.api.set_caption_font("one.mp4", "Classic")["ok"])
        self.assertNotIn("Mochi", self.made[-1])

    def test_no_job_for_unknown_unchanged_or_reedited_shorts(self):
        self.short("one", LINK)
        for font in ("Classic", "Unknown"):
            self.assertFalse(self.api.set_caption_font("one.mp4", font)["ok"])
        with open(os.path.join(self.out, "one.txt"), "a", encoding="utf-8") as f:
            f.write("Version: 2 B\n")
        self.assertFalse(self.api.set_caption_font("one.mp4", "Respawn")["ok"])
        self.assertFalse(self.made)


class Teasers(Window):
    def test_the_player_position_accounts_for_trim_and_existing_teaser(self):
        self.short("one", LINK, title="Still here")
        with open(os.path.join(self.out, "one.txt"), "a", encoding="utf-8") as f:
            f.write("Timeline: 4.000 2.500\n")
        self.assertFalse(self.api.teaser("one.mp4", 1.0)["ok"])
        self.assertFalse(self.made)
        self.assertTrue(self.api.teaser("one.mp4", 9.75)["ok"])
        args = self.made[0]
        self.assertEqual(args[args.index("--hook-at") + 1], "11.250")
        self.assertIn("Still here", args)

    def test_a_moment_after_a_shortened_pause_maps_past_the_pause(self):
        self.short("one", LINK)
        with open(os.path.join(self.out, "one.txt"), "a", encoding="utf-8") as f:
            f.write("Timeline: 4.000 3.000\nCuts: 8.000-10.500, 14.000-15.000\n")
        for position, source in ((6.0, "7.000"), (8.0, "11.500"), (12.0, "16.500")):
            self.made.clear()
            self.assertTrue(self.api.teaser("one.mp4", position)["ok"])
            self.assertEqual(self.made[0][self.made[0].index("--hook-at") + 1], source)

    def test_older_shorts_map_player_seconds_from_the_trimmed_start(self):
        self.short("one", LINK)
        with open(os.path.join(self.out, "one.txt"), "a", encoding="utf-8") as f:
            f.write("Trimmed: 2.5 s off the start (quiet).\n")
        self.api.teaser("one.mp4", 12)
        self.assertIn("14.500", self.made[0])

    def test_retitle_and_untrim_keep_a_manual_choice_or_removal(self):
        self.short("one", LINK)
        with open(os.path.join(self.out, "one.txt"), "a", encoding="utf-8") as f:
            f.write("Opening: 13.500\n")
        self.api.untrim("one.mp4")
        self.assertIn("13.500", self.made[0])
        self.api.teaser("one.mp4", None)
        self.assertIn("--no-hook", self.made[1])
        self.assertNotIn("--hook-at", self.made[1])
        self.short("one", LINK)
        with open(os.path.join(self.out, "one.txt"), "a", encoding="utf-8") as f:
            f.write("Opening: off\n")
        self.api.retitle("one.mp4", "New title")
        self.assertIn("--no-hook", self.made[2])

    def test_a_reedit_cannot_be_replaced_by_a_teaser(self):
        self.short("one", LINK)
        with open(os.path.join(self.out, "one.txt"), "a", encoding="utf-8") as f:
            f.write("Version: 2 A\n")
        self.assertFalse(self.api.teaser("one.mp4", 6)["ok"])
        self.assertFalse(self.made)


class Judging(Window):
    def test_finished_needs_all_six_finished_scores_and_can_be_taken_back(self):
        self.short("one", LINK)
        self.api.score("Abc-123", "one.mp4", "Hook", 7, "final")
        self.assertFalse(self.api.finish("Abc-123", "one.mp4")["ok"])
        for category in app.CATEGORIES:
            self.api.score("Abc-123", "one.mp4", category, 7, "final")
        self.assertTrue(self.api.finish("Abc-123", "one.mp4")["ok"])
        self.assertTrue(self.api.state()["items"][0]["sent"])
        self.api.unfinish("Abc-123")
        item = self.api.state()["items"][0]
        self.assertFalse(item["sent"])
        self.assertEqual(item["finalScores"]["Hook"], 7)

    def test_averages_come_from_sent_shorts_only(self):
        data = {"a": {"sent": "x", "scores": {c: 8 for c in app.CATEGORIES}},
                "b": {"scores": {c: 2 for c in app.CATEGORIES}}}
        data["a"]["scores"]["Title"] = 3
        found = app.stats(data)
        self.assertEqual((found["count"], found["overall"], found["weakest"]), (1, 8, ("Title", 3)))


class FailedJobs(Window):
    def test_a_failed_make_is_tried_again_once(self):
        app._jobs["x"] = {"label": "Short: X", "state": "failed", "line": "It didn't work", "key": "k", "step": 0, "started": 0}
        app._retry["x"] = ("Short: X", ["make"], None, "k")
        self.addCleanup(app._retry.clear)
        self.assertTrue(self.api.retry_job("x")["ok"])
        self.assertFalse(self.api.retry_job("x")["ok"])  # a second press finds nothing to try again
        self.assertEqual(len(self.made), 1)

    def test_two_failed_cards_for_one_clip_start_one_make(self):
        for job_id in ("x", "y"):
            app._jobs[job_id] = {"label": "Short: X", "state": "failed", "line": "It didn't work", "key": "k", "step": 0, "started": 0}
            app._retry[job_id] = ("Short: X", ["make"], None, "k")
        self.addCleanup(app._retry.clear)
        second, pressed = [], []

        def starting(api, label, args, after=None, key=None):  # the second press lands while the first starts its make
            if not pressed:
                pressed.append(1)
                second.append(api.retry_job("y"))
            return "1"
        self.stub(app.Api, _job=starting)
        self.assertTrue(self.api.retry_job("x")["ok"])
        self.assertFalse(second[0]["ok"])

    def test_a_program_windows_wont_start_says_so_and_can_be_tried_again(self):
        self.stub(app.Api, _job=self.saved[(app.Api, "_job")])  # the real one, not the stand-in setUp put in

        def refuse(*a, **k):
            raise PermissionError(13, "Access is denied")
        self.stub(app.subprocess, Popen=refuse)
        job = self.api._job("Short: X", ["C:\\py\\python.exe", "shorts.py"], None, "k")
        for _ in range(100):
            if app._jobs[job]["state"] != "running":
                break
            time.sleep(0.02)
        self.assertEqual(app._jobs[job]["state"], "failed")
        self.assertIn("Windows wouldn't start the program that makes shorts", app._jobs[job]["line"])


class Log(unittest.TestCase):
    def test_a_failed_clip_is_named_after_the_short_it_was_making(self):
        lines = ["2026-11-30 01:00:00    making: 'COP CHASE' (GTA VI)", "2026-11-30 01:00:30      failed (try 1 of 3): boom"]
        self.assertTrue(app.plain_log(lines)[-1].endswith("COP CHASE didn't work (try 1 of 3)"))

    def test_a_make_from_the_window_between_does_not_lose_the_watchers_name(self):
        lines = ["2026-11-30 01:00:00    making: 'COP CHASE' (GTA VI)", "2026-11-30 01:00:05    making one: C:\\v\\a.mp4",
                 "2026-11-30 01:00:30      failed (try 1 of 3): boom"]
        self.assertTrue(app.plain_log(lines)[-1].endswith("COP CHASE didn't work (try 1 of 3)"))

    def test_a_title_with_an_apostrophe_is_named_too(self):
        lines = ['2026-11-30 01:00:00    making: "Kyle\'s clip" (GTA VI)', "2026-11-30 01:00:30      failed (try 1 of 3): boom"]
        self.assertTrue(app.plain_log(lines)[-1].endswith("Kyle's clip didn't work (try 1 of 3)"))

    def test_a_second_failure_is_not_given_the_first_ones_name(self):
        lines = ["2026-11-30 01:00:00    making: 'COP CHASE' (GTA VI)", "2026-11-30 01:00:30      failed (try 1 of 3): boom",
                 "2026-11-30 01:01:00      failed (try 2 of 3): boom"]
        self.assertTrue(app.plain_log(lines)[-1].endswith("A clip didn't work (try 2 of 3)"))

    def test_a_failure_after_a_finished_short_is_not_given_its_name(self):
        lines = ["2026-11-30 01:00:00    making: 'COP CHASE' (GTA VI)", "2026-11-30 01:00:20      ready: C:\\x\\COP CHASE.mp4",
                 "2026-11-30 01:01:00      failed (try 1 of 3): boom"]
        self.assertTrue(app.plain_log(lines)[-1].endswith("A clip didn't work (try 1 of 3)"))


class Posting(Window):
    def test_ticks_keep_their_day_when_an_untick_is_undone(self):
        self.short("one", LINK)
        self.api.set_posted("Abc-123", "one.mp4", "youtube", True, "2026-11-20")
        self.api.set_posted("Abc-123", "one.mp4", "youtube", False)
        self.assertEqual(self.scores()["posted"], {})
        self.api.set_posted("Abc-123", "one.mp4", "youtube", True, "2026-11-20")
        self.assertEqual(self.scores()["posted"], {"youtube": "2026-11-20"})
        self.assertFalse(self.api.set_posted("Abc-123", "one.mp4", "myspace", True)["ok"])

    def test_the_caption_comes_from_the_txt_until_he_writes_his_own(self):
        self.short("one", LINK)
        with open(os.path.join(self.out, "one.txt"), "a", encoding="utf-8") as f:
            f.write("\nCaption to paste:\n#gtavi #twitch\n")
        self.assertEqual(self.api.state()["items"][0]["caption"], "#gtavi #twitch")
        self.api.set_caption("Abc-123", "one.mp4", "mine")
        self.api.set_post_title("Abc-123", "one.mp4", "My title")
        item = self.api.state()["items"][0]
        self.assertEqual((item["caption"], item["postTitle"]), ("mine", "My title"))

    def test_set_aside_moves_both_files_and_brings_them_back(self):
        self.short("one", LINK)
        self.assertTrue(self.api.set_aside("one.mp4")["ok"])
        aside = os.path.join(self.out, app.ASIDE)
        self.assertEqual(sorted(os.listdir(aside)), ["one.mp4", "one.txt"])
        self.assertEqual(self.api.state()["items"], [])
        self.assertEqual([a["name"] for a in self.api.state()["aside"]], ["one.mp4"])
        self.assertTrue(self.api.restore("one.mp4")["ok"])
        self.assertTrue(os.path.isfile(os.path.join(self.out, "one.txt")))

    def test_set_aside_takes_only_a_file_name(self):
        self.assertFalse(self.api.set_aside("..\\elsewhere.mp4")["ok"])


class NothingIsLost(Window):
    """From the review of this branch."""

    def put(self, folder, name, text, video=b"video"):
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, name + ".mp4"), "wb") as f:
            f.write(video)
        with open(os.path.join(folder, name + ".txt"), "w", encoding="utf-8") as f:
            f.write(text)

    def test_a_new_short_never_takes_the_name_of_a_set_aside_one(self):
        self.short("one", LINK)
        self.api.set_aside("one.mp4")
        self.assertEqual(os.path.basename(shorts.unique_path(self.out, "one", ".mp4")), "one (2).mp4")

    def test_bringing_back_during_a_make_touches_nothing(self):
        aside = os.path.join(self.out, app.ASIDE)
        self.put(aside, "one", f"Twitch clip: {LINK}\nold\n", b"old video")
        with open(os.path.join(self.out, "one.txt"), "w", encoding="utf-8") as f:
            f.write("new text, video still rendering\n")
        app._jobs["j"] = {"state": "running", "key": "Abc-123"}
        self.assertFalse(self.api.restore("one.mp4")["ok"])
        del app._jobs["j"]
        self.assertTrue(self.api.restore("one.mp4")["ok"])  # a stray name there gets a number instead
        with open(os.path.join(self.out, "one.txt"), encoding="utf-8") as f:
            self.assertIn("new text", f.read())
        with open(os.path.join(self.out, "one (2).mp4"), "rb") as f:
            self.assertEqual(f.read(), b"old video")

    def test_bringing_back_beside_a_newer_short_of_the_clip_is_refused(self):
        self.put(os.path.join(self.out, app.ASIDE), "old", f"Twitch clip: {LINK}\n")
        self.short("new", LINK)
        self.assertIn("newer short", self.api.restore("old.mp4")["error"])
        self.assertTrue(os.path.isfile(os.path.join(self.out, app.ASIDE, "old.mp4")))

    def test_undo_works_when_an_older_short_of_the_clip_stays_behind(self):
        # Second review round: Undo was refused although the short left behind was the older one.
        older = self.short("M", LINK)
        os.utime(older, (time.time() - 100, time.time() - 100))
        self.short("M (2)", LINK)
        moved = self.api.set_aside("M (2).mp4")
        self.assertTrue(self.api.restore(moved["name"])["ok"])

    def test_a_late_undo_of_dont_send_keeps_a_send_made_since(self):
        app.save_drops([{"id": "d", "status": "not sent: x", "name": "v.mp4", "seconds": 900}])
        self.api.forget_drop("d")
        drops = app.load_drops()
        drops[0]["status"] = "sent"
        app.save_drops(drops)
        self.api.forget_drop("d", True)
        self.assertEqual(app.load_drops()[0]["status"], "sent")

    def test_setting_aside_twice_under_one_name_keeps_both(self):
        self.put(os.path.join(self.out, app.ASIDE), "one", "first\n", b"first")
        self.short("one", "https://clips.twitch.tv/Zzz-999")
        self.assertTrue(self.api.set_aside("one.mp4")["ok"])
        self.assertEqual(sorted(os.listdir(os.path.join(self.out, app.ASIDE))),
                         ["one (2).mp4", "one (2).txt", "one.mp4", "one.txt"])

    def test_a_release_import_does_not_send_again_what_was_moved_back(self):
        self.short("one", LINK)
        old = {"Abc-123": {"scores": {c: 7 for c in app.CATEGORIES}, "sent": "2026-11-28T17:00:00",
                           "updated": "2026-11-28T17:00:00", "v": 2}}
        source = os.path.join(self.tmp.name, "imported.json")
        with open(source, "w", encoding="utf-8") as f:
            json.dump(old, f)
        app.save_scores(json.loads(json.dumps(old)))
        self.api.unfinish("Abc-123")
        app.import_scores(source)
        self.assertNotIn("sent", self.scores())


class Replacing(Window):
    def test_a_link_that_has_a_short_asks_first_and_says_what_happens_to_the_title(self):
        self.short("one", LINK, title="Old card")
        asked = self.api.make(LINK, "")
        self.assertIn("keeps its big text", asked["confirm"])
        self.assertIn("gets the new big text", self.api.make(LINK, "New card")["confirm"])
        self.assertEqual(self.made, [])
        self.api.make(LINK, "", True)
        self.assertEqual(self.made[0][self.made[0].index("--title") + 1], "Old card")

    def test_a_dropped_video_that_has_a_short_asks_first(self):
        # Round 1 finding: dropping the same video again replaced its short without asking.
        video = os.path.join(self.tmp.name, "moment.mp4")
        open(video, "wb").close()
        with open(os.path.join(self.out, "moment short.mp4"), "wb") as f:
            f.write(b"video")
        with open(os.path.join(self.out, "moment short.txt"), "w", encoding="utf-8") as f:
            f.write(f"Title: Keep me\nSource file: {video}\n")
        self.stub(shorts, probe=lambda p: (1920, 1080, 30.0))
        self.api.add_files([video])
        self.assertEqual(self.made, [])
        (ask_id, ask), = app._asks.items()
        self.assertIn("Keep me", ask["text"])
        self.api.answer_ask(ask_id, True)
        self.assertEqual(self.made[0][self.made[0].index("--title") + 1], "Keep me")
        self.assertEqual(app._asks, {})

    def test_one_question_per_video_and_no_second_remake(self):
        # Round 2 finding: the same file dropped twice stacked two questions that could both be answered.
        video = os.path.join(self.tmp.name, "moment.mp4")
        open(video, "wb").close()
        with open(os.path.join(self.out, "moment short.mp4"), "wb") as f:
            f.write(b"video")
        with open(os.path.join(self.out, "moment short.txt"), "w", encoding="utf-8") as f:
            f.write(f"Title: none yet.\nSource file: {video}\nTrimmed: off (the whole clip is kept).\n")
        self.stub(shorts, probe=lambda p: (1920, 1080, 30.0))
        self.api.add_files([video])
        self.api.add_files([video])
        (ask_id, ask), = app._asks.items()
        app._jobs["running"] = {"state": "running", "key": ask["key"]}
        self.assertFalse(self.api.answer_ask(ask_id, True)["ok"])
        self.assertEqual(self.made, [])
        del app._jobs["running"]
        self.api.add_files([video])
        (ask_id, ask), = app._asks.items()
        self.api.answer_ask(ask_id, True)
        self.assertIn("--no-trim", self.made[0])  # the put-back trim stays put back

    def test_a_long_video_that_cannot_be_sent_is_listed_as_a_failure(self):
        video = os.path.join(self.tmp.name, "stream.mp4")
        open(video, "wb").close()
        self.stub(app, WEBHOOK_SERVICE="clips-test-no-such-entry")
        self.stub(shorts, probe=lambda p: (1920, 1080, 1200.0))
        self.api.add_files([video])
        job, = app._jobs.values()
        self.assertEqual(job["state"], "failed")
        self.assertIn("wasn't sent", job["line"])
        drop = app.load_drops()[0]
        self.api.forget_drop(drop["id"])
        self.assertEqual(app.load_drops()[0]["status"], "not sending")
        self.api.forget_drop(drop["id"], True)
        self.assertEqual(app.load_drops()[0]["status"], drop["status"])

    def test_the_title_box_goes_with_a_dropped_video(self):
        video = os.path.join(self.tmp.name, "new.mp4")
        open(video, "wb").close()
        self.stub(shorts, probe=lambda p: (1920, 1080, 30.0))
        self.api.add_files([video], "Boxed title")
        self.assertIn("Boxed title", self.made[0])

    def test_what_cannot_be_added_stays_listed(self):
        self.api.add_files([os.path.join(self.tmp.name, "notes.txt")])
        job, = app._jobs.values()
        self.assertEqual((job["state"], job["line"]), ("failed", "Not added: not a video file."))


class Shown(Window):
    def test_the_activity_list_has_no_links_or_folders(self):
        lines = app.plain_log([
            "2026-11-28 18:00:01  making one: https://clips.twitch.tv/Abc-123",
            "2026-11-28 18:00:20    cam: no face found",
            "2026-11-28 18:00:40    ready: C:\\Users\\x\\Videos\\shorts to post\\My short.mp4",
            "2026-11-28 18:01:00  watcher switched on in the app",
            "Traceback (most recent call last):",
        ])
        self.assertEqual(len(lines), 2)  # the finished line replaces the started one
        self.assertTrue(lines[0].endswith("Finished: My short"))
        self.assertFalse(any("http" in line or "Users" in line for line in lines))

    def test_a_game_that_is_not_known_is_left_out(self):
        self.short("one", LINK)
        with open(os.path.join(self.out, "one.txt"), encoding="utf-8") as f:
            text = f.read().replace("Game: GTA VI", "Game: not known")
        with open(os.path.join(self.out, "one.txt"), "w", encoding="utf-8") as f:
            f.write(text)
        self.assertEqual(self.api.state()["items"][0]["info"]["game"], "")

    def test_one_short_per_clip_and_a_remake_keeps_its_place(self):
        old = self.short("old", LINK)
        os.utime(old, (time.time() - 100, time.time() - 100))
        self.short("new", LINK)
        self.short("later clip", "https://clips.twitch.tv/Zzz-999")
        items = self.api.state()["items"]
        self.assertEqual(sorted(i["name"] for i in items), ["later clip.mp4", "new.mp4"])
        before = [i["key"] for i in items]
        os.utime(os.path.join(self.out, "new.mp4"))
        self.assertEqual([i["key"] for i in self.api.state()["items"]], before)


class Words(Window):
    def test_the_replace_question_names_the_short(self):
        self.short("one", LINK)
        self.assertIn("\u201chello\u201d", self.api.make(LINK, "")["confirm"])

    def test_a_failure_never_shows_program_text(self):
        self.assertEqual(app.why_failed("RuntimeError: Twitch has no clip at that link"), "Twitch has no clip at that link")
        for line in ("KeyError: 'data'", "OSError: [Errno 13] Permission denied: 'C:\\x'", "urlopen error [Errno 11001] getaddrinfo failed",
                     "ERROR: [twitch:clips] Abc: Unable to download JSON metadata: https://gql.twitch.tv/gql"):
            said = app.why_failed(line)
            self.assertNotRegex(said, r"Errno|http|C:|\[|'data'")

    def test_the_same_words_do_not_remake_the_short(self):
        self.short("one", LINK, title="Same")
        self.assertFalse(self.api.retitle("one.mp4", "Same")["ok"])
        self.assertEqual(self.made, [])

    def test_trimming_again_drops_the_keep_everything_mark(self):
        self.short("one", LINK)
        with open(os.path.join(self.out, "one.txt"), "a", encoding="utf-8") as f:
            f.write("Trimmed: off (the whole clip is kept).\n")
        self.api.retrim("one.mp4")
        self.assertNotIn("--no-trim", self.made[0])


class Backup(Window):
    def test_the_daily_copy_leaves_out_the_list_pictures(self):
        import zipfile
        import backup
        state = os.path.join(self.tmp.name, "state-to-zip")
        for name in ("scores.json", os.path.join("thumbs", "a.jpg")):
            os.makedirs(os.path.dirname(os.path.join(state, name)), exist_ok=True)
            with open(os.path.join(state, name), "w") as f:
                f.write("x")
        out = os.path.join(self.tmp.name, "state.zip")
        backup.zip_state(state, out)
        with zipfile.ZipFile(out) as z:
            self.assertEqual(z.namelist(), ["scores.json"])


class TrialRuns(Window):
    def test_a_trial_folder_never_reads_or_writes_the_real_scores_watcher_or_t3(self):
        self.stub(app, TRIAL=False)
        with open(app.OLD_SCORES, "w", encoding="utf-8") as f:
            json.dump({"real": {"scores": {"Hook": 9}}}, f)
        trial = os.path.join(self.tmp.name, "trial")
        os.makedirs(trial)
        app.use_folder(trial)
        self.assertEqual(app.load_scores(), {})
        self.assertEqual(os.path.dirname(app.SCORES), trial)
        self.assertEqual(os.path.dirname(app.DROPS), trial)
        self.assertFalse(app.Api().set_watcher(True)["ok"])
        self.assertFalse(app.Api().check_now()["ok"])


if __name__ == "__main__":
    unittest.main()
