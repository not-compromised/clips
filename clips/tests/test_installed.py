"""Tests for the installed Clips: moving over from the copy tools/release-clips.ps1 kept, and updates
that never land while something is being made. No internet, no window."""
import html
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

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

    def test_the_installed_backup_still_copies_on_the_day_it_moves_over(self):
        import backup
        today = time.strftime("%Y-%m-%d")
        write(os.path.join(self.old, "state", "backup.log"), f"{today} 02:00:00  BACKED UP  77 files\n")
        self.bring()
        with mock.patch.object(backup, "LOG", os.path.join(self.data, "state", "backup.log")):
            self.assertFalse(backup.done_today(today))

    def test_it_happens_once(self):
        self.bring()
        os.remove(os.path.join(self.data, "state", "seen.json"))
        self.assertEqual(self.bring(), [])
        self.assertFalse(os.path.exists(os.path.join(self.data, "state", "seen.json")))

    def test_a_save_made_while_the_old_copy_is_being_copied_is_kept(self):
        newer = json.dumps({"Abc-123": {"note": "judged while copying"}})
        real_copy = shutil.copy2

        def copy_while_the_window_saves(src, dst):
            if src.endswith("scores.json"):
                write(os.path.join(self.data, "state", "scores.json"), newer)
            return real_copy(src, dst)

        shutil.copy2 = copy_while_the_window_saves
        try:
            self.bring()
        finally:
            shutil.copy2 = real_copy
        self.assertEqual(read(os.path.join(self.data, "state", "scores.json")), newer)
        self.assertEqual([n for n in os.listdir(os.path.join(self.data, "state")) if n.endswith(".copying")], [])

    def test_an_old_copy_with_nothing_to_bring_starts_cleanly(self):
        shutil.rmtree(self.old)
        os.makedirs(self.old)
        self.assertEqual(self.bring(), [])
        self.assertEqual(self.bring(), [])

    def test_a_pc_that_never_had_the_old_copy_starts_empty(self):
        self.assertEqual(shorts.bring_in_old_copy(os.path.join(self.tmp.name, "nowhere"), self.data), [])
        self.assertFalse(os.path.exists(self.data))


def claimed():
    """What another process would see: whether updating.lock is held."""
    f = updates._lock_file()
    if updates._try_lock(f):
        updates._unlock(f)
        return False
    f.close()
    return True


class AnotherProcessClaims:
    def __enter__(self):
        self.f = updates._lock_file()
        assert updates._try_lock(self.f)
        return self

    def __exit__(self, *exc):
        if not self.f.closed:
            updates._unlock(self.f)


class LetsGoFirst:
    def tearDown(self):
        updates._let_go()
        super().tearDown()


class Updating(LetsGoFirst, Window):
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

        self.stub(updates, _ready={"manager": Manager(), "update": "1.0.1 package", "version": "1.0.1"},
                  _others=lambda: [], _updater_running=lambda: False)
        self.stub(app.shorts, checking=lambda: False)
        self.api._window = Win()

    def test_running_version_is_separate_from_the_waiting_download(self):
        self.stub(shorts, INSTALLED=True)
        self.stub(updates, current=lambda: "1.0.0")
        api = app.Api()
        self.assertEqual(api.state()["installedVersion"], "1.0.0")
        self.assertEqual(api.state()["update"], "1.0.1")

    def test_the_window_says_which_update_is_ready(self):
        self.assertEqual(self.api.state()["update"], "1.0.1")

    def test_restart_now_hands_the_update_over_closes_the_window_and_holds_new_commands(self):
        self.assertTrue(self.api.restart_to_update()["ok"])
        self.assertEqual(self.handed, [("1.0.1 package", True, True)])
        self.assertEqual(self.closed, [True])
        self.assertTrue(claimed())

    def test_no_update_while_a_short_is_being_made(self):
        app._jobs["1"] = {"label": "Make", "state": "running", "line": "", "key": "Abc-123", "step": 0, "started": 0}
        r = self.api.restart_to_update()
        self.assertFalse(r["ok"])
        self.assertIn("being made", r["error"])
        self.assertEqual((self.handed, self.closed), ([], []))

    def test_no_update_while_a_make_started_elsewhere_runs(self):
        self.stub(updates, _others=lambda: [["clips-cli.exe", "4242"]])
        self.assertFalse(self.api.restart_to_update()["ok"])
        self.assertEqual((self.handed, self.closed), ([], []))
        self.assertFalse(claimed())

    def test_no_update_while_twitch_is_being_checked(self):
        self.stub(app.shorts, checking=lambda: True)
        self.assertFalse(self.api.restart_to_update()["ok"])
        self.assertEqual(self.handed, [])

    def test_an_updater_that_wont_take_it_lets_go_and_can_be_tried_again(self):
        fails = [RuntimeError("package missing")]

        class Flaky:
            def wait_exit_then_apply_updates(m, update, silent=False, restart=True):
                if fails:
                    raise fails.pop()
                self.handed.append((update, silent, restart))

        updates._ready["manager"] = Flaky()
        r = self.api.restart_to_update()
        self.assertFalse(r["ok"])
        self.assertIn("couldn't start", r["error"])
        self.assertFalse(claimed())
        self.assertTrue(self.api.restart_to_update()["ok"])
        self.assertEqual(self.handed, [("1.0.1 package", True, True)])

    def test_when_windows_wont_list_processes_nothing_is_updated(self):
        class Refused:
            returncode = 1
            stdout = ""

        self.stub(updates, _others=self.saved[(updates, "_others")])
        self.stub(updates.subprocess, run=lambda *a, **k: Refused)
        self.assertFalse(self.api.restart_to_update()["ok"])
        self.assertEqual(self.handed, [])

    def test_an_update_is_handed_over_once(self):
        self.assertEqual(updates.apply(), "handed")
        self.assertEqual(updates.apply(), "none")
        self.assertEqual(self.handed, [("1.0.1 package", True, True)])


