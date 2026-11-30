# The clip watcher works while live, at lowest priority, and never shows a window

Date: 2026-11-28
Covers: clips/shorts.py, its scheduled run "Inviser clip watcher", the clips app
Replaces: 0007-shorts-wait-and-stay-hidden.md

The watcher runs on the gaming PC and makes shorts from new clips during the stream too. While inviserlive is live on Twitch, or when Twitch can't be asked, it runs at Windows' lowest priority, so it only gets what the game and everything else leave over; offline it runs just below normal. It checks again before each clip. Every tool is started with no window and it sends no notifications, because the gaming PC's picture can reach the stream through the capture card. The person chose this on 2026-11-28 ("watch during stream"), picking this PC over the stream PC.

Measured on 2026-11-28 while making one 30 s clip at lowest priority: 45 s, no window, peak memory 1.6 GB, about 3 of 10 processor cores, the graphics card's video encoder busy for part of it and about 160 MB more video memory. No game was running, so its effect on game frames is not measured.

Turned down: running the watcher on the stream PC (it is encoding the stream for every viewer, so getting busy there drops frames for all of them); waiting until the stream ends (what 0007 did).
