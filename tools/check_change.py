"""Run the Clips app and judging tests and print a short result for review."""
import os
import subprocess
import sys
import unittest
from pathlib import Path


def clean_commit():
    def git(*args):
        return subprocess.check_output(["git", *args], text=True).strip()

    try:
        if git("rev-parse", "--show-prefix"):
            return None
        commit = git("rev-parse", "--verify", "HEAD")
        if not git("status", "--porcelain", "--untracked-files=normal"):
            return commit
    except (OSError, subprocess.CalledProcessError):
        pass
    return None


def check(label, directory, pattern):
    print(f"Running {label}", flush=True)
    suite = unittest.TestLoader().discover(directory, pattern)
    result = unittest.TextTestRunner().run(suite)
    skipped = len(result.skipped)
    if not result.wasSuccessful():
        return f"{label} failed", False
    if result.testsRun <= skipped:
        return f"{label} had no active tests", False
    return f"{label} had {result.testsRun} tests ({skipped} skipped)", True


def main():
    before = clean_commit()
    app, app_ok = check("App", "clips/tests", "test*.py")
    panel, panel_ok = check("Judging panel", "tools", "test_judging.py")
    print(f"{app}. {panel}. GitHub runs these on Ubuntu and the app tests on Windows too.")
    if not (app_ok and panel_ok):
        print("Checks failed. See the errors above and README > Tests for setup.")
        return 1
    if not before or before != clean_commit():
        print("Could not verify an unchanged commit. Rerun on a clean Git checkout for review.")
        return 1
    print(f"Clips checks passed on {sys.platform} at {before}.")
    return 0


if __name__ == "__main__":
    os.chdir(Path(__file__).resolve().parents[1])
    sys.exit(main())
