"""Tests for the installed Clips: moving over from the copy tools/release-clips.ps1 kept, and updates
that never land while something is being made. No internet, no window."""
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import app  # noqa: E402
import shorts  # noqa: E402
import updates  # noqa: E402
from test_window import Window  # noqa: E402


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


class MovingOver(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = os.path.join(self.tmp.name, "apps", "clips")
        self.data = os.path.join(self.tmp.name, "Clips data")
        write(os.path.join(self.old, "state", "scores.json"), json.dumps({"Abc-123": {"note": "cut the intro"}}))
        write(os.path.join(self.old, "state", "seen.json"), json.dumps({"Abc-123": {"made": "one.mp4"}}))
        write(os.path.join(self.old, "state", "running.lock"), "4242")
        write(os.path.join(self.old, "models", "large-v3-turbo", "model.bin"), "weights")

    def tearDown(self):
        self.tmp.cleanup()

    def bring(self):
        return shorts.bring_in_old_copy(self.old, self.data)

    def test_the_first_start_brings_the_judging_and_speech_model_and_leaves_the_old_copy(self):
        self.assertEqual(sorted(self.bring()), [os.path.join("models", "large-v3-turbo", "model.bin"),
                                                os.path.join("state", "scores.json"), os.path.join("state", "seen.json")])
        self.assertIn("cut the intro", read(os.path.join(self.data, "state", "scores.json")))
        self.assertEqual(read(os.path.join(self.data, "models", "large-v3-turbo", "model.bin")), "weights")
        self.assertFalse(os.path.exists(os.path.join(self.data, "state", "running.lock")))
        self.assertIn("cut the intro", read(os.path.join(self.old, "state", "scores.json")))

    def test_a_short_made_before_the_window_first_opened_still_gets_the_judging(self):
        write(os.path.join(self.data, "state", "log.txt"), "made one before the window opened\n")
        self.bring()
        self.assertIn("cut the intro", read(os.path.join(self.data, "state", "scores.json")))
        self.assertIn("Abc-123", read(os.path.join(self.data, "state", "seen.json")))
        self.assertEqual(read(os.path.join(self.data, "state", "log.txt")), "made one before the window opened\n")

    def test_judging_already_in_the_installed_app_is_never_replaced(self):
        write(os.path.join(self.data, "state", "scores.json"), json.dumps({"Abc-123": {"note": "newer"}}))
        self.bring()
        self.assertIn("newer", read(os.path.join(self.data, "state", "scores.json")))

    def test_it_happens_once(self):
        self.bring()
        os.remove(os.path.join(self.data, "state", "seen.json"))
        self.assertEqual(self.bring(), [])
        self.assertFalse(os.path.exists(os.path.join(self.data, "state", "seen.json")))

    def test_a_pc_that_never_had_the_old_copy_starts_empty(self):
        self.assertEqual(shorts.bring_in_old_copy(os.path.join(self.tmp.name, "nowhere"), self.data), [])
        self.assertFalse(os.path.exists(self.data))


class Updating(Window):
    def setUp(self):
        super().setUp()
        self.handed = []
        self.closed = []

        class Manager:
            def wait_exit_then_apply_updates(m, update, silent=False, restart=True):
                self.handed.append((update, silent, restart))

        class Win:
            def destroy(w):
                self.closed.append(True)

        self.stub(updates, _ready={"manager": Manager(), "update": "1.0.1 package", "version": "1.0.1"})
        self.stub(app.shorts, checking=lambda: False)
        self.api._window = Win()

    def test_the_window_says_which_update_is_ready(self):
        self.assertEqual(self.api.state()["update"], "1.0.1")

    def test_restart_now_hands_the_update_over_and_closes_the_window(self):
        self.assertTrue(self.api.restart_to_update()["ok"])
        self.assertEqual(self.handed, [("1.0.1 package", True, True)])
        self.assertEqual(self.closed, [True])

    def test_no_update_while_a_short_is_being_made(self):
        app._jobs["1"] = {"label": "Make", "state": "running", "line": "", "key": "Abc-123", "step": 0, "started": 0}
        r = self.api.restart_to_update()
        self.assertFalse(r["ok"])
        self.assertIn("being made", r["error"])
        self.assertEqual((self.handed, self.closed), ([], []))

    def test_no_update_while_twitch_is_being_checked(self):
        self.stub(app.shorts, checking=lambda: True)
        self.assertFalse(self.api.restart_to_update()["ok"])
        self.assertEqual(self.handed, [])

    def test_an_update_is_handed_over_once(self):
        self.assertTrue(updates.apply())
        self.assertFalse(updates.apply())
        self.assertEqual(self.handed, [("1.0.1 package", True, True)])


class OpeningWithAnUpdateWaiting(unittest.TestCase):
    def setUp(self):
        self.applied = []
        self.saved = {(shorts, "INSTALLED"): shorts.INSTALLED, (shorts, "checking"): shorts.checking,
                      (shorts, "log"): shorts.log, (updates, "_manager"): updates._manager,
                      (updates, "_making"): updates._making}

        class Pending:
            Version = "1.0.2"

        class Manager:
            def get_update_pending_restart(m):
                return Pending

            def apply_updates_and_restart(m, update):
                self.applied.append(update.Version)

        shorts.INSTALLED = True
        shorts.checking = lambda: False
        shorts.log = lambda line: None
        updates._manager = Manager
        updates._making = lambda: False

    def tearDown(self):
        for (target, name), value in self.saved.items():
            setattr(target, name, value)

    def test_the_update_goes_in_before_the_window_opens(self):
        updates.apply_waiting()
        self.assertEqual(self.applied, ["1.0.2"])

    def test_not_while_a_short_is_being_made(self):
        updates._making = lambda: True
        updates.apply_waiting()
        self.assertEqual(self.applied, [])

    def test_not_while_twitch_is_being_checked(self):
        shorts.checking = lambda: True
        updates.apply_waiting()
        self.assertEqual(self.applied, [])


class Watcher(Window):
    def test_the_watcher_made_for_the_old_copy_runs_the_installed_one(self):
        ran = []
        self.stub(app, task_state=lambda: {"exists": True, "on": True, "runs": r'"C:\old\pythonw.exe" "C:\old\shorts.py" watch'},
                  _run=lambda args: ran.append(args))
        app.watcher_runs_this_copy()
        self.assertEqual(ran, [["schtasks", "/change", "/tn", app.TASK, "/tr", app.WATCH_CMD]])

    def test_a_watcher_already_running_this_copy_is_left_alone(self):
        ran = []
        self.stub(app, task_state=lambda: {"exists": True, "on": True, "runs": app.WATCH_CMD}, _run=lambda args: ran.append(args))
        app.watcher_runs_this_copy()
        self.assertEqual(ran, [])


if __name__ == "__main__":
    unittest.main()
