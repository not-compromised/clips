# Clips runs from its own copy, switched in by a release

Date: 2026-11-28
Covers: the Clips app, clips/, %USERPROFILE%\apps\clips, tools/release-clips.ps1, the Start menu's Clips, the watcher task

The person's Clips window and the watcher run a copy in `%USERPROFILE%\apps\clips`, not the `clips/` folder agents edit. A new version reaches it only through `tools/release-clips.ps1`, after its tests pass, and only what is committed. Several threads were building the app at once and restarting the person's window to show each change, so a half-finished edit was what he used. A friend helping with the setup asked for it on the person's behalf, as part of "fix all of this".

Turned down: one folder for both, as before (every save went live at once); a git worktree as the copy (its data folders would sit inside a checkout, where one wrong git command removes them).
