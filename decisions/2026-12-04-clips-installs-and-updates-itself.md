# Clips installs from Setup.exe and updates itself

Date: 2026-12-04
Covers: clips/launch.py, clips/updates.py, the data paths in clips/shorts.py, tools/installer/, .github/workflows/installer.yml, GitHub releases

Clips is going to be a product, so a PC gets it from one `Clips-win-Setup.exe` with no Python, winget, FFmpeg or yt-dlp to install first, and keeps itself up to date. Peyton asked for this on 2026-12-04.

- **Python stays.** Captions (faster-whisper), framing (OpenCV) and the game-text reader are Python libraries. PyInstaller packs them with Python into one folder: `Clips.exe` opens the window, and `clips-cli.exe` is the same program with a console, which the window starts to make shorts so it can read their progress.
- **Velopack installs and updates.** It installs for one Windows user without admin rights, into `%LOCALAPPDATA%\Clips`, and adds Clips to the Start menu and the desktop. Updates come from this repository's GitHub releases. A pushed tag `vX.Y.Z` builds and publishes one (`.github/workflows/installer.yml`).
- **An update goes in only when nothing is running.** Velopack stops every Clips process when it swaps versions, so a short being made would be cut off. Clips downloads an update in the background. It goes in when the window next opens, before it shows, or when he presses Restart now. Neither happens while a short is being made or Twitch is being checked. While an update goes in (from the moment Clips decides on it until Velopack's updater has finished), installed commands exit with code 75 and a window opened meanwhile steps aside; Velopack opens Clips itself afterwards. Velopack's own apply-on-start is off, because the watcher also starts Clips every few minutes. Putting it in as the window closed was tried and turned down: Velopack stops every Clips process once the new version is in, so a window opened again within seconds of closing was shut (found in CI).
- **The data lives outside the program.** Each update replaces `%LOCALAPPDATA%\Clips\current`, so the judging, log, speech model and work files go in `%LOCALAPPDATA%\Clips data`. Uninstalling leaves that folder and the shorts. A source copy (`python app.py`) keeps them in `clips/` as before.
- **FFmpeg and yt-dlp come inside,** at pinned versions checked by SHA-256. They are used before any copy on PATH, so every PC runs what CI tested. FFmpeg is Gyan's GPL "essentials" build, since the shorts are encoded with libx264. Its licence ships beside it.
- **Moving from the old copy.** The first time the installed Clips runs anything (the window, the watcher or a make), it copies every file of `state` and `models` from `%USERPROFILE%\apps\clips` (where `tools/release-clips.ps1` put Clips) that `Clips data` lacks. The window then points the watcher task and the daily backup task ("Inviser clips backup") at the installed Clips, and uninstalling removes both. The backup copies `Clips data`; left on the old copy it would have gone on copying judging that no longer changes (found before the first install on the gaming PC). The old copy is left as it was, and nothing already in `Clips data` is replaced. Found in CI: when it ran only on the first window start, a make before that left the judging behind.

Turned down:
- **Tauri or Electron:** the same window, but captions, framing and game text would have to be rewritten.
- **An Inno Setup installer:** it has no updater of its own.
- **Velopack's apply-on-start for every start:** the watcher's start every few minutes would stop a window that was open.
- **Updating as the window closes:** a window opened again straight after closing was shut by the updater.
- **Updating from a private repository:** each PC would need a GitHub token. This repository is public.
