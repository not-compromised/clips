The person asked you to set up the Clips server ("set up the Clips server", or words like it). This runs on their always-on Linux server (Ubuntu 24.04), in its shell, as the person's own user. It installs the part of Clips that makes first cuts from new Twitch clips, starts it, and gives them one line to paste into the Clips window on the gaming PC. Do the steps in order. At the first one that fails, stop and say in plain words what happened; never work around a failed check. Make no change on the gaming PC yourself: the person pastes the line there.

CLIPS is ~/clips (the Clips repository, https://github.com/not-compromised/clips).

1. What is here. `uname -m` must say x86_64 and `lsb_release -rs` 24.04. `free -h` shows the memory: a short needs about 5 GB available while it is made; the server waits for that, so less is not a failure, but say so. `df -h ~` needs about 7 GB free for the code, FFmpeg and the speech models, more for the shorts it keeps.

2. Get Clips at its newest release. If CLIPS does not exist: `git clone https://github.com/not-compromised/clips ~/clips`. If it exists and is that repository: `git -C ~/clips fetch --tags origin`. If it exists and is anything else, stop. Then check out the newest release: `tag=$(git -C ~/clips tag --list 'v*' --sort=-version:refname | head -1)` and `git -C ~/clips checkout --detach "$tag"`. `ls ~/clips/tools/server/install.sh` must find it; if not, the newest release has no server yet: say so and stop.

3. Install. Run `bash ~/clips/tools/server/install.sh` and read all it prints.
   - It may say a package is missing, with the `sudo apt install ...` line to fix it. Tell the person what it needs and why, run that line only after they agree, then run the install again.
   - It uses sudo once, for `tailscale serve`, to put the Clips server on their tailnet only. It says so first. If sudo asks for a password, ask the person for it in the way this session asks for secrets, never in chat.
   - If it says Tailscale isn't running, tell the person: the server must be on the same tailnet as the gaming PC. Wait for them, then run the install again.
   - The self-test must end with "Self-test passed." Any FAILED line: stop and tell them which piece and what it said.
   - Running the install again is safe: it keeps the token, the speech models and the shorts.

4. The line. The install ends with one line that starts with `clips-server https://`. It holds a key, so treat it as a password: give it to the person in the way this session shares secrets if there is one, otherwise show it once and nowhere else (no files, issues or other threads). Tell them: in the Clips window, open Activity, press "Make new shorts on…", choose My server, paste the line and press Connect. It should say "Connected: my server last checked …". If they need it again later, `CLIPS_SERVER_CONFIG=~/.config/clips-server ~/.local/share/clips-server/venv/bin/python ~/.local/share/clips-server/current/clips/shorts.py server line` prints it.

5. Tell the person, in plain words: their server now checks Twitch every 15 minutes (every minute while they are live), makes one short at a time at full quality, and the PC fetches them into To judge; if the server is away for 30 minutes, the PC makes new shorts itself until it is back; the server puts in each new Clips release by itself within 6 hours, never in the middle of a short. To stop it for good: `bash ~/clips/tools/server/uninstall.sh` (it keeps the shorts and models unless given --remove-data).

Where things are, for later questions: the log is ~/.local/share/clips/state/log.txt; shorts wait in ~/.local/share/clips/shorts to post until the PC has them, then 7 days; `systemctl --user status clips-server clips-watch.timer clips-update.timer` shows the service and timers.
