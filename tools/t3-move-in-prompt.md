One time, in T3's stream project on the gaming PC: switch this PC to the installed Clips, and move the work on the clip program to its own repository. The person asked for this by pasting it. Do the steps in order. At the first one that fails, stop and say in plain words what happened; never work around a failed check.

STREAM is %USERPROFILE%\stream. CLIPS is %USERPROFILE%\clips.

0. Run %USERPROFILE%\kit\bin\live.cmd. Only on OFFLINE go on. Otherwise say you'll do this when they're off stream, and stop.

1. GitHub access. `gh auth status` must show the person's own account. Accept the invitation to not-compromised/clips: `gh api user/repository_invitations` lists it, and `gh api -X PATCH user/repository_invitations/<id>` accepts it. Then `gh api repos/not-compromised/clips --jq .permissions.push` must say `true`. If there's no invitation and it doesn't say true, ask the person to open https://github.com/not-compromised/clips/invitations and accept, and wait for them.

2. Clone: `git clone https://github.com/not-compromised/clips "%USERPROFILE%\clips"`. If CLIPS already exists and is that repository, run `git -C "%USERPROFILE%\clips" pull` instead. If it exists and is anything else, stop. Read CLIPS\AGENTS.md.

3. Install Clips. Skip this step if %LOCALAPPDATA%\Clips\Update.exe exists.
   - Ask the person to close the Clips window and say when it's closed. Then wait until no python or pythonw process has `apps\clips` in its command line (`Get-CimInstance Win32_Process`). That covers the window, and a watcher run that started meanwhile.
   - Download and install:
     `gh release download --repo not-compromised/clips --pattern Clips-win-Setup.exe --dir "$env:TEMP\clips-setup" --clobber`
     `$p = Start-Process "$env:TEMP\clips-setup\Clips-win-Setup.exe" -ArgumentList '--silent' -Wait -PassThru`
     Its exit code must be 0. Then open Clips: `Start-Process "$env:LOCALAPPDATA\Clips\current\Clips.exe"`.
   - Check:
     - "%LOCALAPPDATA%\Clips data\brought in.txt" exists and says how many files came from the old copy.
     - Within a minute, `schtasks /query /tn "Inviser clip watcher" /xml` and `schtasks /query /tn "Inviser clips backup" /xml` both name %LOCALAPPDATA%\Clips\current\Clips.exe.
     - Ask the person to look: the window should show their shorts with the scores they gave.
   - Leave %USERPROFILE%\apps\clips where it is, and delete nothing in it.

4. The T3 tasks "Clips: re-edit a judged short", "Clips: work on a clip in T3" and "Clips: pick moments from a dropped long video". Keep each task, its project and its link exactly as they are, and change only its prompt:
   - re-edit: the whole text of CLIPS\tools\t3-reedit-prompt.md.
   - work on a clip: the whole text of CLIPS\tools\t3-talk-prompt.md.
   - pick moments: its prompt still names the old copy (%USERPROFILE%\apps\clips, its .venv, shorts.py, its state). Swap those for the "Where things are" rules at the top of t3-reedit-prompt.md: PROGRAM and DATA, the update wait, exit code 75 and FFmpeg, with WORK as DATA\work\drops. It then reads and writes DATA\state\drops.json and makes shorts with `PROGRAM make ... --start ... --end ... --title ...`. Change nothing else in it. Save the new text as CLIPS\tools\t3-drop-prompt.md on a new branch, push it, and open a pull request into main of not-compromised/clips. Don't merge it.
   - If you can't edit T3 tasks from here, write the three texts to files on the person's desktop, and ask them to paste each into its task in T3.

5. The stream folder, on main, pulled first:
   - `git rm -r clips tools/release-clips.ps1 tools/t3-reedit-prompt.md tools/t3-talk-prompt.md`. Git history keeps them. Files git ignores, such as clips\.venv and clips\models, stay on disk. Tell the person that STREAM\clips can be deleted later to free space.
   - Remove any workflow in .github\workflows that only tests clips/.
   - Replace notes\clips.md with this note: "The clip program, its notes and its decisions live in https://github.com/not-compromised/clips, cloned at %USERPROFILE%\clips. Before touching clips, shorts or the clip program, read its AGENTS.md and notes\clips.md, and work there. This PC runs the installed Clips (%LOCALAPPDATA%\Clips), which updates itself from that repository's releases. Never run the old tools\release-clips.ps1 or the old copy's backup.py."
   - In CLAUDE.md, point the clip program line under "How a change is checked" and the clips row of the table at CLIPS\AGENTS.md and CLIPS\notes\clips.md.
   - Leave decisions\ as it is.
   - Commit ("Clips moved to github.com/not-compromised/clips; this PC runs the installed Clips") and push.

6. End with a few plain lines: the Clips version now installed, how many files came across from the old copy, what changed in the stream folder and in the three tasks, and the pull request's link.
