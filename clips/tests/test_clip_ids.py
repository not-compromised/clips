"""Clip IDs: every short has a number such as C-142, shown in the window, to tell an agent which clip
to work on. Asked for 2026-12-15: "ID every single clip so then if I want to make changes with an agent
I can just ID the clip"."""
import json
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import app  # noqa: E402
import shorts  # noqa: E402
from test_clips import Folder  # noqa: E402


class GivingIds(Folder):
    def test_the_oldest_clip_gets_the_lowest_number_and_keeps_it(self):
        self.assertEqual(shorts.give_ids(["old", "new"]), {"old": "C-1", "new": "C-2"})
        self.assertEqual(shorts.give_ids(["old", "new", "newest"]), {"old": "C-1", "new": "C-2", "newest": "C-3"})
        self.assertEqual(shorts.give_ids(["newest"]), {"newest": "C-3"})

    def test_a_number_is_never_given_twice_even_after_its_short_is_gone(self):
        shorts.give_ids(["a", "b"])
        with open(shorts.ids_path(), encoding="utf-8") as f:
            data = json.load(f)
        del data["ids"]["b"]  # its short was deleted and forgotten
        with open(shorts.ids_path(), "w", encoding="utf-8") as f:
            json.dump(data, f)
        self.assertEqual(shorts.give_ids(["a", "c"]), {"a": "C-1", "c": "C-3"})

    def test_an_unreadable_ids_file_is_left_alone_and_nothing_is_renumbered(self):
        os.makedirs(shorts.STATE, exist_ok=True)
        with open(shorts.ids_path(), "w", encoding="utf-8") as f:
            f.write('{"next": 5, "ids": {"a": 1')  # cut off
        self.assertEqual(shorts.give_ids(["a", "b"]), {})
        with open(shorts.ids_path(), encoding="utf-8") as f:
            self.assertEqual(f.read(), '{"next": 5, "ids": {"a": 1')

    def test_the_ways_he_might_type_an_id(self):
        for text in ("C-142", "c-142", "C142", "c 142", "#142", "142", " C-142 "):
            self.assertEqual(shorts.id_number(text), 142, text)
        for text in ("", "C-", "clip 142", "142a", None):
            self.assertIsNone(shorts.id_number(text), text)


class FindingAShortByItsId(Folder):
    def setUp(self):
        super().setUp()
        # The window's state asks Windows for the watcher task; these tests also run on Linux.
        patcher = mock.patch.object(app, "task_state", lambda: {"exists": False, "on": False})
        patcher.start()
        self.addCleanup(patcher.stop)

    def made(self, name, slug, date, version=None, folder=""):
        where = os.path.join(self.out, folder)
        os.makedirs(where, exist_ok=True)
        with open(os.path.join(where, name + ".mp4"), "wb") as f:
            f.write(b"video")
        with open(os.path.join(where, name + ".txt"), "w", encoding="utf-8") as f:
            f.write(f"Title: x\nGame: GTA VI\nTwitch clip: https://clips.twitch.tv/{slug}\n"
                    f"Clipped by: someone on {date}\n" + (f"Version: {version}\n" if version else ""))
        return os.path.join(where, name + ".mp4")

    def test_the_window_shows_each_short_its_id_oldest_clip_first(self):
        self.made("GTA newer", "Newer-2", "2026-12-02")
        self.made("GTA older", "Older-1", "2026-11-20")
        items = {i["key"]: i["id"] for i in app.Api().state()["items"]}
        self.assertEqual(items, {"Older-1": "C-1", "Newer-2": "C-2"})
        self.made("GTA newest", "Newest-3", "2026-12-10")
        items = {i["key"]: i["id"] for i in app.Api().state()["items"]}
        self.assertEqual(items, {"Older-1": "C-1", "Newer-2": "C-2", "Newest-3": "C-3"})

    def test_a_remade_short_keeps_its_id(self):
        self.made("GTA clip", "Clip-1", "2026-11-20")
        self.assertEqual(app.Api().state()["items"][0]["id"], "C-1")
        self.made("GTA clip v2", "Clip-1", "2026-11-20", version="2")
        items = app.Api().state()["items"]
        self.assertEqual([(i["id"], i["version"]) for i in items], [("C-1", 2)])

    def test_an_id_finds_every_version_of_its_short_newest_first(self):
        one = self.made("GTA clip", "Clip-1", "2026-11-20")
        two = self.made("GTA clip v2", "Clip-1", "2026-11-20", version="2")
        lost = self.made("GTA clip v3 B", "Clip-1", "2026-11-20", version="3B", folder=shorts.OTHER_VERSIONS)
        self.made("GTA other", "Other-2", "2026-11-21")
        app.Api().state()
        found = shorts.find_id("c-1")
        self.assertEqual(found["id"], "C-1")
        self.assertEqual(found["url"], "https://clips.twitch.tv/Clip-1")
        self.assertEqual(found["files"], [lost, two, one])
        self.assertIsNone(shorts.find_id("C-9"))
        self.assertIsNone(shorts.find_id("hello"))

    def test_a_short_set_aside_has_an_id_too_in_date_order(self):
        # Review finding: a short already set aside got no ID, and the next number when brought back
        self.made("GTA newer", "Newer-2", "2026-12-02")
        self.made("GTA put away", "Away-1", "2026-10-01", folder=shorts.ASIDE)
        state = app.Api().state()
        self.assertEqual({i["key"]: i["id"] for i in state["items"]}, {"Newer-2": "C-2"})
        self.assertEqual([(a["name"], a["id"]) for a in state["aside"]], [("GTA put away.mp4", "C-1")])
        self.assertEqual(shorts.find_id("C-1")["files"], [os.path.join(self.out, shorts.ASIDE, "GTA put away.mp4")])

    def test_a_held_ids_file_only_waits_for_the_next_look(self):
        # Review finding: the backup reading ids.json as a new short came in made the save fail
        shorts.give_ids(["a"])
        real = os.replace

        def held(src, dst):
            raise PermissionError(32, "The process cannot access the file")
        os.replace = held
        try:
            self.assertEqual(shorts.give_ids(["a", "b"]), {"a": "C-1"})
        finally:
            os.replace = real
        self.assertEqual([n for n in os.listdir(shorts.STATE) if n.endswith(".tmp")], [])
        self.assertEqual(shorts.give_ids(["a", "b"]), {"a": "C-1", "b": "C-2"})

    def test_a_trial_folder_numbers_its_own_shorts(self):
        real = shorts.ids_path()
        trial = os.path.join(self.tmp.name, "trial")
        os.makedirs(trial)
        saved = {n: getattr(app, n) for n in ("SCORES", "OLD_SCORES", "DROPS", "REEDITS", "IDS", "TRIAL")}
        try:
            app.use_folder(trial)
            self.out = trial
            self.made("GTA clip", "Clip-1", "2026-11-20")
            self.assertEqual(app.Api().state()["items"][0]["id"], "C-1")
            self.assertTrue(os.path.exists(os.path.join(trial, "ids.json")))
            self.assertFalse(os.path.exists(real))
            self.assertEqual(shorts.find_id("C-1", trial)["files"], [os.path.join(trial, "GTA clip.mp4")])
        finally:
            for n, v in saved.items():
                setattr(app, n, v)


if __name__ == "__main__":
    unittest.main()
