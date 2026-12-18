"""Read the shared Clips project before designing a change. Never switch or edit the worktree."""
import json
from pathlib import Path
import subprocess
import sys
from urllib.error import HTTPError
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
REPO = "not-compromised/clips"


def git(*args):
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", check=True, timeout=60).stdout.strip()


def github(path):
    endpoint = f"repos/{REPO}/{path}"
    try:
        with urlopen(f"https://api.github.com/{endpoint}", timeout=15) as response:
            return json.load(response)
    except HTTPError as exc:
        if exc.code not in (403, 429):
            raise
        # Shared networks exhaust the anonymous quota quickly. Let gh handle its own login.
        response = subprocess.run(["gh", "api", "--hostname", "github.com", endpoint],
                                  capture_output=True, check=True, timeout=20)
        return json.loads(response.stdout)


def check():
    # A contributor's origin might be a fork. Keep its branches and tags untouched.
    ref = "refs/clips/shared-main"
    git("fetch", "--no-tags", "--no-write-fetch-head", f"https://github.com/{REPO}.git",
        f"+refs/heads/main:{ref}")
    main = git("rev-parse", ref)
    behind, ahead = map(int, git("rev-list", "--left-right", "--count", main + "...HEAD").split())
    print(f"Shared main {main[:12]} | checkout {behind} behind, {ahead} ahead")
    if git("status", "--porcelain"):
        print("Local edits present. Keep them separate from incoming work.")
    print("Recent shared changes:")
    print(git("log", "-8", "--oneline", "--no-decorate", main))
    if behind:
        print("Incoming files:")
        print(git("diff", "--name-status", "HEAD..." + main))
    release = github("releases/latest")
    print("Latest published build:", release["tag_name"], release["html_url"])
    if (release.get("body") or "").strip():
        print(release["body"].strip())
    print("Open work, including drafts:")
    page = 1
    while True:
        pulls = github(f"pulls?state=open&per_page=100&page={page}")
        if not pulls and page == 1:
            print("None")
        for pr in pulls:
            print("Draft" if pr["draft"] else "PR", pr["html_url"], pr["title"])
        if len(pulls) < 100:
            break
        page += 1
    if behind:
        print(f"Review incoming work first. Start fresh work from {main} or rebase your own clean branch.")
        return 1
    return 0


def main():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    try:
        return check()
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        print(f"Upstream check incomplete ({exc}). Verify shared main, open PRs and releases before designing.",
              file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