class OpeningWithAnUpdateWaiting(LetsGoFirst, Window):
    def setUp(self):
        super().setUp()
        self.applied = []

        class Pending:
            Version = "1.0.2"

        class Manager:
            def get_update_pending_restart(m):
                return Pending

            def apply_updates_and_restart(m, update):
                self.applied.append(update.Version)

        self.stub(shorts, INSTALLED=True, checking=lambda: False)
        self.stub(updates, _manager=Manager, _others=lambda: [], _updater_running=lambda: False)

    def test_the_update_goes_in_before_the_window_opens(self):
        updates.apply_waiting()
        self.assertEqual(self.applied, ["1.0.2"])

    def test_not_while_anything_else_of_clips_runs(self):
        self.stub(updates, _others=lambda: [["Clips.exe", "4242"]])
        updates.apply_waiting()
        self.assertEqual(self.applied, [])
        self.assertFalse(claimed())

    def test_not_while_twitch_is_being_checked(self):
        self.stub(shorts, checking=lambda: True)
        updates.apply_waiting()
        self.assertEqual(self.applied, [])

    def test_a_second_window_leaves_an_update_another_one_is_putting_in(self):
        with AnotherProcessClaims():
            self.assertTrue(updates.updating())
            updates.apply_waiting()
            self.assertEqual(self.applied, [])
        self.assertFalse(updates.updating())

    def test_nothing_starts_however_long_the_updater_takes(self):
        self.stub(updates, _updater_running=lambda: True)
        self.assertTrue(updates.updating())
        updates.apply_waiting()
        self.assertEqual(self.applied, [])

    def test_a_claimer_that_backs_off_lets_go(self):
        self.stub(updates, _others=lambda: [["clips-cli.exe", "4242"]])
        updates.apply_waiting()
        self.assertFalse(claimed())
        self.stub(updates, _others=lambda: [])
        updates.apply_waiting()
        self.assertEqual(self.applied, ["1.0.2"])

    def test_a_process_list_that_breaks_lets_go_of_the_claim(self):
        def broken():
            raise OSError("tasklist would not start")

        self.stub(updates, _others=broken)
        updates.apply_waiting()
        self.assertEqual(self.applied, [])
        self.assertFalse(claimed())

    def test_two_starts_looking_at_once_dont_see_an_update(self):
        with AnotherProcessClaims() as other:
            import threading
            threading.Timer(0.3, lambda: updates._unlock(other.f)).start()
            self.assertFalse(updates.updating())

    def test_not_again_when_velopack_just_opened_it_after_a_swap(self):
        updates.apply_waiting(restarted=True)
        self.assertEqual(self.applied, [])


