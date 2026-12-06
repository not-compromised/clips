"""Tests for backup.py, the daily copy of the clip app's data to the other PC. No network: the other
PC is a folder here; sftp's batch is carried out on it, and the two PowerShell scripts are stood in
for by what they are written to do."""
import base64
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
import zipfile
from unittest import mock

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import backup  # noqa: E402


class Plan(unittest.TestCase):
    def test_sends_missing_and_changed_files_only(self):
        local = {("shorts to post", "a.mp4"): (10, "A"), ("shorts to post", "b.mp4"): (20, "B"),
                 ("uploaded shorts", "c.mp4"): (30, "C"), ("uploaded shorts", "d.mp4"): (40, "D")}
        remote = {("shorts to post", "a.mp4"): (10, "A"), ("shorts to post", "b.mp4"): (19, "B"),
                  ("uploaded shorts", "d.mp4"): (40, "X"), ("old", "gone.mp4"): (5, "G")}
        self.assertEqual(backup.to_send(local, remote), [("shorts to post", "b.mp4"), ("uploaded shorts", "c.mp4"),
                                                          ("uploaded shorts", "d.mp4")])

    def test_prunes_only_its_own_daily_copies_past_the_newest_kept(self):
        days = [f"2026-11-{d:02d}.zip" for d in range(1, 31)] + ["2026-12-01.zip", "2026-12-02.zip"]
        mine = backup.to_prune(days + ["notes.zip", "2026-11-01 copy.zip"], 30, "2026-12-02.zip")
        self.assertEqual(mine, ["2026-11-02.zip", "2026-11-01.zip"])

    def test_never_prunes_today_even_with_newer_days_there(self):
        future = [f"2027-01-{d:02d}.zip" for d in range(1, 31)]
        mine = backup.to_prune(future + ["2026-11-28.zip"], 30, "2026-11-28.zip")
        self.assertNotIn("2026-11-28.zip", mine)
        self.assertEqual(len(mine), 1)

    def test_a_long_prune_list_still_fits_on_the_command_line(self):
        dest = "D:/" + "/".join(["Backups of the clip app"] * 5)
        names = [f"2025-{m:02d}-{d:02d}.zip" for m in range(1, 13) for d in range(1, 29)]
        script = backup.prune_script(dest, backup.FOLDERS, names)
        self.assertLess(len(backup.command_for(script)), backup.MAX_COMMAND)
        self.assertIn("2025-01-01.zip", script)

    def test_a_short_named_like_the_other_pcs_old_copies_is_left_out(self):
        d = tempfile.mkdtemp()
        os.makedirs(os.path.join(d, "shorts to post"))
        open(os.path.join(d, "shorts to post", "clip.mp4.backup-old"), "w").close()
        self.assertEqual(backup.local_files(d, ["shorts to post"]), {})
        shutil.rmtree(d)

    def test_scripts_fit_on_a_windows_command_line(self):
        for script in [backup.check_script(backup.DEST, backup.FOLDERS),
                       backup.place_script(backup.DEST, backup.FOLDERS, "1234-210000")]:
            command = "powershell -NoProfile -NonInteractive -EncodedCommand " + base64.b64encode(script.encode("utf-16-le")).decode()
            self.assertLess(len(command), backup.MAX_COMMAND)
            self.assertNotIn("shorts to post/", script)  # no file name is ever in a script

    def test_refuses_an_odd_destination_or_run_name(self):
        with self.assertRaises(AssertionError):
            backup.check_script("D:/Backups/clips'; rm", backup.FOLDERS)
        with self.assertRaises(AssertionError):
            backup.place_script(backup.DEST, backup.FOLDERS, "../x")


class RemoteOutput(unittest.TestCase):
    def test_reads_the_json_past_powershell_noise(self):
        text = ('\ufeff#< CLIXML\r\n{"files":[{"folder":"state","name":"2026-11-28.zip","size":12,"sha":"ab"}]}'
                '\r\n<Objs/>')
        self.assertEqual(backup.parse_remote(text), {("state", "2026-11-28.zip"): (12, "AB")})

    def test_empty_list(self):
        self.assertEqual(backup.parse_remote('{"files":[]}'), {})

    def test_no_answer_is_an_error(self):
        with self.assertRaises(RuntimeError):
            backup.parse_remote("ssh: connect to host invisers port 22: timed out")


