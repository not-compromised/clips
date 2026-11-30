# The clip app's data is copied to the stream PC every day

Date: 2026-11-28
Covers: clips/backup.py, the scheduled task "Inviser clips backup" on the gaming PC, D:\Backups\clips on the stream PC

The clip app's scores, seen clips, drops and transcripts, and every short in `Videos\shorts to post` and `Videos\uploaded shorts`, were only on the gaming PC's disk. Once a day, `clips/backup.py` copies them to the stream PC's D: drive, through the person's own `ssh stream` sign-in, and reads every file back before it counts the copy as done. Shorts are never deleted there, so a short deleted here after posting is still there. The state is kept as one zip a day, the newest 30. A friend helping with the setup asked for it on the person's behalf ("do the rest you suggest").

It waits while the stream is live on Twitch, because it reads the stream PC's recording disk.

Turned down: OneDrive (it would put the shorts on the internet, and its space was not checked); a share between the PCs (a new password to keep); copying only the scores (the finished shorts are the person's own work, and the dropped long videos they came from may be gone).
