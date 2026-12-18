# Working on Clips

Clips is the Windows app in `clips/`. The person installs it once from this repository's GitHub releases, and it updates itself from them. So a change reaches the person only through a release: nothing is copied to a PC by hand.

Read `notes/clips.md` (how everything works, with dates) and the `decisions/` a change touches before changing it.

## Before designing a change

Both maintainers work in the same GitHub project. Run `python tools/check_upstream.py` here first (on Windows, `py -3 tools/check_upstream.py`). Read the incoming changes, latest release and open pull requests, including drafts. Inspect related work before proposing anything. Tell the person what already exists, what is in progress and what is still missing. Extend or coordinate overlapping work instead of building the same feature twice.

Exit 1 means shared main moved ahead. Preserve local changes and start from the reported shared commit, or rebase your own clean branch and rerun the check. Exit 2 means incomplete. Verify the same information on GitHub before designing. A clone's origin can be a fork. The shared project is `not-compromised/clips`.

## From a branch to the installed Clips

1. Work on a branch, never on `main` directly.
2. Run the tests (`README.md`, "Tests"). On a Linux development server, `clips/.venv/bin/python -B tools/check_change.py` runs the app and judging panel tests together. Every bug a review or the person finds gets a test that fails without the fix.
3. Push and open a pull request into `main`. GitHub runs the Windows tests (`clips.yml`). On every pull request it also builds the installer and tries it on a clean Windows runner (`installer.yml`): install, make a short, update, uninstall. Both must pass.
   - Some changes also need a step by hand on each PC after the release, such as new text for a T3 task, a setting or a Credential Manager entry. Once the pull request has its number, list those steps in `UPDATES.md` under `## #<number> <title>`, worded so the other maintainer's agent can follow them as they are, and safe to do twice ("make X be Y", never "add X"): a new PC does every step ever released. The description says it has steps by hand and points to that entry.
4. Only the repository owner's account merges into main, after the owner or an agent working for the owner reviews the latest commit, resolves review conversations and verifies both Windows checks against current main. A contributor's agent opens or updates the PR and leaves it for that review. Merge and release only with the owner's authorization.
5. To release, push a tag one version above the newest release (`gh release list --repo not-compromised/clips`), such as `v1.0.2`, on the merged `main`. The tag build runs the tests, builds Setup.exe and publishes the release. Check that it appears in `gh release list` with its assets.
   - Then write the release's notes to a file outside the checkout, such as `notes.md` in your temp folder: `python tools/release_steps.py --notes v1.0.2 <that file>`, then `gh release edit v1.0.2 --repo not-compromised/clips --notes-file <that file>`.
   - When the notes list steps, give the person a message to forward to the other maintainer: "Clips v1.0.2 is out and needs steps by hand. Have your agent run `py -3 tools/release_steps.py` in its Clips checkout and do what it lists." Each of your own PCs that runs Clips needs the same, done by an agent on that PC.
6. The installed Clips finds the release when it opens and every 6 hours, downloads it in the background, and puts it in the next time its window opens (or at once with Restart now in the window). It never puts one in while a short is being made.

## After an update you did not make

When the other maintainer says a release is out, or the person asks:

1. If this checkout has no `tools/release_steps.py`, bring it up to shared main the way `tools/check_upstream.py` advises.
2. Check that this PC's Clips has the release. Its installed version is in `%LOCALAPPDATA%\Clips\current\sq.version` (read it, never edit it): `([xml](Get-Content "$env:LOCALAPPDATA\Clips\current\sq.version")).package.metadata.version` in PowerShell. If it is older, ask the person to press Restart now in the Clips window, or wait. Never do the steps before.
3. Run `py -3 tools/release_steps.py`. It lists the released steps this PC has not done, whatever version it had, oldest first. Do each one, never while the person is live, then record it with `--done <number>`, and tell the person what changed. `tools/check_upstream.py` also prints the latest release's notes.

## Never

- Never run `tools/release-clips.ps1` on a PC with the installed Clips (`%LOCALAPPDATA%\Clips\Update.exe` exists). It would point the watcher back at the old copy in `%USERPROFILE%\apps\clips`.
- Never edit files in `%LOCALAPPDATA%\Clips`: each update replaces them. `%LOCALAPPDATA%\Clips data` holds the person's judging; change it only through the app or as a T3 task prompt in `tools/` says.
- Never make shorts or run speech-to-text while the person is live: run their live check first where the PC has one (`%USERPROFILE%\kit\bin\live.cmd`).
- This repository and its releases are public. Commit no links, keys, passwords, or the person's own clips or judging.

## A short named by its ID

When the person names a short by its ID, such as "C-142", find it with `%LOCALAPPDATA%\Clips\current\clips-cli.exe id C-142` on the PC with the installed Clips (from source: `clips\.venv\Scripts\python.exe clips\shorts.py id C-142`). It prints the clip's Twitch link or source file and every version's video, newest first. The window gives each short its ID the first time it lists it.

## The T3 tasks

The prompts of the T3 tasks the app wakes are in `tools/t3-*-prompt.md`. Each T3 task keeps its own copy of its prompt, so a change to one gets an `UPDATES.md` entry: after the release, each PC pastes the new text into its task. The tasks' links live in Windows Credential Manager, never in this repository.
