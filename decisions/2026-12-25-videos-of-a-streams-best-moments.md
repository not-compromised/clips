# A stream's best moments become one video for YouTube

Date: 2026-12-25 (proposed in the Videos pull request; it takes effect only once it is merged and released)
Covers: clips/videos.py, clips/shorts.py (the `video` command, `encoders`), clips/emphasis.py (`level_gains`' `usual`), clips/videotab.py and clips/ui/videos.js (the Videos tab), clips/shorts.py's `watch`, Twitch broadcasts, YouTube
Builds on: decisions/2026-12-22-shorts-from-the-stream-around-the-clip.md (fetching a stretch of a saved broadcast), decisions/0006-shorts-are-not-posted-automatically.md

The person asked (2026-12-25) for "a similar system that we're doing with the Clips app, but instead of creating short clips, I want to create full-form videos to post to YouTube just from taking my VODs on my Twitch". The channel had no normal videos on YouTube, and Twitch had 14 saved broadcasts, 19 minutes to 10.5 hours long, each kept about two weeks.

## What the person chose

- **The kind of video: best moments.** One stream becomes one video of about 8 to 20 minutes: the funniest and biggest moments in the order they happened, the quiet parts cut out.
- **Where it is built: a new tab in Clips**, "Videos", beside To judge, Judged and Posted, with the same judging. Until it is released it can only be tried in a trial folder.
- **Which streams: every stream, by itself.** After the person goes offline, Clips makes that stream's video in the background. Never while live. Very short streams are skipped, and a button makes one for any older saved stream.
- **The sound, for every video** (their words): "I want the audio levels mixed and mastered professionally. I don't want it sounding too loud, too quiet in any parts."
- **Posting stays by hand**, as for shorts (decision 0006). No YouTube login.

## How the first version does it (the agent's picks)

- **Which moments.** Twitch says which clips were made from a broadcast and where each ends. The clips are the moments: clips within 5 s of each other are one. A stream of 4 hours 55 minutes had 39 clips, all the person's own, which made 32 moments. Moments nobody clipped are found by their sound: stretches where voices are raised above the usual talking level for about 20 s, the loudest 5 in 100. A clipped moment always beats an unclipped one: of the four hottest unclipped moments in that stream, one was a moment and three were ordinary talk said loudly, while 15 of the 32 clipped moments sat in the loudest 15% of the stream, 22 in the loudest 30%, and the rest were quiet, which no measurement finds.
- **What a moment keeps.** The lead-up and what carries on after it, cut at pauses, by the rule shorts use (`plan_span`), but at most 10 s before the clip and 10 s after it: a clip is the half minute before someone pressed Clip, so it already holds most of its lead-up. Kept moments less than 6 s apart play as one.
- **The quiet inside a moment is cut out.** A clip often starts with 15 to 25 s of nothing (sneaking, walking) before it picks up, and can go dead in the middle. A moment starts 2 s before there is something to hear (talk, or a scream or blast above the talking level; one word alone in the quiet does not count, and neither does a murmur more than 12 dB under the usual talking level) and ends 1.5 s after. Quiet of 5 s or more inside it is cut down to 3.5 s: the picture just cuts, with no fade, and the sound fades for a hundredth of a second so the cut does not click. A moment with nothing to hear in it is never kept. In the first video this cut 9 pauses and left 25 moments in 14 minutes 18 seconds.
- **How long.** 6% of the stream, between 8 and 20 minutes. The best moments fill it, then play in order. When there are not enough of them the video is shorter: it is never filled up with ordinary talk (76 minutes of Chained Together had ten moments, 4 minutes 51 seconds).
- **One game per video**: the one with the most clipped moments, then the one played longest (Twitch's chapters). At first it was only the one played longest. Of the 14 saved streams 5 had more than one game, and in 3 of those that was not the one clipped most: a stream called "Chained Together" with 3 clips, all of that game, became 8 minutes of Escape from Tarkov that nobody had clipped. A game played under 30 minutes does not count unless there is nothing else. The .txt says what was left out.
- **No opening.** The video starts at its first moment. The first cut played the 8 seconds with the most raised voices in the best moment before it; picked by sound alone, they were a loading screen and a game-over screen, and nobody had asked for an opening (the review, 2026-12-25). `video make --opening` still makes one, for trying. To come back by default it has to look at the picture, and the person has to want it.
- **The look**: the stream's own horizontal picture at 1920x1080, 60 pictures a second. Each moment fades from and to black (0.15 s). No captions, zooms or titles on the picture yet: the person judges the plain cut first.
- **The sound**, in this order:
  1. Each stretch of talk in every moment is moved toward one speaking level for the whole video (the leveller shorts use, at most 10 dB up and 9 dB down).
  2. What still stays more than 4 dB above the talk, such as a blast or a scream into the mic, loses nine tenths of what it is over by.
  3. The mix is heard through FFmpeg's loudness meter. A whole moment (8 s or longer) that reads more than 1 dB under the whole is turned up to that, by 4 dB at most and never down: a moment's talk can be at the right level and the moment still quiet, when little is said in it. Then wherever 3 seconds of the mix read more than 3.5 dB over the whole, those seconds are turned down by what they are over, sliding there and back over a second. A scream reads louder on the meter than its level says: tamed to 4 dB over the talk, one still read 6.1 dB over the video.
  4. The whole is set to -14 LUFS, what YouTube plays at, under a limiter at -3.1 dB. It is heard through the limiter once first and what the limiter takes (about half a dB) is added back.
  5. The finished file is measured with the same meter and the numbers go in the .txt.
  Nothing is turned up between sentences alone: that pumps up hiss and game hum. Quiet that lasts is cut instead (above).
- **When the sound NEEDS A LOOK** (written in the .txt and the log): the video is more than 1 LUFS off -14; its loudest peak is over -1 dB; 3 seconds of it read more than 5 dB over the whole for a second or more (what EBU R 128 s1 allows a short programme); it stays more than 10 dB under the whole for 6 s or more; or a whole moment of 8 s or longer is more than 3 dB louder or quieter than the whole. The first R.E.P.O. video failed this (peak -0.8 dB, four parts 3.7 to 8.9 dB quieter than the rest); after the changes above the same video measured -14.2 LUFS, a peak of -1.8 dB, its loudest 3 seconds 4.4 dB over the whole, its longest quiet stretch 5.2 s and every moment between 1.7 dB under and 1.1 dB over the whole, with nothing to look at.
- **Tried for the sound and dropped.** Turning each moment up or down as a whole by its talk, to match the others: in a moment that is quiet and then screams, the screams are its talk, and the whole moment was turned down for them, which made its quiet half 9 dB quieter than the rest. Turning no moment as a whole at all: two moments with little said in them came out 4.2 and 2.7 dB quieter than the rest, and the check then did not look at whole moments, so it passed them (the review). Leaving pauses of up to 7 s in: three of 6 to 7 s were each too quiet. A limiter at -1.5 and at -2.5 dB: the finished file peaked at -0.8 and -1.2 dB, because the sound's encoding adds to the peak.
- **Stretches Twitch muted** are never shown: a moment whose clip touches one is left out, and a moment's lead-up and aftermath stop at one. Twitch can mute more after the first version, so a new version asks again and leaves those out too, and its description says so.
- **Never while live**, or when Twitch can't be asked: it fetches the stream's sound (about 100 MB an hour) and every kept moment, and renders.
- **Beside each video**: a `.txt` (title, game, broadcast, what was kept and where each part is in the stream, the sound's measurements) and a `.moments.json` with every moment looked at and its score, for a later re-edit.

## The tab and the making by itself (the agent's picks, 2026-12-25)

- **Four scores**: Moments, Pacing, Sound, Overall. A short's Hook, Framing, Captions and Title have nothing to score in a video with none of them.
- **A change is made by choosing moments**, not by a T3 task: every moment looked at is already listed beside the video, and leaving one out or putting one in is most of what there is to change. The new version is judged afresh, and the one before moves to `other versions`. Nothing is deleted.
- **By itself, from the day it arrives**: only streams that end after the first run with this in it. Otherwise the update would make a video of each of the two weeks of streams Twitch has. "Very short streams" are those under an hour. The tab's button makes any of them. That first run is the watcher's first check, before it asks whether the person is live, so an update put in during a stream still gives that stream its video.
- **Half an hour after the stream ends**: Twitch mutes music and the last clips are made in that time.
- **Going live stops a video that is being made**, and it starts over later. Waiting for it to finish would have broken "never while live".
- **Not on the Clips server**: it encodes on its processor alone, and a video of up to 2 GB would have to be fetched to the PC.
- **Not in the daily backup**: up to 2 GB a stream is too much for a daily copy to the other PC's disk. The judging is.
- **The title to paste is the stream's title**, and the description one line with the game and date. Both can be changed in the tab.

## Turned down

- **One story per video** (each good part of a stream as its own 10 to 30 minute video): slower paced, and only works when a stream has a clear start and finish to something. Offered to the person, not chosen.
- **The whole stream, cleaned up** (only dead time removed): very long videos rarely get watched on a small channel, and take hours to make and upload. Offered, not chosen.
- **Its own app**, or **a T3 task with no window**: offered, not chosen. One window and one judging.
- **Only the streams the person picks**: offered, not chosen. A forgotten stream is gone from Twitch after two weeks.
- **Listening to the whole stream with speech-to-text to pick moments**: about an hour of work for a 5-hour stream, against half a minute for loudness and the speech detector. The clips already say where the moments are.
- **Chat activity as a signal**: the channel's chat is quiet. Not built.
- **Moments of two games in one video**: the title names one game.
- **FFmpeg's `dynaudnorm` and `loudnorm` alone** for the sound: they follow loudness, not talk, so they raise game noise between sentences, and shorts measured the leveller as evener (decisions and notes of 2026-11-29).
- **Uploading to YouTube**: decision 0006 stands.
