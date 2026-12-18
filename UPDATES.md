# Steps by hand after an update

Most changes reach a PC through the release alone. A few also need a step by hand on each PC that runs Clips, such as new text for one of its T3 tasks. Each is listed here under the pull request that made it, newest first.

`tools/release_steps.py` lists the steps a release brings (`py -3 tools/release_steps.py v1.0.5 v1.0.6`), and each release's notes carry them. Do them on each PC that runs Clips, never while the person is live, and tell the person what changed.

## #10 Try another cut

- In T3, in the project the tasks run in, replace the prompt of the task "Clips: re-edit a judged short" with the whole of `tools/t3-reedit-prompt.md`.
- Replace the prompt of "Clips: work on a clip in T3" with the whole of `tools/t3-talk-prompt.md`.
- Change nothing else: the tasks' links stay in Windows Credential Manager.
