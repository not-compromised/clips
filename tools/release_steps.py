"""The steps by hand a Clips release needs on a PC, from UPDATES.md.

  py -3 tools/release_steps.py                    the released steps this PC has not done yet
  py -3 tools/release_steps.py --done 10          record that #10's steps are done on this PC
  py -3 tools/release_steps.py --notes v1.0.7 notes.md
                                                  write the steps v1.0.7 brings, for its release notes

Each PC keeps its own record of the steps it has done, in .clips-release-steps in the home folder, so
nobody has to know which version a PC had. Exit 0 printed, 2 the shared project or GitHub could not be read.
"""
import functools
import os
from pathlib import Path
import re
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_upstream  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
URL = f"https://github.com/{check_upstream.REPO}.git"
MAIN = "refs/clips/shared-main"
SECTION = re.compile(r"^## #(\d+)\b.*$", re.MULTILINE)


def git(*args, cwd=ROOT):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", check=True, timeout=60).stdout


def fetch(cwd=ROOT, url=URL):
    """The shared project's main and release tags, kept apart from a fork's own branches and tags."""
    git("fetch", "--no-tags", "--no-write-fetch-head", url,
        f"+refs/heads/main:{MAIN}", "+refs/tags/v*:refs/clips/tags/v*", cwd=cwd)


def releases(cwd=ROOT):
    """The release tags, oldest first."""
    names = git("for-each-ref", "--format=%(refname:strip=3)", "refs/clips/tags", cwd=cwd).split()
    names = [n for n in names if re.fullmatch(r"v\d+\.\d+\.\d+", n)]
    return sorted(names, key=lambda n: tuple(map(int, n[1:].split("."))))


def sections(text):
    """UPDATES.md's sections by pull request number, each with its heading."""
    found = {}
    heads = list(SECTION.finditer(text))
    for i, head in enumerate(heads):
        stop = heads[i + 1].start() if i + 1 < len(heads) else len(text)
        found[int(head.group(1))] = text[head.start():stop].strip()
    return found


def listed(cwd=ROOT):
    """The steps as shared main has them, so steps written down after a release still reach every PC."""
    try:
        return sections(git("show", f"{MAIN}:UPDATES.md", cwd=cwd))
    except subprocess.CalledProcessError:
        return {}


@functools.lru_cache(maxsize=None)
def merged(number):
    """(merge time, merge commit) of pull request #number, or None when it is not merged or not a pull
    request (a mistyped heading warns and is skipped, so it never blocks the other steps)."""
    try:
        pull = check_upstream.github(f"pulls/{number}")
    except (check_upstream.HTTPError, subprocess.CalledProcessError) as exc:
        # Straight from GitHub, or through gh when the anonymous quota is used up.
        missing = exc.code == 404 if isinstance(exc, check_upstream.HTTPError) else b"404" in (exc.stderr or b"")
        if not missing:
            raise
        print(f"UPDATES.md has a heading for #{number}, which is not a pull request; skipped.", file=sys.stderr)
        return None
    if not pull.get("merged_at") or not pull.get("merge_commit_sha"):
        return None
    return pull["merged_at"], pull["merge_commit_sha"]


def released_in(number, tag, cwd=ROOT):
    """Whether pull request #number is in the release tag. GitHub names its merge commit, so a squash, a merge
    commit and a rebase all count, whatever their titles say."""
    found = merged(number)
    if not found:
        return False
    sha = found[1]
    return subprocess.run(["git", "merge-base", "--is-ancestor", sha, f"refs/clips/tags/{tag}"], cwd=cwd,
                          capture_output=True, timeout=60).returncode == 0


def record_path():
    return Path(os.environ.get("CLIPS_RELEASE_STEPS") or Path.home() / ".clips-release-steps")


def done():
    try:
        return {int(n) for n in record_path().read_text(encoding="utf-8").split() if n.isdigit()}
    except FileNotFoundError:
        return set()


def latest_release():
    """The newest published release: a tag whose build has not finished, or failed, is not one."""
    return check_upstream.github("releases/latest")["tag_name"]


def by_merge(numbers):
    return sorted(numbers, key=lambda n: merged(n)[0])


def pending(cwd=ROOT):
    """(latest release, {number: steps}) for the released steps this PC has not done."""
    latest, finished = latest_release(), done()
    if latest not in releases(cwd):
        raise ValueError(f"{latest} is published but its tag was not fetched")
    return latest, {n: text for n, text in listed(cwd).items() if n not in finished and released_in(n, latest, cwd)}


def to_do(cwd=ROOT):
    latest, steps = pending(cwd)
    if not steps:
        return f"Nothing to do by hand on this PC for Clips {latest}."
    order = by_merge(steps)
    return "\n\n".join([
        f"Clips {latest} is the latest release. Steps by hand still to do on this PC, never while the person is live:",
        *(steps[n] for n in order),
        f"Where a step names a file in this repository, use it as it is in {latest}: "
        f"git show refs/clips/tags/{latest}:<file>",
        "When a step is done, record it: py -3 tools/release_steps.py --done "
        + " ".join(str(n) for n in order) + "  (only the ones you did)",
    ])


def published():
    """The tags of published releases: a tag whose build failed is not one, and its steps belong to the
    next release that is."""
    return {r["tag_name"] for r in check_upstream.github("releases?per_page=100") if not r.get("draft")}


def notes(tag, cwd=ROOT):
    tags = releases(cwd)
    if tag not in tags:
        raise ValueError(f"{tag} is not a release")
    out = published()
    earlier = next((t for t in reversed(tags[:tags.index(tag)]) if t in out), None)
    entries = listed(cwd)
    steps = [entries[n] for n in by_merge(n for n in entries
                                         if released_in(n, tag, cwd) and not (earlier and released_in(n, earlier, cwd)))]
    if not steps:
        return "No steps by hand: this update needs only the release."
    return "\n\n".join(["Steps by hand on each PC that runs Clips (from UPDATES.md). An agent there runs "
                        "`py -3 tools/release_steps.py` in its Clips checkout, brought up to shared main, "
                        "and does what it lists.", *steps])


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    args = sys.argv[1:] if argv is None else argv
    try:
        if not args:
            fetch(ROOT, URL)
            print(to_do(ROOT))
        elif args[0] == "--done" and len(args) > 1 and all(a.isdigit() for a in args[1:]):
            fetch(ROOT, URL)
            latest, steps = pending(ROOT)
            numbers = {int(a) for a in args[1:]}
            if not numbers <= set(steps):
                wrong = " ".join(f"#{n}" for n in sorted(numbers - set(steps)))
                print(f"Nothing recorded: {wrong} is not a step still to do on this PC for Clips {latest}. "
                      "Run release_steps.py with no words to see the list.", file=sys.stderr)
                return 2
            record_path().write_text("\n".join(str(n) for n in sorted(done() | numbers)) + "\n", encoding="utf-8")
            print("Recorded as done on this PC: " + " ".join(f"#{n}" for n in sorted(numbers)))
        elif args[0] == "--notes" and len(args) == 3 and re.fullmatch(r"v\d+\.\d+\.\d+", args[1]):
            fetch(ROOT, URL)
            Path(args[2]).write_text(notes(args[1], ROOT) + "\n", encoding="utf-8")
            print(f"Wrote {args[2]}")
        else:
            print(__doc__.strip(), file=sys.stderr)
            return 2
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        print(f"Could not read the shared project's releases ({exc}). Check them with "
              f"gh release list --repo {check_upstream.REPO}.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
