# Shorts are cut from the horizontal clip, not Twitch's portrait copy

Date: 2026-11-28
Covers: clips/shorts.py, clips/camfind.py, Twitch clips

The program downloads the 1080p horizontal clip and finds the cam itself: the face that stays put all clip and moves a little (game pictures of faces never move), then the straight edges of the cam box around it. The game part leaves out the bottom 16.5% of the picture, where the stream's live captions and game subtitles sit, so captions don't show twice and subtitles aren't cut in half.

Turned down: Twitch's portrait copy, which the person used by hand. Its crop is set per clip on Twitch and is often wrong when the scene changes: on a GTA clip it showed the sub-goal bar where the cam should be, on another it was a plain centre crop. Also turned down: the full height of the game, which showed the stream's live captions under the short's own.
