"""A contributor needs both suites on the commit the owner will review."""
import io
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import check_change


class ChangeChecks(unittest.TestCase):
    def report(self, commits, app=True, panel=True):
        output = io.StringIO()
        with patch.object(check_change, "clean_commit", side_effect=commits), \
                patch.object(check_change, "check", side_effect=[("App", app), ("Panel", panel)]) as check, \
                redirect_stdout(output):
            code = check_change.main()
        self.assertEqual(check.call_count, 2)
        return code, output.getvalue()

    def test_only_a_clean_unchanged_commit_gets_a_review_result(self):
        code, report = self.report(["abc123", "abc123"])
        self.assertEqual(code, 0)
        self.assertIn("abc123", report)
        for commits in ([None], ["abc123", None], ["abc123", "def456"]):
            code, report = self.report(commits)
            self.assertNotEqual(code, 0)
            self.assertNotIn("passed", report)

    def test_either_failure_blocks_the_report(self):
        for results in [(False, True), (True, False)]:
            code, report = self.report(["abc123"], *results)
            self.assertNotEqual(code, 0)
            self.assertNotIn("passed", report)

    def test_empty_and_fully_skipped_suites_cannot_pass(self):
        for total, skipped, expected in [(0, 0, False), (1, 1, False), (3, 1, True)]:
            with patch.object(unittest.TestLoader, "discover"), patch.object(unittest, "TextTestRunner") as runner, \
                    redirect_stdout(io.StringIO()):
                result = runner.return_value.run.return_value
                result.testsRun = total
                result.skipped = [None] * skipped
                result.wasSuccessful.return_value = True
                summary, ok = check_change.check("App", "clips/tests", "test*.py")
            self.assertEqual(ok, expected)
            if ok:
                self.assertIn("3 tests (1 skipped)", summary)
