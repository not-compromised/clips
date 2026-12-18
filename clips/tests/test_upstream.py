"""The before-design check must distinguish missing information from an up-to-date checkout."""
import contextlib
import io
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import check_upstream as upstream  # noqa: E402


class SharedProject(unittest.TestCase):
    def run_check(self, counts, responses):
        calls = []

        def git(cmd, *args):
            calls.append(cmd)
            return {"fetch": "", "rev-parse": "abcd", "rev-list": counts, "status": " M clips/app.py",
                    "log": "New captions", "diff": "M clips/app.py"}[cmd]

        output = io.StringIO()
        with patch.object(upstream, "git", git), patch.object(upstream, "github", side_effect=responses), \
                contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            result = upstream.main()
        self.assertEqual(calls[0], "fetch")
        return result, output.getvalue()

    release = {"tag_name": "v1.0.2", "html_url": "release"}

    def test_drafts_and_local_changes_are_visible_even_when_current(self):
        draft = {"title": "Change fonts", "draft": True, "html_url": "example"}
        code, report = self.run_check("0 1", [self.release, [draft]])
        self.assertEqual(code, 0)
        for expected in ("Draft example Change fonts", "Local edits", "New captions", "v1.0.2"):
            self.assertIn(expected, report)

    def test_the_latest_release_notes_show_its_steps_by_hand(self):
        release = dict(self.release, body="Steps by hand on each PC that runs Clips:\n\n## #10 Try another cut")
        code, report = self.run_check("0 0", [release, []])
        self.assertEqual(code, 0)
        self.assertIn("## #10 Try another cut", report)

    def test_diverged_checkout_needs_review(self):
        code, report = self.run_check("3 2", [self.release, []])
        self.assertEqual(code, 1)
        self.assertIn("3 behind, 2 ahead", report)
        self.assertIn("M clips/app.py", report)

    def test_anonymous_rate_limit_retries_the_same_public_request_with_gh(self):
        limit = upstream.HTTPError("url", 403, "rate limit", None, None)
        with patch.object(upstream, "urlopen", side_effect=limit), patch.object(upstream.subprocess, "run") as run:
            run.return_value.stdout = b'[{"title":"Draft"}]'
            self.assertEqual(upstream.github("pulls?page=2"), [{"title": "Draft"}])
            self.assertEqual(run.call_args.args[0], ["gh", "api", "--hostname", "github.com",
                                                     "repos/not-compromised/clips/pulls?page=2"])

    def test_unavailable_prs_do_not_look_like_no_open_work(self):
        code, report = self.run_check("0 0", [self.release, OSError("offline")])
        self.assertEqual(code, 2)
        self.assertIn("incomplete", report)

    def test_windows_captured_output_keeps_unicode_titles(self):
        draft = {"title": "Open → caption 🎬", "draft": True, "html_url": "example"}
        buffer = io.BytesIO()
        with io.TextIOWrapper(buffer, encoding="cp1252") as output, contextlib.redirect_stdout(output), \
                contextlib.redirect_stderr(io.StringIO()), patch.object(upstream, "git", return_value="0 0"), \
                patch.object(upstream, "github", side_effect=[self.release, [draft]]):
            self.assertEqual(upstream.main(), 0)
            output.flush()
            self.assertIn(draft["title"], buffer.getvalue().decode("utf-8"))
