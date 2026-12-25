# Clips

A Windows app that turns a streamer's Twitch clips into vertical shorts, ready to post by hand.

It watches the channel for new clips, every minute while live. Each clip becomes a 9:16 short, made from the stream around the clip when Twitch has saved the broadcast, so it keeps the lead-up and the reaction the clip cut off, but no quiet stretch: the cam on top, the game below, a title card and word-by-word captions made by speech-to-text on the PC. The Clips window lists every short to watch, score and send back for changes. Nothing is ever posted automatically.

The app was built for the Twitch channel inviserlive and copied here from that stream's own folder on 2026-11-30. The channel name is `CHANNEL` in `clips/shorts.py`.

## Reviewing a short

- On a first cut, open **More → Caption font** to compare samples. Choose **Apex** for angled lettering, **Mochi** for rounded letters, **Respawn** for pixels, or **Classic** for the original look. Choosing a different font remakes that short. New clips start with Classic.
- Press **M** to pause and mark the current time in a note. Each side of an A/B comparison keeps its own notes and playback position.
- On a first cut, pause at the moment you want viewers to see first. Choose **More → Open from here**. Clips remakes the short with a three-second teaser and keeps the original ending. **Remove teaser** restores the straight opening.
- Clips looks for reactions, evens out speech and checks for missed lines even during a stream. It runs at the lowest priority while live. **No captions** flags a short or side where no speech was found.

### Compare an optional edit

In **To judge**, open **Try another cut** on a first cut. While offline, check the words, audition an opening, or point a zoom at the game. **Make comparison** renders B beside the existing A. Play either one, then score both and save a preference. Only **Use B as version 2** adds the new cut to judging. Closing the comparison leaves the original in place. A re-edit already with T3 keeps its own A/B flow.

**Activity → Editing while live** offers Full quality (default), Performance and Balanced. Lighter cuts get a full alternative on an offline watcher check. With the watcher off, choose **Check Twitch now** while offline.

## Installing it

`Clips-win-Setup.exe`, from this repository's GitHub releases, installs Clips for one Windows user. It needs no admin rights and nothing else installed first: Python, FFmpeg and yt-dlp come inside. The program goes in `%LOCALAPPDATA%\Clips`. The judging, log and speech model go in `%LOCALAPPDATA%\Clips data`, which updates and uninstalling leave alone.

The installed Clips checks for a newer release when it opens and every 6 hours, and downloads it in the background. A row in the window says when one is ready. It goes in the next time the window opens, or straight away with Restart now, but never while a short is being made. On a PC that ran the copy from `tools\release-clips.ps1`, the first start copies that copy's judging and speech model, and the watcher and the daily backup run the installed Clips from then on.

A release is made by pushing a tag such as `v1.2.0`: `.github/workflows/installer.yml` runs the tests, builds Setup.exe and publishes the release. Every pull request also builds the installer and tries it on a clean Windows runner (`tools/installer/try-install.ps1`): install, make a short, update, uninstall. To build by hand on Windows: `tools\installer\build.ps1 -Version 1.2.0`, with Velopack's `vpk` installed.

## Running it from source

What it needs:

- Windows 10 or 11, and Python 3.12.
- FFmpeg and yt-dlp: `winget install Gyan.FFmpeg yt-dlp.yt-dlp`.
- Memory use during streaming has not been measured with the new model. The speech models (Whisper large-v3 for captions, about 3 GB, and large-v3-turbo for long videos) download into `clips/models` the first time.

### Running it

From this folder in PowerShell:

```
py -3.12 -m venv clips\.venv
clips\.venv\Scripts\python.exe -m pip install -r clips\requirements.txt
clips\.venv\Scripts\pythonw.exe clips\app.py
```

To make one short without the window: `clips\.venv\Scripts\python.exe clips\shorts.py make <clip link> --title "..."`. Finished shorts go to `Videos\shorts to post`, each with a text file of what to paste.

To make one horizontal video of a saved Twitch broadcast's best moments (8 to 20 minutes, for YouTube): `clips\.venv\Scripts\python.exe clips\shorts.py video list` shows the broadcasts Twitch still has, and `clips\.venv\Scripts\python.exe clips\shorts.py video make <broadcast link>` makes the video in `Videos\videos to post`, with a text file of what is in it. In the window it is the Videos tab, which also makes one after every stream (`notes/clips.md`, "Videos").

On a PC without the installed Clips, `tools\release-clips.ps1` installs a separate copy in `%USERPROFILE%\apps\clips`. It tests the newest commit first, then points the Start menu's "Clips" at that copy. The copy keeps its own data in `state\`, so editing this folder never touches the copy in use. It expects this folder to sit directly in your user folder, such as `%USERPROFILE%\clips`.

## Working together

