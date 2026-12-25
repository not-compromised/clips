# Shorts are made from the stream around the clip, keeping only what carries on into it

Date: 2026-12-22
Covers: clips/shorts.py (fetch_clip, plan_span, footage_text, make_one, watch_once, source_of, make_version), clips/compare.py (analyze), clips/app.py (edit_args, footage_args), clips/ui/panel.js (footageNote), Twitch clips

The person asked (2026-12-22) that every clip be made from the longest footage there is, as Twitch's clip editor can drag a 30-second clip out to a minute or more, so the short has its context, but with no unnecessary or boring moments left in.

## Decision

- **Where the footage comes from: the saved broadcast.** The channel's past broadcasts are saved on Twitch now (14 of them on 2026-12-22, back to 2026-12-09), and each clip says which broadcast it is from and where (`videoOffsetSeconds`, which is where the clip ends, about a second either way on three clips measured). yt-dlp fetches a stretch of a broadcast at the stream's quality in about 6 s, exact to the frame and the same every time, with no login, the same public access the watcher already uses. A broadcast still being streamed works too (about 7 s behind live).
- **How much: up to 60 s before the clip and 30 s after it**, plus 8 s either side for Twitch's rough place, so at most about 2.5 minutes, under the 3-minute limit. The clip is then found in it by its sound (likeness 0.86 to 0.94 on real clips; a wrong place scores 0.02 to 0.06; 0.5 is needed), which places it to the frame.
- **What of it a short keeps** (`plan_span`). The person added while it was being built: the shorts must still make sense to the average viewer, with the context there. So:
  - all of the clip;
  - **the lead-up**: talk that runs into the clip, or ends at most 2.5 s before it (a setup, then quiet action), back to the first 2.5 s with nothing said;
  - **the aftermath**: talk that carries on after the clip, up to the first 1.5 s with nothing said. On a real clip, chat about something else began 1.8 s after the reaction;
  - a laugh or a shout right at either end comes along, but a loud sound never links two stretches of talk. Explosions between sentences carried 30 s of unrelated chat in a first try;
  - at most 90 s in all ("drag it to like 60 seconds or a minute 30"). The lead-up gives way first, from a sentence's start. Non-stop talk before a 60 s clip would otherwise have made a 100 s short.
- **The automatic teaser comes from the clip or after it**, never from the lead-up: the clipper's 30 s is where the moment is, and a teaser of the chat before it would mislead (it did, on the first real short).
- **Pauses come from the speech detector speech-to-text uses**, not from the words' times. Speech-to-text stretches a word over the pause after it ("damn" lasting 2.4 s), which hid every pause.
- A clip whose start is dull, with nothing leading into it, has that start trimmed as before (at most My style's trim). "Put the cut back" puts back the clip's own start. My style's Shorten pauses still cuts still stretches in the middle when it is on.
- On 7 real clips (2 of the person's, 5 public ones from other channels; 2026-12-22) it kept 0 to 29 s before and 0 to 5.5 s after; shorts of 25 to 89 s.
- **While live the footage is fetched at 4 times its own speed** (about 3 MB/s, 35 s for 2 minutes), so it never floods the connection the game and the stream share. yt-dlp's own speed limit does nothing for a stretch.
- **The clip's subtitles rule stays** (decision 0009): the clip itself is checked first, as the broadcast does not have Twitch's subtitles in it.
- **Without a broadcast** (not saved, gone after Twitch's days, subscribers only, muted, or the clip not found in it) the short is made from the clip alone, as before, and the log says why.
- **The same footage every time.** The `.txt` gets a `Footage:` line: the broadcast, the stretch, where the clip is in it and what the short kept. Remakes (`make --footage`), re-edits and Try another cut (`source_of`) fetch exactly that stretch, so times in a short's source (a chosen opening, an edit plan) still point at the same moments. Once the broadcast is gone from Twitch (or muted there), a re-edit gets the clip at its place with a still picture and no sound around it, so those times hold, and keeps only the clip unless its plan says otherwise. A short made before this keeps being remade from the clip alone (`--clip-only`), since its times are the clip's own. Try another cut ends where the first cut ended.
- **A remake never loses what the short shows** (review, 2026-12-25). At first any failed fetch counted as "gone": the remake was made of the clip alone and took the place of the short with its lead-up. Now only Twitch saying the broadcast is gone counts. A fetch that fails for another reason fails the remake, with the short left as it is; so does a remake, once the stream is gone, of a short that shows some of it. The cost: after about two weeks such a short's font or big text can't be changed any more. The other way was to lose its lead-up without a word.
- **A fetched stretch is checked before it is used** (same review). It gets five minutes, since a stalled connection never ended and held the watcher's lock. A piece that never came (more than 0.5 s without picture or sound, by the packets' times; a whole stretch measured 0.06 s) means fetching once more, then the clip alone: yt-dlp calls it a success, and the short began 10 s early with its captions out of step. Three seconds of no sound at all where the clip has some means Twitch muted it.
- **A new clip waits 90 s** before the watcher makes it, so the stream after the clip is on Twitch. It spends no try. When the stream has just ended, the watcher looks up to twice more, a minute apart, for such a clip.
- **The window** says on a first cut what it took from the stream ("More of the stream, for context: 12 s from before the clip and 6 s from after it.").

## Turned down

- **Twitch's own clip-editor footage** (`rawMedia` in Twitch's API): it answers only for the streamer signed in, so Clips would need the person's Twitch login. The broadcast gives the same footage and more without it.
- **Making a new, longer clip on Twitch** through its API: it needs a login too, and the new clip would show on the channel.
- **Keeping all of the fetched footage**: much of it is chat between moments, which is what the person asked to leave out.
- **Cutting by the clip's own times only, with the broadcast as a backup**: the clip's edges are where the clipper's 30 s happened to fall, which is the problem asked about.
- **Keeping a copy of each short's footage on the PC** for after Twitch drops the broadcast: about 100 MB a clip, 2 GB a week, for re-edits weeks later, which are rare. A still picture around the clip keeps those working.
- **Checking the subtitles on the broadcast instead of the clip**: that would make shorts of clips the person ruled out.
