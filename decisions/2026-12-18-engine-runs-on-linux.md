# The engine runs on a Linux server

Date: 2026-12-18
Covers: clips/shorts.py (platform handling, folders, tools, priority, the check lock, speech threads, NVENC), clips/gametext.py (the text reader off Windows), clips/compare.py (headroom), clips/requirements.txt, clips/ocr/, .github/workflows/clips.yml

The owner decided to make first cuts on a small always-on Linux server, so making shorts never touches the stream or the game on the gaming PC. This first step makes the engine (`shorts.py watch` and `make`, and everything they call) run there correctly, without the window. How the server and the window hand shorts to each other is a later step. Nothing changes on Windows.

## What differs off Windows

- **Starting tools.** The Windows-only "no console window" flag is 0 off Windows, so FFmpeg and yt-dlp start.
- **One check at a time.** The check lock counts the process in `running.lock` as a running check only when it is another process whose command line has `shorts.py`. A check killed for lack of memory leaves its lock behind, and in a container the next run can get the same process id; a plain "is it alive" check would then skip every check from then on (found in review).
- **Priority.** Windows' "below normal" and "lowest" become niceness 10 and 19, with the same meaning: lowest while live or when Twitch can't be asked. On Linux each thread has its own niceness, so every thread of the process is set, not just the one asking: the speech and picture libraries start their worker threads before that (found in review). A process may not make itself less nice again, so a run that went to 19 stays at 19 until it ends. That only errs towards leaving the server alone. Tools started inherit it.
- **Folders.** Data (state, work files, speech models) goes in `$CLIPS_DATA`, or else `~/.local/share/clips`, and finished shorts in its `shorts to post` folder, so one folder holds everything a server makes and a code update never touches it. A server has no desktop `Videos` folder. A relative `CLIPS_DATA` is taken from the folder the engine starts in. `--out` and `--out-dir` work as before. The installed (Windows) Clips keeps `%LOCALAPPDATA%`.
- **Speech-to-text threads.** Four on Windows, as before: the game needs the rest of the gaming PC. Off Windows, one per core the process may use (logical processors halved, within a container's CPU limit), at least four. Measured on the server (8 cores, 16 threads) with large-v3 on a 30 s clip: 4 threads 125 s, 8 threads 88 s, 16 threads 168 s. Using every logical processor is slower than one per core.
- **Encoder.** NVENC is tried only on Windows or when NVIDIA's driver is present (`/dev/nvidiactl`). Otherwise the short goes straight to x264, with no failed attempt and nothing in the log.
- **Headroom** (Balanced editing while live) reads `/proc/stat` twice half a second apart and `MemAvailable`, and also the container's memory limit when there is one. It had always answered "no headroom" off Windows.
- **Relative `--out`.** FFmpeg runs in the work folder, so a relative output path failed. `render` now makes its paths absolute. This was a bug on Windows too.

## Packages

One `requirements.txt` with platform markers, not a second list. The window's packages (pywebview, pythonnet, clr_loader, keyring, velopack, the `winrt-*` packages and what only they need) carry `sys_platform == "win32"`, so Windows installs exactly what it did before, and Linux installs the engine from the same pinned file. A separate engine list would have to repeat each shared pin, and the two would drift. yt-dlp is pinned for Linux only (`sys_platform != "win32"`), installed into the engine's own Python. The engine finds it beside that Python when the environment is not activated. Windows still gets yt-dlp from winget. Every package pip installs on Linux is pinned (checked 2026-12-18: nothing unpinned).

FFmpeg must have libass (the `ass` filter draws the captions and titles). The engine looks for `clips/bin/ffmpeg` and `ffprobe` first (ignored by Git), then PATH. A static build or a distribution's `ffmpeg` package both work.

## Game voices off Windows (decision 0010)

Windows' text reader reads the game's subtitles on Windows. Off Windows, `gametext.py` uses PaddleOCR's English PP-OCRv3 text-line recognition model, converted to ONNX by RapidOCR, run with onnxruntime (already a dependency) on the processor. It is 9 MB, Apache-2.0, and kept in `clips/ocr/` with its licence, so it needs no download, no system package and no graphics card, and the tests can read a real picture offline. The installer does not carry it: Windows does not use it.

It reads only one line at a time, so the program finds the lines itself. Subtitles are outlined and centred, so it reads each row of outlined letters that crosses the middle of the strip. Writing at the sides (the map, the chat box) is left out. On a GTA VI clip, reading those as well glued them to the line ("MAMA W maybe you'l forgive me") and a game line stayed in the captions. The same two pictures as on Windows are read: the strip as it is, and only the outlined letters. The matching of speech to screen text (`drop_game_lines`) is shared, unchanged.

Checked on 16 GTA V and GTA VI clips of the channel: it reads every printed game line in them, about 5 s a clip.

If there is no reader (onnxruntime or the model missing), the engine never skips quietly off Windows: the log says `WARNING: could not read the game's subtitles ... game voices NOT left out of the captions`, and the short's `.txt` says `Game voices: NOT left out`. On Windows the log line is as before.

Turned down:
- Tesseract: needs a system package.
- RapidOCR's own package: it depends on `opencv-python`, which clashes with the headless OpenCV the engine uses and needs graphics libraries a server may not have.
- EasyOCR: needs PyTorch, far larger.
- Downloading the model on first use: the tests could not read a real picture offline, and a fresh server would depend on one more download.
- Using it on Windows too: it would change Windows' captions.

## Checks

GitHub runs the tests on Ubuntu on every pull request (`clips.yml`, job `linux`), beside the Windows tests. It installs the engine from `clips/requirements.txt`, so a package that stops installing on Linux fails there. On a Linux workspace, `tools/check_change.py` is the one command to run before a push.