Both maintainers use [the same project](https://github.com/not-compromised/clips). See [the agent instructions](AGENTS.md) for the upstream check before design. It fetches the shared main commit into a separate Git reference without changing your checkout. It reports local edits, recent changes, open PRs (including drafts) and the latest published build. It needs Git, Python 3 and access to GitHub. If GitHub limits anonymous requests, it retries with the GitHub CLI (gh) using its existing login.

Open a draft PR early to make an idea visible to the other maintainer. Describe what changes for the creator, how to try it, and which tests passed. Use synthetic examples in public. For a change to the app, update the bundled highlights in `clips/ui/app.js`. After installation, **What’s new** opens the notes. **Activity** keeps them available after dismissal.

If a creator has been editing a separate source copy, keep it intact. Compare the app code against the shared project, bring over each wanted change in a focused PR, and verify it in a shared release before switching the watcher. The installer carries over judging and models. It cannot merge code.

### Review and merge

Both maintainers can propose changes. The creator can try a feature on a branch and request changes on the PR. Open review conversations block merging until resolved. The owner or an agent using the owner's account reviews the latest commit, including the creator's example and tests. Any new push needs another look. The owner account performs the merge after both Windows checks pass. Publishing a release is a separate decision.

The three GitHub rulesets in `.github/rulesets/` are **templates**. Merging these files does not activate them. In the GitHub repository settings, import all three through **Rules → Rulesets** and verify the rules on main and release tags before granting write access.

- **Clips shared main checks** requires a PR against current main, resolved conversations, the Windows test and the installer trial. Nobody bypasses these checks.
- **Clips owner merges** restricts updates to main. Only the repository admin role may merge through a PR. On this personal repository, the owner is the sole admin. Recheck that assumption if ownership changes. Contributors need write access only.
- **Clips owner release tags** reserves creating, moving and deleting version tags for the owner. The release workflow checks that the tagged commit belongs to main before building.

GitHub routes reviews to the owner through CODEOWNERS. The owner merge records the decision. A separate approving account is optional because the owner's agents share the owner's GitHub identity. GitHub cannot verify the depth of a review. Tag protection covers the automated release path. Repository write access still includes managing GitHub release assets.

## Tests

### Linux development server

From the project root, set up a private test environment once with Python 3.12 and Git. Use a separate checkout from any Windows installation.

```sh
python3 -m venv clips/.venv
clips/.venv/bin/python -m pip install -r clips/requirements-test.txt playwright==1.65.0
clips/.venv/bin/python -m playwright install --only-shell chromium
```

On a minimal Ubuntu server, Chromium may also need system libraries. `clips/.venv/bin/python -m playwright install-deps --dry-run chromium` lists them. The administrator of the development environment can install them with `playwright install-deps chromium` from the same environment.

After each change, run both suites with one command. They use simulated playback and saves and need no personal footage, speech model or Windows installation.

```sh
clips/.venv/bin/python -B tools/check_change.py
```

The last two lines give the test counts, skips and exact commit for the PR. A failed or empty suite, missing browser, uncommitted edit or change of commit during the run gives a nonzero exit. For a review result, rerun on the clean commit you plan to push. Share the summary alongside what you tried and what changed. Keep local logs private. GitHub still runs both Windows checks, including the installer trial.

### Individual commands

```
clips\.venv\Scripts\python.exe -m pip install -r clips\requirements-test.txt
clips\.venv\Scripts\python.exe -B -m unittest discover -s clips/tests
```

They need no internet, FFmpeg or speech model. GitHub runs them on Windows on every push.

The judging panel also has browser tests with simulated playback and saves. On Windows with Edge installed, run `clips\.venv\Scripts\python.exe -m pip install playwright==1.65.0` and then `clips\.venv\Scripts\python.exe tools\test_judging.py`. On Linux, install Chromium first with `python -m playwright install chromium` in the same environment.

The separate comparison website has its own [setup and test guide](review/README.md). With Node 22.13 or newer, FFmpeg, Python, Playwright and Chromium, run `node --test review/server.test.mjs` and `python review/check_browser.py`. The browser check makes temporary test patterns and simulates two reviewers.

## Optional parts

- **T3 Code.** Long videos, A/B re-edits and "Work on it in T3" wake a T3 Code task through a webhook link. Each link is kept in Windows Credential Manager (`stream-clips-t3-drop`, `stream-clips-t3-reedit`, `stream-clips-t3-talk`), never in a file. Without them, those buttons say the link is missing and everything else works. The task prompts are in `tools/`.
- **A server for new shorts.** A Linux server can make the first cuts instead of the PC: `tools/server/install.sh` on the server prints a line to paste in the window under Activity > Make new shorts on (`notes/clips.md`, "Making new shorts on a server"). The line is kept in Windows Credential Manager (`stream-clips-server`).
- **Backup.** `clips/backup.py` copies the app's data and shorts to a second PC over SSH (`ssh stream`, into `D:\Backups\clips`).

## More

- `AGENTS.md` is how a change gets from a branch to the installed Clips. Agents working on Clips read it first.
- `notes/clips.md` is how everything works, with dates. It calls this folder "the stream folder", because the app lived inside one.
- `decisions/` says why it is built the way it is.
- The reaction, audio and second caption pass code builds on the earlier experiment in `your-notes`.

Anton, Bangers and Montserrat in `clips/assets` are under the SIL Open Font License (the three `-OFL.txt` files). The three Clips caption fonts are original designs drawn by `tools/draw_caption_fonts.py`. The face detector, `face_detection_yunet_2023mar.onnx`, is from the OpenCV Zoo, under the MIT license. The code has no license yet: its owner chooses one.
