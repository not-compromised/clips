"""Tests for the clip program's logic. No internet, no FFmpeg, no speech model, no window.

Run from the stream folder:  clips\\.venv\\Scripts\\python.exe -m unittest discover -s clips/tests
Every bug a review or the person finds gets a test here that fails without the fix.
"""
import datetime as dt
import json
import os
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import numpy as np  # noqa: E402

import app  # noqa: E402
import shorts  # noqa: E402
import videos  # noqa: E402
import videotab  # noqa: E402


class Folder(unittest.TestCase):
    """Each test gets its own folders for shorts and state, so nothing real is read or written."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = self.tmp.name
        self.out = os.path.join(root, "shorts to post")
        os.makedirs(self.out)
        self.saved = {}
        state = os.path.join(root, "state")
        for mod, name, value in [
            (shorts, "OUT_DIR", self.out), (shorts, "STATE", state), (shorts, "WORK", os.path.join(root, "work")),
            (shorts, "SEEN", os.path.join(state, "seen.json")), (shorts, "LOG", os.path.join(state, "log.txt")),
            (shorts, "LOCK", os.path.join(state, "running.lock")),
            (app, "SCORES", os.path.join(state, "scores.json")), (app, "OLD_SCORES", os.path.join(root, "old-scores.json")),
            (app, "NO_WINDOW", app.NO_WINDOW if os.name == "nt" else 0),
            # app.use_folder sets these, and a test of it left them for every test after it.
            (videos, "FOLDER", None), (videos, "RECORDS", None), (videotab, "JUDGING", None),
        ]:
            self.saved[(mod, name)] = getattr(mod, name)
            setattr(mod, name, value)

    def tearDown(self):
        for (mod, name), value in self.saved.items():
            setattr(mod, name, value)
        self.tmp.cleanup()

    def short(self, name, url, title=""):
        path = os.path.join(self.out, name + ".mp4")
        with open(path, "wb") as f:
            f.write(b"video")
        with open(os.path.join(self.out, name + ".txt"), "w", encoding="utf-8") as f:
            f.write(f"Title: {title or 'none yet. No title card.'}\nGame: GTA VI\nTwitch clip: {url}\n"
                    "Clipped by: someone on 2026-11-28\nSaid in it: hello\n")
        return path


class ClipLinks(unittest.TestCase):
    def test_the_three_kinds_of_clip_link(self):
        for link in ("https://www.twitch.tv/inviserlive/clip/TallBigDad-x62Tw91pnk",
                     "twitch.tv/inviserlive/clip/TallBigDad-x62Tw91pnk",
                     "https://m.twitch.tv/clip/TallBigDad-x62Tw91pnk",
                     "https://clips.twitch.tv/TallBigDad-x62Tw91pnk",
                     "  https://clips.twitch.tv/TallBigDad-x62Tw91pnk?tt_medium=x  "):
            self.assertEqual(shorts.clip_slug(link), "TallBigDad-x62Tw91pnk", link)

    def test_a_channel_or_stream_link_is_not_a_clip(self):
        # Review finding: a channel link pasted while live could have recorded the whole stream.
        for link in ("https://www.twitch.tv/inviserlive", "https://www.twitch.tv/inviserlive/videos",
                     "https://clips.twitch.tv/embed?clip=x", "", None, "hello"):
            self.assertIsNone(shorts.clip_slug(link), link)


class Captions(unittest.TestCase):
    def test_swears_are_starred_the_way_he_does_it(self):
        self.assertEqual(shorts.censor("fuck"), "f**k")
        self.assertEqual(shorts.censor("Shit"), "S**t")
        self.assertEqual(shorts.censor("bitch"), "b***h")
        self.assertEqual(shorts.censor("hello"), "hello")

    def test_captions_come_three_words_at_most_and_split_at_a_pause_or_a_sentence_end(self):
        words = [{"start": i * 0.2, "end": i * 0.2 + 0.15, "raw": w}
                 for i, w in enumerate(["we", "are", "so", "back.", "Go", "go"])]
        words.append({"start": 5.0, "end": 5.2, "raw": "now"})
        chunks = shorts.chunk_words(words)
        self.assertTrue(all(len(c) <= 3 for c in chunks))
        self.assertEqual([w["text"] for w in chunks[0]], ["WE", "ARE", "SO"])
        self.assertEqual(chunks[1][0]["text"], "BACK")
        self.assertEqual(chunks[-1][0]["text"], "NOW")

    def test_a_title_never_loses_a_word_and_fits_in_three_lines(self):
        for title in ("He didn't warn us", "the longest title anyone ever typed into this little box yes"):
            lines = shorts.wrap_title(title)
            self.assertLessEqual(len(lines), 3)
            self.assertEqual(" ".join(lines).split(), title.upper().split())

    def test_subtitle_times(self):
        self.assertEqual(shorts.ass_time(0), "0:00:00.00")
        self.assertEqual(shorts.ass_time(61.256), "0:01:01.26")
        self.assertEqual(shorts.ass_time(-1), "0:00:00.00")

    def test_a_title_card_only_when_there_is_a_title(self):
        words = [{"start": 0.5, "end": 0.9, "raw": "yo"}]
        with_title = shorts.build_ass(words, 10.0, "Big jump")
        without = shorts.build_ass(words, 10.0, None)
        self.assertIn(",Title,", with_title)
        self.assertNotIn(",Title,", without)
        self.assertIn("TWITCH.TV/INVISERLIVE", without)


class Names(unittest.TestCase):
    def test_file_names_lose_what_windows_refuses(self):
        self.assertEqual(shorts.safe_name('He said: "no?" / ok.'), "He said no  ok")
        self.assertEqual(shorts.safe_name("..."), "short")

    def test_a_taken_name_gets_a_number(self):
        with tempfile.TemporaryDirectory() as d:
            open(os.path.join(d, "a.mp4"), "w").close()
            self.assertEqual(os.path.basename(shorts.unique_path(d, "a", ".mp4")), "a (2).mp4")

    def test_a_clip_named_after_the_stream_gets_no_title_card(self):
        titles = {"GTA VI - heists - chatting with viewers": 5, "HE DIDNT WARN US": 1}
        stream = "GTA VI - heists - chatting with viewers"
        self.assertFalse(shorts.clip_is_named(stream, titles, stream))
        self.assertTrue(shorts.clip_is_named("HE DIDNT WARN US", titles, stream))
        self.assertFalse(shorts.clip_is_named("", titles, stream))


class Trimming(unittest.TestCase):
    def test_a_quiet_start_is_trimmed_but_the_moment_is_kept(self):
        duration = 30.0
        audio = np.zeros(int(16000 * duration), np.float32)
        audio[16000 * 12:16000 * 13] = 0.8  # a loud moment at 12 s
        words = [{"start": 12.0, "end": 20.0, "raw": "go"}]
        start, end = shorts.plan_trim(audio, words, [], duration)
        self.assertGreater(start, 0)
        self.assertLessEqual(start, 12.0 - shorts.TRIM_LEAD + 0.01)
        self.assertGreaterEqual(end - start, shorts.MIN_LEFT)

    def test_nothing_happening_cuts_nothing(self):
        duration = 20.0
        start, end = shorts.plan_trim(np.zeros(int(16000 * duration), np.float32), [], [], duration)
        self.assertEqual((start, end), (0.0, duration))


class ShortsFolder(Folder):
    def test_the_txt_beside_a_short_is_read_back(self):
        path = self.short("GTA VI clip", "https://clips.twitch.tv/Abc-123", "Big jump")
        info = app.read_txt(os.path.splitext(path)[0] + ".txt")
        self.assertEqual(info["title"], "Big jump")
        self.assertEqual(info["url"], "https://clips.twitch.tv/Abc-123")
        self.assertEqual(info["clipped_by"], "someone")
        self.assertEqual(app.short_key("GTA VI clip.mp4", info), "Abc-123")

    def test_no_title_reads_as_empty(self):
        path = self.short("x", "https://clips.twitch.tv/Abc-123")
        self.assertEqual(app.read_txt(os.path.splitext(path)[0] + ".txt")["title"], "")

    def test_a_remake_keeps_the_new_short_and_removes_the_old_one_with_its_txt(self):
        old = self.short("old", "https://clips.twitch.tv/Abc-123")
        other = self.short("other", "https://clips.twitch.tv/Other-9")
        new = self.short("new", "https://clips.twitch.tv/Abc-123", "Big jump")
        note = app.Api._keep_only_new("Abc-123")(new)
        self.assertIsNone(note)
        self.assertFalse(os.path.exists(old))
        self.assertFalse(os.path.exists(os.path.splitext(old)[0] + ".txt"))
        self.assertTrue(os.path.exists(other))

    def test_a_remake_needs_the_new_file_name(self):
        with self.assertRaises(RuntimeError):
            app.Api._keep_only_new("Abc-123")(None)

    def test_the_new_file_name_is_found_even_when_the_title_says_warn(self):
        # Review finding: lines with "warn" in them were thrown away, title and all.
        target = os.path.join(self.out, "He didn't warn us.mp4")
        script = f"print('2026-11-28 17:00:00    ready: ' + {target!r})"
        got = []
        api = app.Api()
        job = api._job("test", [sys.executable, "-c", script], after=lambda ready: got.append(ready))
        for _ in range(100):
            if app._jobs[job]["state"] != "running":
                break
            time.sleep(0.05)
        self.assertEqual(app._jobs[job]["state"], "done")
        self.assertEqual(got, [target])

    def test_scores_are_saved_and_a_card_moves_only_on_finished(self):
        self.short("s", "https://clips.twitch.tv/Abc-123")
        api = app.Api()
        for c in app.CATEGORIES[:-1]:
            api.score("Abc-123", "s.mp4", c, 7, "final")
        self.assertFalse(api.finish("Abc-123", "s.mp4")["ok"])  # Overall is not scored yet
        api.score("Abc-123", "s.mp4", "Overall", 8, "final")
        self.assertTrue(api.finish("Abc-123", "s.mp4")["ok"])
        with open(app.SCORES, encoding="utf-8") as f:
            saved = json.load(f)
        self.assertEqual(saved["Abc-123"]["final_scores"]["Overall"], 8)
        self.assertTrue(saved["Abc-123"]["sent"])


class Scores(Folder):
    def test_scores_kept_in_the_old_place_are_read_until_the_first_save_moves_them(self):
        with open(app.OLD_SCORES, "w", encoding="utf-8") as f:
            json.dump({"Abc-123": {"scores": {"Hook": 9}}}, f)
        self.assertEqual(app.load_scores()["Abc-123"]["scores"]["Hook"], 9)
        app.save_scores(app.load_scores())
        with open(app.SCORES, encoding="utf-8") as f:
            self.assertEqual(json.load(f)["Abc-123"]["scores"]["Hook"], 9)


class ScoresFromAnOldWindow(Folder):
    def test_judging_saved_by_an_old_window_is_brought_in_when_newer(self):
        # Review finding: scores given in a window left open from before a release were lost.
        app.save_scores({"Abc-123": {"scores": {"Hook": 5}, "updated": "2026-11-28T18:40:00"},
                         "Keep-1": {"scores": {"Hook": 7}, "updated": "2026-11-28T19:00:00"}})
        other = os.path.join(self.tmp.name, "old-window-scores.json")
        with open(other, "w", encoding="utf-8") as f:
            json.dump({"Abc-123": {"scores": {"Hook": 10}, "updated": "2026-11-28T18:50:00"},
                       "Keep-1": {"scores": {"Hook": 1}, "updated": "2026-11-28T18:00:00"},
                       "New-2": {"scores": {"Hook": 8}, "updated": "2026-11-28T18:55:00"}}, f)
        self.assertEqual(app.import_scores(other), 2)
        data = app.load_scores()
        self.assertEqual(data["Abc-123"]["scores"]["Hook"], 10)
        self.assertEqual(data["Keep-1"]["scores"]["Hook"], 7)
        self.assertEqual(data["New-2"]["scores"]["Hook"], 8)
        self.assertEqual(app.import_scores(os.path.join(self.tmp.name, "missing.json")), 0)

    def test_judging_and_send_are_each_taken_from_where_they_are_newest(self):
        # Review finding: a later Send there reverted a newer score here, or a newer score lost the Send.
        app.save_scores({"Abc-123": {"scores": {"Hook": 9}, "updated": "2026-11-28T18:50:00"}})
        other = os.path.join(self.tmp.name, "old-window-scores.json")
        with open(other, "w", encoding="utf-8") as f:
            json.dump({"Abc-123": {"scores": {"Hook": 5}, "updated": "2026-11-28T18:40:00",
                                   "sent": "2026-11-28T18:55:00"}}, f)
        app.import_scores(other)
        entry = app.load_scores()["Abc-123"]
        self.assertEqual(entry["scores"]["Hook"], 9)
        self.assertEqual(entry["sent"], "2026-11-28T18:55:00")

    def test_a_send_in_the_old_window_is_brought_in(self):
        # Review finding: Send sets "sent" without touching "updated", so it was missed.
        app.save_scores({"Abc-123": {"scores": {"Hook": 9}, "updated": "2026-11-28T18:40:00"}})
        other = os.path.join(self.tmp.name, "old-window-scores.json")
        with open(other, "w", encoding="utf-8") as f:
            json.dump({"Abc-123": {"scores": {"Hook": 9}, "updated": "2026-11-28T18:40:00",
                                   "sent": "2026-11-28T18:45:00"}}, f)
        self.assertEqual(app.import_scores(other), 1)
        self.assertTrue(app.load_scores()["Abc-123"].get("sent"))


class OldEntries(Folder):
    def test_starting_the_app_keeps_a_send_time_that_is_already_there(self):
        # Review finding: the start-up migration replaced an imported Send time with the judging time.
        scores = {c: 7 for c in app.CATEGORIES}
        app.save_scores({"Abc-123": {"scores": scores, "updated": "2026-11-28T18:50:00", "sent": "2026-11-28T18:55:00"}})
        app.migrate_scores()
        self.assertEqual(app.load_scores()["Abc-123"]["sent"], "2026-11-28T18:55:00")


class Watching(Folder):
    def test_a_clip_made_from_the_box_is_not_made_again_by_the_watcher(self):
        # Review finding: the watcher made a second short of a clip already made by hand.
        made = []
        stubs = {
            "clip_details": lambda slug: {"game": {"name": "GTA VI"}, "curator": {"login": "x"}, "createdAt": "2026-11-28T00:00:00Z"},
            "download": lambda url, slug: os.path.join(self.tmp.name, "src.mp4"),
            "make_short": lambda src, title, info, out_dir, trim=True: made.append(info["url"]) or os.path.join(out_dir, "s.mp4"),
            "is_live": lambda: False,
            "recent_clips": lambda days=7: [{"slug": "Abc-123", "url": "https://clips.twitch.tv/Abc-123", "title": "t", "ts": 1}],
            "last_stream_title": lambda: "",
        }
        saved = {k: getattr(shorts, k) for k in stubs}
        real_remove = os.remove
        try:
            for k, v in stubs.items():
                setattr(shorts, k, v)
            shorts.os.remove = lambda p: None if p.endswith("src.mp4") else real_remove(p)
            shorts.make_one("https://clips.twitch.tv/Abc-123", out_dir=self.out)
            self.assertEqual(shorts.load_seen()["Abc-123"].get("by"), "make")
            shorts.watch_once()
        finally:
            shorts.os.remove = real_remove
            for k, v in saved.items():
                setattr(shorts, k, v)
        self.assertEqual(len(made), 1)

    def test_a_failed_clip_is_tried_again_but_not_forever(self):
        shorts.mark_seen("Abc-123", {"failed": "x", "tries": shorts.MAX_TRIES,
                                     "at": dt.datetime.now().isoformat(timespec="seconds")})
        self.assertEqual(shorts.load_seen()["Abc-123"]["tries"], shorts.MAX_TRIES)


if __name__ == "__main__":
    unittest.main()
