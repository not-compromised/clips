"""A release's steps by hand come from UPDATES.md, for exactly the pull requests the update brings."""
import contextlib
import io
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import release_steps as updates  # noqa: E402

ENTRIES = """# Steps by hand after an update

Intro.

## #12 New look

- Paste the new talk prompt.

## #10 Try another cut

- Paste the new re-edit prompt.
"""


class Release(unittest.TestCase):
    def setUp(self):
        self.repo = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: subprocess.run(["git", "-C", str(self.repo), "gc", "--quiet"], check=False))
        self.git("init", "-q", "-b", "main")
        self.commit("first release")
        self.git("tag", "v1.0.0")

    def git(self, *args):
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
                              cwd=self.repo, capture_output=True, text=True, check=True).stdout

    def commit(self, subject, updates_text=None):
        if updates_text is not None:
            (self.repo / "UPDATES.md").write_text(updates_text, encoding="utf-8")
            self.git("add", "UPDATES.md")
        self.git("commit", "-q", "--allow-empty", "-m", subject)

    def test_steps_come_from_the_pull_requests_in_the_update_oldest_first(self):
        self.commit("feat(cuts): try another cut (#10)", ENTRIES)
        self.commit("Merge pull request #11 from someone/feat/clip-ids")
        self.commit("Merge pull request #12 from someone/feat/look")
        self.git("tag", "v1.0.1")
        text = updates.steps("v1.0.0", "v1.0.1", cwd=self.repo)
        self.assertIn("Steps by hand", text)
        self.assertLess(text.index("## #10 Try another cut"), text.index("## #12 New look"))
        self.assertIn("Paste the new re-edit prompt.", text)
        self.assertNotIn("Intro.", text)

    def test_an_earlier_release_or_a_later_entry_is_left_out(self):
        self.commit("feat(cuts): try another cut (#10)", ENTRIES)
        self.git("tag", "v1.0.1")
        self.commit("Merge pull request #12 from someone/feat/look")
        self.git("tag", "v1.0.2")
        text = updates.steps("v1.0.1", "v1.0.2", cwd=self.repo)
        self.assertIn("## #12 New look", text)
        self.assertNotIn("#10", text)

    def test_steps_written_down_after_the_release_still_reach_it(self):
        self.commit("feat(cuts): try another cut (#10)")
        self.git("tag", "v1.0.1")
        self.commit("docs: list the hand steps (#14)", ENTRIES)
        self.assertIn("No steps by hand", updates.steps("v1.0.0", "v1.0.1", cwd=self.repo))
        self.assertIn("## #10 Try another cut", updates.steps("v1.0.0", "v1.0.1", cwd=self.repo, source="main"))

    def test_an_update_without_entries_needs_only_the_release(self):
        self.commit("fix(window): a typo (#11)", ENTRIES.replace("## #12", "## #13"))
        self.git("tag", "v1.0.1")
        self.assertEqual(updates.steps("v1.0.0", "v1.0.1", cwd=self.repo),
                         "No steps by hand: this update needs only the release.")

    def test_a_version_before_the_file_existed_still_reads(self):
        self.commit("fix(window): a typo (#9)")
        self.git("tag", "v1.0.1")
        self.assertIn("No steps by hand", updates.steps("v1.0.0", "v1.0.1", cwd=self.repo))


class Command(unittest.TestCase):
    def run_main(self, args):
        output = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            return updates.main(args), output.getvalue()

    def test_a_version_must_look_like_one(self):
        for args in ([], ["1.0.5"], ["v1.0.5", "main"], ["v1.0.5", "v1.0.6", "v1.0.7"]):
            code, report = self.run_main(args)
            self.assertEqual(code, 2, args)
            self.assertIn("release_steps.py v1.0.5", report)

    def test_the_shared_project_is_read_apart_from_a_fork(self):
        with patch.object(updates, "fetch") as fetch, patch.object(updates, "steps", return_value="ok") as steps:
            code, report = self.run_main(["v1.0.5"])
        self.assertEqual((code, report.strip()), (0, "ok"))
        fetch.assert_called_once()
        self.assertEqual(steps.call_args.args, ("refs/clips/tags/v1.0.5", "refs/clips/shared-main"))
        self.assertEqual(steps.call_args.kwargs, {"source": "refs/clips/shared-main"})

    def test_an_unknown_version_says_where_to_look(self):
        failure = subprocess.CalledProcessError(128, ["git"])
        with patch.object(updates, "fetch"), patch.object(updates, "steps", side_effect=failure):
            code, report = self.run_main(["v9.9.9", "v9.9.10"])
        self.assertEqual(code, 2)
        self.assertIn("gh release list", report)


if __name__ == "__main__":
    unittest.main()
