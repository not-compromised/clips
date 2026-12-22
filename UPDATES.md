# Steps by hand after an update

Most changes reach a PC through the release alone. A few also need a step by hand on each PC that runs Clips, such as new text for one of its T3 tasks. Each is listed here under the pull request that made it, newest first.

On each PC that runs Clips, `py -3 tools/release_steps.py` lists the released steps that PC has not done yet, and `--done <number>` records one as done. Each release's notes carry the steps it brings. Never do them while the person is live, and tell the person what changed.

## #20 Shorts use the stream around each clip

- In T3, in the project the tasks run in, replace the prompt of the task "Clips: re-edit a judged short" with the whole of `tools/t3-reedit-prompt.md`.
- Replace the prompt of "Clips: work on a clip in T3" with the whole of `tools/t3-talk-prompt.md`.
- Change nothing else: no new task, and the tasks' links stay in Windows Credential Manager.

## #19 Make new shorts on a server

- Nothing to do unless the person wants new shorts made on a Linux server of theirs. If they do, ask them which server, and do the rest only once they say.
- On that server, have its agent follow `tools/t3-server-setup-prompt.md`. Its install is safe to run again: it keeps the token and the shorts, and prints the same line.
- In the Clips window, make "Make new shorts on" be My server: Activity, Make new shorts on…, My server, paste the line the install printed, Connect. It should say "Connected: my server last checked …". Pasting the same line again changes nothing.

## #17 My style

- In T3, in the project the tasks run in, replace the prompt of the task "Clips: work on a clip in T3" with the whole of `tools/t3-talk-prompt.md`.
- Replace the prompt of "Clips: re-edit a judged short" with the whole of `tools/t3-reedit-prompt.md`.
- Change nothing else: no new task, and the tasks' links stay in Windows Credential Manager.

## #10 Try another cut

- In T3, in the project the tasks run in, replace the prompt of the task "Clips: re-edit a judged short" with the whole of `tools/t3-reedit-prompt.md`.
- Replace the prompt of "Clips: work on a clip in T3" with the whole of `tools/t3-talk-prompt.md`.
- Change nothing else: the tasks' links stay in Windows Credential Manager.
