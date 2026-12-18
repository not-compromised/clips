"""List the steps by hand that a Clips release brings, from UPDATES.md.

  py -3 tools/release_steps.py v1.0.5             steps from every pull request merged after v1.0.5, up to shared main
  py -3 tools/release_steps.py v1.0.5 v1.0.6      steps a PC needs when it goes from 1.0.5 to 1.0.6

Run it after Clips updates itself (the window shows the version), with the version you had and the one you
have now. The releasing agent puts the same text into the release's notes. Exit 0 printed (perhaps "No steps
by hand"), 2 the versions or the shared project could not be read.
"""
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO = "not-compromised/clips"
# A squash merge ends "(#10)"; a merge commit starts "Merge pull request #8".
PR_IN_SUBJECT = re.compile(r"\(#(\d+)\)$|^Merge pull request #(\d+)\b")
SECTION = re.compile(r"^## #(\d+)\b.*$", re.MULTILINE)


def git(*args, cwd=ROOT):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", check=True, timeout=60).stdout


def fetch(cwd=ROOT):
    """The shared project's main and tags, kept apart from a fork's own branches and tags."""
    git("fetch", "--no-tags", "--no-write-fetch-head", f"https://github.com/{REPO}.git",
        "+refs/heads/main:refs/clips/shared-main", "+refs/tags/v*:refs/clips/tags/v*", cwd=cwd)


def ref(name):
    return "refs/clips/shared-main" if name == "main" else f"refs/clips/tags/{name}"


def pull_requests(start, end, cwd=ROOT):
    """The pull requests merged into main after start, up to end, oldest first."""
    numbers = []
    for subject in git("log", "--first-parent", "--reverse", "--format=%s", f"{start}..{end}", cwd=cwd).splitlines():
        match = PR_IN_SUBJECT.search(subject.strip())
        if match:
            numbers.append(int(match.group(1) or match.group(2)))
    return numbers


def sections(text):
    """UPDATES.md's sections by pull request number, each with its heading."""
    found = {}
    heads = list(SECTION.finditer(text))
    for i, head in enumerate(heads):
        stop = heads[i + 1].start() if i + 1 < len(heads) else len(text)
        found[int(head.group(1))] = text[head.start():stop].strip()
    return found


def steps(start, end, cwd=ROOT, source=None):
    """The text to follow, or to paste into a release's notes. UPDATES.md is read from source (shared main
    when run as a command), so steps written down after a release still reach a PC that skipped them."""
    try:
        listed = sections(git("show", f"{source or end}:UPDATES.md", cwd=cwd))
    except subprocess.CalledProcessError:
        listed = {}
    needed = [listed[n] for n in pull_requests(start, end, cwd=cwd) if n in listed]
    if not needed:
        return "No steps by hand: this update needs only the release."
    return "Steps by hand on each PC that runs Clips (from UPDATES.md):\n\n" + "\n\n".join(needed)


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    args = sys.argv[1:] if argv is None else argv
    if len(args) not in (1, 2) or not all(re.fullmatch(r"v\d+\.\d+\.\d+", a) for a in args):
        print(__doc__.strip(), file=sys.stderr)
        return 2
    start, end = ref(args[0]), ref(args[1] if len(args) == 2 else "main")
    try:
        fetch()
        print(steps(start, end, source=ref("main")))
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"Could not read the shared project's versions ({exc}). Check the names with "
              f"gh release list --repo {REPO}.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
