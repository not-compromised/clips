"""Each PC is told the released steps by hand it has not done, from UPDATES.md, whatever version it had."""
import contextlib
import io
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import release_steps as steps  # noqa: E402

ENTRIES = """# Steps by hand after an update

Intro.

## #12 New look

- Paste the new talk prompt.

## #10 Try another cut

- Paste the new re-edit prompt.
"""
# Isolated from the machine's own git settings: no signing, no hooks.
GIT = ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false",
       "-c", "tag.gpgsign=false", "-c", "core.hooksPath=", "-c", "init.defaultBranch=main"]


class Shared(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.shared, self.mine = self.dir / "shared", self.dir / "mine"
        self.shared.mkdir()
        self.git(self.shared, "init", "-q")
        self.merges = {}
        self.merge(1, "first")
        self.git(self.shared, "tag", "v1.0.0")
        # The PC's own clone: its origin is a fork with tags and branches of its own.
        self.git(self.dir, "clone", "-q", str(self.shared), str(self.mine))
        self.git(self.mine, "tag", "v9.9.9")
        self.git(self.mine, "checkout", "-q", "-b", "feat/mine")
        record = self.dir / "record"
        patcher = patch.dict(os.environ, {"CLIPS_RELEASE_STEPS": str(record)})
        patcher.start()
        self.addCleanup(patcher.stop)
        github = patch.object(steps.check_upstream, "github", side_effect=self.pull)
        github.start()
        self.addCleanup(github.stop)

    def git(self, cwd, *args):
        return subprocess.run([*GIT, *args], cwd=cwd, capture_output=True, text=True, check=True).stdout

    def merge(self, number, subject, entries=None):
        """A pull request merged into shared main, under any title: GitHub knows its merge commit."""
        if entries is not None:
            (self.shared / "UPDATES.md").write_text(entries, encoding="utf-8")
            self.git(self.shared, "add", "UPDATES.md")
        self.git(self.shared, "commit", "-q", "--allow-empty", "-m", subject)
        self.merges[number] = self.git(self.shared, "rev-parse", "HEAD").strip()

    def pull(self, path):
        number = int(path.split("/")[1])
        sha = self.merges.get(number)
        return {"merged_at": "2026-12-17" if sha else None, "merge_commit_sha": sha or "0" * 40}

    def run_main(self, *args):
        output = io.StringIO()
        with patch.object(steps, "ROOT", self.mine), patch.object(steps, "URL", str(self.shared)), \
                contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            return steps.main(list(args)), output.getvalue()

    def to_do(self):
        steps.fetch(self.mine, str(self.shared))
        return steps.to_do(self.mine)

    def test_a_pc_gets_every_released_step_it_has_not_done_whatever_version_it_had(self):
        self.merge(10, "feat(cuts): try another cut", ENTRIES)  # a rebase or edited title: no number in it
        self.merge(12, "Merge pull request #12 from someone/feat/look")
        self.git(self.shared, "tag", "v1.0.1")
        text = self.to_do()
        self.assertIn("Clips v1.0.1 is the latest release", text)
        self.assertLess(text.index("## #10 Try another cut"), text.index("## #12 New look"))
        self.assertIn("git show refs/clips/tags/v1.0.1:<file>", text)
        self.assertNotIn("Intro.", text)

    def test_done_steps_are_not_listed_again(self):
        self.merge(10, "feat(cuts): try another cut (#10)", ENTRIES)
        self.git(self.shared, "tag", "v1.0.1")
        code, report = self.run_main("--done", "10")
        self.assertEqual((code, report.strip()), (0, "Recorded as done on this PC: #10"))
        self.assertEqual(self.to_do(), "Nothing to do by hand on this PC for Clips v1.0.1.")

    def test_steps_for_work_not_yet_released_wait(self):
        self.git(self.shared, "tag", "v1.0.1")
        self.merge(10, "feat(cuts): try another cut (#10)", ENTRIES)
        self.assertEqual(self.to_do(), "Nothing to do by hand on this PC for Clips v1.0.1.")

    def test_steps_written_down_after_their_release_still_reach_a_pc(self):
        self.merge(10, "feat(cuts): try another cut (#10)")
        self.git(self.shared, "tag", "v1.0.1")
        self.merge(14, "docs: list the steps (#14)", ENTRIES)
        self.assertIn("## #10 Try another cut", self.to_do())

    def test_release_notes_hold_only_what_that_release_brings(self):
        self.merge(10, "feat(cuts): try another cut (#10)", ENTRIES)
        self.git(self.shared, "tag", "v1.0.1")
        self.merge(12, "feat(look): new look (#12)")
        self.git(self.shared, "tag", "v1.0.2")
        notes = self.dir / "notes.md"
        code, report = self.run_main("--notes", "v1.0.2", str(notes))
        self.assertEqual(code, 0, report)
        text = notes.read_text(encoding="utf-8")
        self.assertIn("## #12 New look", text)
        self.assertNotIn("#10", text)
        self.assertIn("release_steps.py", text)

    def test_the_fork_s_own_tags_and_branches_are_untouched(self):
        before = self.git(self.mine, "for-each-ref", "--format=%(refname) %(objectname)", "refs/heads", "refs/tags",
                          "refs/remotes")
        self.merge(10, "feat(cuts): try another cut (#10)", ENTRIES)
        self.git(self.shared, "tag", "v1.0.1")
        self.to_do()
        after = self.git(self.mine, "for-each-ref", "--format=%(refname) %(objectname)", "refs/heads", "refs/tags",
                         "refs/remotes")
        self.assertEqual(before, after)
        self.assertEqual(steps.releases(self.mine), ["v1.0.0", "v1.0.1"])

    def test_wrong_words_and_unreadable_releases_say_so(self):
        for args in (["--done"], ["--done", "x"], ["--notes", "1.0.2", "n.md"], ["now"]):
            code, report = self.run_main(*args)
            self.assertEqual(code, 2, args)
            self.assertIn("release_steps.py --done 10", report)
        code, report = self.run_main("--notes", "v9.0.0", str(self.dir / "n.md"))
        self.assertEqual(code, 2)
        self.assertIn("gh release list", report)


if __name__ == "__main__":
    unittest.main()