class StartingDuringAnUpdate(Window):
    def setUp(self):
        super().setUp()
        import launch
        self.launch = launch
        self.opened = []

        class FakeApp:
            def set_auto_apply_on_startup(a, v):
                return a

            def on_restarted(a, callback):
                return a

            def on_before_uninstall_fast_callback(a, callback):
                return a

            def run(a):
                pass

        self.velopack = sys.modules.get("velopack")
        sys.modules["velopack"] = type(sys)("velopack")
        sys.modules["velopack"].App = FakeApp
        self.argv = sys.argv
        self.stub(updates, updating=lambda: True, apply_waiting=lambda restarted=False: None)
        self.stub(shorts, bring_in_old_copy=lambda: [], main=lambda: self.opened.append("command"))
        self.stub(app, main=lambda: self.opened.append("window"))

    def tearDown(self):
        sys.argv = self.argv
        if self.velopack is None:
            sys.modules.pop("velopack", None)
        else:
            sys.modules["velopack"] = self.velopack
        super().tearDown()

    def test_a_window_opened_during_an_update_steps_aside(self):
        sys.argv = ["Clips.exe"]
        self.launch.main()
        self.assertEqual(self.opened, [])

    def test_a_command_started_during_an_update_says_so_and_does_nothing(self):
        sys.argv = ["clips-cli.exe", "make", "clip.mp4"]
        with self.assertRaises(SystemExit) as stopped:
            self.launch.main()
        self.assertEqual(stopped.exception.code, 75)
        self.assertEqual(self.opened, [])

    def test_the_window_velopack_opens_after_the_swap_opens_while_its_updater_is_finishing(self):
        class Restarting(sys.modules["velopack"].App):
            def on_restarted(a, callback):
                callback("0.1.1")
                return a

        sys.modules["velopack"].App = Restarting
        sys.argv = ["Clips.exe"]
        self.launch.main()
        self.assertEqual(self.opened, ["window"])

    def test_the_backup_command_runs_the_daily_backup(self):
        import backup
        self.stub(updates, updating=lambda: False)
        self.stub(backup, main=lambda argv: self.opened.append(["backup", *argv]) or 0)
        sys.argv = ["Clips.exe", "backup", "--again"]
        with self.assertRaises(SystemExit) as ended:
            self.launch.main()
        self.assertEqual((ended.exception.code, self.opened), (0, [["backup", "--again"]]))

    def test_with_no_update_going_in_both_start(self):
        self.stub(updates, updating=lambda: False)
        sys.argv = ["Clips.exe"]
        self.launch.main()
        sys.argv = ["clips-cli.exe", "make", "clip.mp4"]
        self.launch.main()
        self.assertEqual(self.opened, ["window", "command"])


def task_runs(program, action='<Arguments>"C:\\old\\shorts.py" watch</Arguments>'):
    class Task:
        returncode = 0
        stderr = ""
        stdout = (f'<?xml version="1.0" encoding="UTF-16"?><Task><Settings><Enabled>false</Enabled></Settings>'
                  f'<Actions Context="Author"><Exec><Command>"{program}"</Command>{action}</Exec></Actions></Task>')
    return Task


class NoTask:
    returncode = 1
    stdout = stderr = ""