def sha(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest().upper()


class Folders(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = self.tmp.name
        self.state = os.path.join(root, "app", "state")
        self.videos = os.path.join(root, "Videos")
        self.other = os.path.join(root, "other PC")
        for d in [os.path.join(self.state, "webview", "Cache"), os.path.join(self.state, "transcripts"),
                  os.path.join(self.videos, "shorts to post"), os.path.join(self.videos, "uploaded shorts")]:
            os.makedirs(d)
        self.write(os.path.join(self.state, "scores.json"), '{"a": 1}')
        self.write(os.path.join(self.state, "seen.json.123.tmp"), "half")
        self.write(os.path.join(self.state, "transcripts", "x.txt"), "words")
        self.write(os.path.join(self.state, "webview", "Cache", "big"), "cache")
        self.write(os.path.join(self.state, "backup.log"), "old line\n")
        self.write(os.path.join(self.videos, "shorts to post", "I'm NOT selling my knife.mp4"), "short one")
        self.write(os.path.join(self.videos, "shorts to post", "Being made.mp4.part.mp4"), "half a short")
        self.write(os.path.join(self.videos, "uploaded shorts", "[final] 100% café ✓.mp4"), "posted one")
        self.patches = [mock.patch.object(backup, "STATE", self.state), mock.patch.object(backup, "VIDEOS", self.videos),
                        mock.patch.object(backup, "LOG", os.path.join(self.state, "backup.log")),
                        mock.patch.object(backup, "run_remote", self.fake_remote),
                        mock.patch.object(backup.subprocess, "run", self.fake_sftp)]
        for p in self.patches:
            p.start()
        self.damage = None
        self.sent = []
        self.scripts = []

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    @staticmethod
    def write(path, text):
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)

    def there(self, remote_path):
        prefix = "/" + backup.DEST + "/"
        self.assertTrue(remote_path.startswith(prefix), remote_path)
        return os.path.join(self.other, remote_path[len(prefix):])

    def fake_sftp(self, args, **kw):
        """Carry out sftp's batch on the other PC's folder. Names in it must be plain."""
        self.assertEqual(os.path.basename(args[0]).split(".")[0], "sftp")
        with open(args[args.index("-b") + 1], encoding="utf-8") as f:
            for line in f:
                self.assertRegex(line, r'^[a-z]+ ("[A-Za-z0-9:/_. -]+" ?)+\n$')  # nothing sftp could mangle
                words = re.findall(r'"([^"]*)"', line)
                if line.startswith("mkdir "):
                    os.makedirs(self.there(words[0]))
                elif line.startswith("put "):
                    shutil.copyfile(words[0], self.there(words[1]))
                    self.sent.append(os.path.basename(words[1]))
                else:
                    self.fail(line)
        return mock.Mock(returncode=0, stdout=b"", stderr=b"")

    def fake_remote(self, host, script):
        """What check_script and place_script do on the other PC, then the listing."""
        subs = ["state"] + backup.FOLDERS
        self.scripts.append(script)
        if "Remove-Item -LiteralPath (Join-Path (Join-Path $d 'state')" in script:
            for name in re.findall(r"\(Join-Path \$d 'state'\) '([^']+)'\)", script):
                os.remove(os.path.join(self.other, "state", name))
        elif "list.json" not in script:
            for sub in subs + ["incoming"]:
                os.makedirs(os.path.join(self.other, sub), exist_ok=True)
        else:
            run = re.search(r"\$in = Join-Path \(Join-Path \$d 'incoming'\) '([^']+)'", script).group(1)
            incoming = os.path.join(self.other, "incoming", run)
            with open(os.path.join(incoming, "list.json"), encoding="utf-8") as f:
                m = json.load(f)
            for item in m["files"]:
                came = os.path.join(incoming, item["sent_as"])
                if self.damage and item["name"].endswith(self.damage):
                    with open(came, "r+b") as out:
                        out.write(b"X")  # damaged on the way
                if sha(came) != item["sha"]:
                    continue  # place_script leaves the old copy as it was
                os.replace(came, os.path.join(self.other, item["folder"], item["name"]))
            shutil.rmtree(incoming)
        files = []
        for sub in subs:
            for name in sorted(os.listdir(os.path.join(self.other, sub))):
                p = os.path.join(self.other, sub, name)
                files.append({"folder": sub, "name": name, "size": os.path.getsize(p), "sha": sha(p).lower()})
        return backup.parse_remote(json.dumps({"files": files}, ensure_ascii=False))

    def test_zip_leaves_out_the_browser_cache_the_log_and_half_written_files(self):
        out = os.path.join(self.tmp.name, "s.zip")
        backup.zip_state(self.state, out)
        with zipfile.ZipFile(out) as z:
            names = sorted(n.replace("\\", "/") for n in z.namelist())
        self.assertEqual(names, ["scores.json", "transcripts/x.txt"])

    def test_first_run_sends_everything_under_plain_names_and_reads_it_back(self):
        line = backup.backup("stream", backup.DEST, "2026-11-28", run="1-000001")
        self.assertTrue(line.startswith("BACKED UP  3 files"), line)
        self.assertTrue(line.endswith("3 sent this run"), line)
        self.assertEqual(sorted(self.sent), ["00000", "00001", "00002", "list.json"])
        self.assertTrue(os.path.exists(os.path.join(self.other, "state", "2026-11-28.zip")))
        self.assertEqual(sha(os.path.join(self.other, "shorts to post", "I'm NOT selling my knife.mp4")),
                         sha(os.path.join(self.videos, "shorts to post", "I'm NOT selling my knife.mp4")))
        self.assertTrue(os.path.exists(os.path.join(self.other, "uploaded shorts", "[final] 100% café ✓.mp4")))
        self.assertFalse(os.path.exists(os.path.join(self.other, "shorts to post", "Being made.mp4.part.mp4")))
        self.assertEqual(os.listdir(os.path.join(self.other, "incoming")), [])

    def test_next_run_sends_only_what_changed_and_keeps_deleted_shorts(self):
        backup.backup("stream", backup.DEST, "2026-11-28", run="1-000001")
        os.remove(os.path.join(self.videos, "shorts to post", "I'm NOT selling my knife.mp4"))
        self.write(os.path.join(self.videos, "uploaded shorts", "[final] 100% café ✓.mp4"), "posted one, with a title")
        self.sent = []
        line = backup.backup("stream", backup.DEST, "2026-11-29", run="1-000002")
        self.assertTrue(line.endswith("2 sent this run"), line)  # the new day's state, and the remade short
        self.assertTrue(os.path.exists(os.path.join(self.other, "shorts to post", "I'm NOT selling my knife.mp4")))
        with open(os.path.join(self.other, "uploaded shorts", "[final] 100% café ✓.mp4"), encoding="utf-8") as f:
            self.assertEqual(f.read(), "posted one, with a title")

    def test_nothing_new_sends_nothing(self):
        backup.backup("stream", backup.DEST, "2026-11-28", run="1-000001")
        self.sent = []
        line = backup.backup("stream", backup.DEST, "2026-11-28", run="1-000002")
        self.assertTrue(line.endswith("0 sent this run"), line)
        self.assertEqual(self.sent, [])

    def test_a_copy_damaged_later_is_found_and_sent_again(self):
        backup.backup("stream", backup.DEST, "2026-11-28", run="1-000001")
        there = os.path.join(self.other, "shorts to post", "I'm NOT selling my knife.mp4")
        with open(there, "r+b") as f:
            f.write(b"X")  # same size, different bytes
        line = backup.backup("stream", backup.DEST, "2026-11-28", run="1-000002")
        self.assertTrue(line.endswith("1 sent this run"), line)
        with open(there, encoding="utf-8") as f:
            self.assertEqual(f.read(), "short one")

    def test_keeps_thirty_days_of_state(self):
        os.makedirs(os.path.join(self.other, "state"))
        for d in range(1, 31):
            self.write(os.path.join(self.other, "state", f"2026-10-{d:02d}.zip"), "old")
        backup.backup("stream", backup.DEST, "2026-11-28", run="1-000001")
        kept = sorted(os.listdir(os.path.join(self.other, "state")))
        self.assertEqual(len(kept), 30)
        self.assertEqual(kept[0], "2026-10-02.zip")
        self.assertEqual(kept[-1], "2026-11-28.zip")

    def test_a_file_that_arrives_damaged_fails_the_run(self):
        self.damage = "café ✓.mp4"
        with self.assertRaisesRegex(RuntimeError, "1 file\\(s\\) on the other PC are missing or not the same as here, first uploaded shorts/"):
            backup.backup("stream", backup.DEST, "2026-11-28", run="1-000001")

    def test_a_replacement_damaged_on_the_way_leaves_the_good_old_copy(self):
        backup.backup("stream", backup.DEST, "2026-11-28", run="1-000001")
        self.write(os.path.join(self.videos, "uploaded shorts", "[final] 100% café ✓.mp4"), "posted one, remade")
        self.damage = "café ✓.mp4"
        with self.assertRaisesRegex(RuntimeError, "not the same as here"):
            backup.backup("stream", backup.DEST, "2026-11-28", run="1-000002")
        with open(os.path.join(self.other, "uploaded shorts", "[final] 100% café ✓.mp4"), encoding="utf-8") as f:
            self.assertEqual(f.read(), "posted one")

    def test_the_other_pc_checks_and_swaps_in_one_step(self):
        script = backup.place_script(backup.DEST, backup.FOLDERS, "1234-210000")
        self.assertIn("-ne $f.sha) { continue }", script)
        self.assertIn("[IO.File]::Replace($from, $to", script)
        self.assertNotIn("Remove-Item -LiteralPath $to -", script)
        self.assertIn("-match '^\\d+-\\d{6}$'", backup.check_script(backup.DEST, backup.FOLDERS))

    def test_a_state_file_held_open_fails_the_run(self):
        real_open = open
        def held(path, mode="r", *a, **kw):
            if str(path).endswith("scores.json") and "b" in mode:
                raise PermissionError(32, "The process cannot access the file")
            return real_open(path, mode, *a, **kw)
        with mock.patch("builtins.open", held), mock.patch.object(backup.time, "sleep"):
            with self.assertRaisesRegex(RuntimeError, "could not read state/scores.json"):
                backup.backup("stream", backup.DEST, "2026-11-28", run="1-000001")

    def test_a_state_file_gone_meanwhile_is_left_out(self):
        real_open = open
        def gone(path, mode="r", *a, **kw):
            if str(path).endswith("x.txt") and "b" in mode:
                raise FileNotFoundError(2, "gone")
            return real_open(path, mode, *a, **kw)
        with mock.patch("builtins.open", gone):
            self.assertTrue(backup.backup("stream", backup.DEST, "2026-11-28", run="1-000001").startswith("BACKED UP"))

    def test_keeps_thirty_days_when_today_is_already_there(self):
        os.makedirs(os.path.join(self.other, "state"))
        for d in range(1, 30):
            self.write(os.path.join(self.other, "state", f"2026-10-{d:02d}.zip"), "old")
        self.write(os.path.join(self.other, "state", "2026-11-28.zip"), "this morning")
        backup.backup("stream", backup.DEST, "2026-11-28", run="1-000001")
        self.assertEqual(len(os.listdir(os.path.join(self.other, "state"))), 30)

    def test_a_failed_day_deletes_no_old_days(self):
        os.makedirs(os.path.join(self.other, "state"))
        for d in range(1, 31):
            self.write(os.path.join(self.other, "state", f"2026-10-{d:02d}.zip"), "old")
        self.damage = "2026-11-28.zip"
        with self.assertRaises(RuntimeError):
            backup.backup("stream", backup.DEST, "2026-11-28", run="1-000001")
        self.assertEqual(len(os.listdir(os.path.join(self.other, "state"))), 30)

    def test_a_read_that_fails_halfway_leaves_no_half_file_in_the_zip(self):
        real_open = open
        calls = {"n": 0}
        class Halfway:
            def __init__(self, f): self.f = f
            def __enter__(self): return self
            def __exit__(self, *a): self.f.close()
            def read(self, *a):
                self.f.read(3)
                raise PermissionError(33, "locked part of the file")
        def flaky(path, mode="r", *a, **kw):
            if str(path).endswith("scores.json") and "b" in mode and calls["n"] == 0:
                calls["n"] += 1
                return Halfway(real_open(path, mode, *a, **kw))
            return real_open(path, mode, *a, **kw)
        out = os.path.join(self.tmp.name, "s.zip")
        with mock.patch("builtins.open", flaky), mock.patch.object(backup.time, "sleep"):
            backup.zip_state(self.state, out)
        with zipfile.ZipFile(out) as z:
            names = [n.replace("\\", "/") for n in z.namelist()]
            self.assertEqual(names.count("scores.json"), 1)
            self.assertEqual(z.read("scores.json"), b'{"a": 1}')

    @unittest.skipIf(os.name == "nt" or os.geteuid() == 0, "a folder's read permission can be taken away only here")
    def test_an_unreadable_state_folder_fails_the_run(self):
        os.chmod(os.path.join(self.state, "transcripts"), 0)
        try:
            with self.assertRaisesRegex(RuntimeError, "could not read .*transcripts"):
                backup.zip_state(self.state, os.path.join(self.tmp.name, "s.zip"))
        finally:
            os.chmod(os.path.join(self.state, "transcripts"), 0o755)

    def test_a_stranded_old_copy_is_put_back(self):
        script = backup.check_script(backup.DEST, backup.FOLDERS)
        self.assertIn("'*.backup-old'", script)
        self.assertIn("[IO.File]::Move($_.FullName, $orig)", script)
        place = backup.place_script(backup.DEST, backup.FOLDERS, "1234-210000")
        self.assertIn('[IO.File]::Replace($from, $to, "$to.backup-old")', place)

    def test_only_one_run_at_a_time(self):
        with backup.one_at_a_time() as first:
            self.assertTrue(first)
            with mock.patch.object(backup, "_main") as run:
                self.assertEqual(backup.main([]), 0)
                run.assert_not_called()
        with mock.patch.object(backup, "_main", return_value=0) as run:
            backup.main([])
            run.assert_called_once()

    def test_a_failed_run_after_a_good_one_is_tried_again(self):
        today = backup.dt.date.today().isoformat()
        backup.log("BACKED UP  3 files")
        self.assertTrue(backup.done_today(today))
        backup.log("NOT BACKED UP  the other PC did not answer")
        self.assertFalse(backup.done_today(today))
        backup.log("WAITING  live on Twitch")
        self.assertFalse(backup.done_today(today))

    def test_a_failed_send_fails_the_run(self):
        with mock.patch.object(backup.subprocess, "run", return_value=mock.Mock(returncode=1, stderr=b"Connection closed")):
            with self.assertRaisesRegex(RuntimeError, "sending stopped \\(Connection closed\\)"):
                backup.backup("stream", backup.DEST, "2026-11-28", run="1-000001")

    def test_one_copy_a_day_and_none_while_live(self):
        with mock.patch.object(backup, "live_now", return_value=True), mock.patch.object(backup, "backup") as run:
            self.assertEqual(backup.main([]), 0)
            run.assert_not_called()
        with open(os.path.join(self.state, "backup.log"), encoding="utf-8") as f:
            self.assertIn("WAITING  live on Twitch", f.read().splitlines()[-1])
        with mock.patch.object(backup, "live_now", return_value=False):
            self.assertEqual(backup.main([]), 0)
            self.sent = []
            with mock.patch.object(backup, "backup") as run:
                self.assertEqual(backup.main([]), 0)  # today's copy is done
                run.assert_not_called()
                backup.main(["--again"])
                run.assert_called_once()
        self.assertTrue(backup.done_today(backup.dt.date.today().isoformat()))

    def test_twitch_not_answering_counts_as_live(self):
        with mock.patch.object(backup.shorts, "is_live", side_effect=OSError("no network")) as asked:
            self.assertTrue(backup.live_now())
        asked.assert_called_once()

    def test_a_failed_run_is_written_to_the_log(self):
        with mock.patch.object(backup, "backup", side_effect=RuntimeError("the other PC did not answer (timed out)")), \
                mock.patch.object(backup, "live_now", return_value=False):
            self.assertEqual(backup.main([]), 1)
        with open(os.path.join(self.state, "backup.log"), encoding="utf-8") as f:
            last = f.read().splitlines()[-1]
        self.assertIn("NOT BACKED UP  the other PC did not answer", last)


if __name__ == "__main__":
    unittest.main()