class Watcher(Window):
    def schtasks(self, program, backup=None):
        ran = []

        def run(args):
            ran.append(args)
            if args[1] != "/query":
                return task_runs("")
            runs = program if args[3] == app.TASK else backup
            return task_runs(runs) if runs else NoTask

        self.stub(app, _run=run)
        return ran

    def test_the_watcher_made_for_the_old_copy_runs_the_installed_one_and_stays_off(self):
        ran = self.schtasks(r"C:\old\pythonw.exe")
        app.tasks_run_this_copy()
        path = os.path.join(app.shorts.STATE, app.TASK + ".xml")
        self.assertEqual([a for a in ran if a[1] != "/query"], [["schtasks", "/create", "/tn", app.TASK, "/xml", path, "/f"]])
        with open(path, encoding="utf-16") as f:
            made = f.read()
        self.assertIn("<Enabled>false</Enabled>", made)
        self.assertEqual(app.task_program(app.TASK, made), os.path.normcase(app.WATCH_EXE))
        self.assertEqual(made.count("<Arguments>"), 1)
        self.assertNotIn("C:\\old", made)

    def test_a_watcher_switched_meanwhile_is_left_for_the_next_start(self):
        ran = self.schtasks(r"C:\old\pythonw.exe")
        answers = [task_runs(r"C:\old\pythonw.exe"), task_runs(r"C:\old\pythonw.exe")]
        answers[1].stdout = answers[1].stdout.replace("<Enabled>false</Enabled>", "<Enabled>true</Enabled>")
        self.stub(app, _run=lambda args: ran.append(args) or (
            (answers.pop(0) if answers else task_runs("")) if args[3] == app.TASK else NoTask))
        app.tasks_run_this_copy()
        self.assertEqual([a[1] for a in ran], ["/query", "/query", "/query"])

    def test_a_watcher_already_running_this_copy_is_left_alone(self):
        ran = self.schtasks(app.WATCH_EXE)
        app.tasks_run_this_copy()
        self.assertEqual([a[1] for a in ran], ["/query", "/query"])

    def test_no_watcher_task_means_nothing_to_point(self):
        ran = self.schtasks(None)
        app.tasks_run_this_copy()
        app.tasks_leave_with_this_copy()
        self.assertEqual([a[1] for a in ran], ["/query"] * 4)

    def test_uninstalling_removes_a_watcher_that_runs_this_copy(self):
        ran = self.schtasks(app.WATCH_EXE)
        app.tasks_leave_with_this_copy()
        self.assertEqual([a for a in ran if a[1] != "/query"], [["schtasks", "/delete", "/tn", app.TASK, "/f"]])

    def test_a_watcher_in_a_folder_with_an_ampersand_is_recognised(self):
        self.stub(app, WATCH_EXE=r"C:\Users\Tom & Kyle\AppData\Local\Clips\current\Clips.exe")
        ran = self.schtasks(r"C:\Users\Tom &amp; Kyle\AppData\Local\Clips\current\Clips.exe")
        app.tasks_leave_with_this_copy()
        self.assertEqual([a for a in ran if a[1] != "/query"], [["schtasks", "/delete", "/tn", app.TASK, "/f"]])

    def test_uninstalling_leaves_a_watcher_that_runs_another_copy(self):
        ran = self.schtasks(r"C:\old\pythonw.exe")
        app.tasks_leave_with_this_copy()
        self.assertEqual([a[1] for a in ran], ["/query", "/query"])

    def test_the_daily_backup_made_for_the_old_copy_runs_the_installed_one(self):
        ran = []
        old = task_runs(r"C:\old\.venv\Scripts\pythonw.exe",
                        '<Arguments>"C:\\old\\backup.py"</Arguments><WorkingDirectory>C:\\old</WorkingDirectory>')
        self.stub(app, _run=lambda args: ran.append(args) or (
            (old if args[3] == app.BACKUP_TASK else NoTask) if args[1] == "/query" else task_runs("")))
        app.tasks_run_this_copy()
        path = os.path.join(app.shorts.STATE, app.BACKUP_TASK + ".xml")
        self.assertEqual([a for a in ran if a[1] != "/query"],
                         [["schtasks", "/create", "/tn", app.BACKUP_TASK, "/xml", path, "/f"]])
        with open(path, encoding="utf-16") as f:
            made = f.read()
        self.assertIn(f"<Exec><Command>{html.escape(app.WATCH_EXE)}</Command><Arguments>{html.escape(app.BACKUP_ARGS)}</Arguments></Exec>", made)
        self.assertIn("<Enabled>false</Enabled>", made)
        self.assertNotIn("C:\\old", made)

    def test_uninstalling_removes_a_daily_backup_that_runs_this_copy(self):
        ran = self.schtasks(None, backup=app.WATCH_EXE)
        app.tasks_leave_with_this_copy()
        self.assertEqual([a for a in ran if a[1] != "/query"], [["schtasks", "/delete", "/tn", app.BACKUP_TASK, "/f"]])


class TheUpdater(unittest.TestCase):
    def test_a_download_rebuilding_an_update_is_not_an_update_going_in(self):
        root = r'"C:\Users\Kyle\AppData\Local\Clips\Update.exe"'
        self.assertEqual(updates.velopack_verb(root + r' patch --old C:\p\Clips-0.1.0-full.nupkg --output x'), "patch")
        self.assertEqual(updates.velopack_verb(root + " apply --waitPid 4242 --restart"), "apply")
        self.assertEqual(updates.velopack_verb(None), "")  # Windows wouldn't say: not taken for a download

    @unittest.skipUnless(os.name == "nt", "reads a Windows process's command line")
    def test_a_process_command_line_is_read_from_windows(self):
        import ctypes
        h = ctypes.windll.kernel32.OpenProcess(0x1000, False, os.getpid())
        try:
            line = updates._command_line(h)
        finally:
            ctypes.windll.kernel32.CloseHandle(h)
        self.assertIn(os.path.basename(sys.executable).lower(), line.lower())


class TheDailyBackup(unittest.TestCase):
    def test_the_installed_backup_copies_the_installed_data(self):
        with tempfile.TemporaryDirectory() as local:
            code = ("import sys; sys.frozen = True; sys.path.insert(0, sys.argv[1]); import backup; "
                    "print(backup.STATE); print(backup.LOG)")
            out = subprocess.run([sys.executable, "-I", "-c", code, HERE], capture_output=True, text=True,
                                 env={**os.environ, "LOCALAPPDATA": local}, check=True).stdout.split("\n")
        self.assertEqual(out[0], os.path.join(local, "Clips data", "state"))
        self.assertEqual(out[1], os.path.join(local, "Clips data", "state", "backup.log"))


if __name__ == "__main__":
    unittest.main()
