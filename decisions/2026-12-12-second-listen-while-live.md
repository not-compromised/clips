# Shorts made while live get the same work as offline

Date: 2026-12-12 (widened 2026-12-15)
Covers: clips/shorts.py (transcribe, make_short, match_priority_to_stream), the clip watcher while live

Speech-to-text listens to each clip twice: once with its voice filter, then without it. A line of the second listen goes in only where the first heard (almost) nothing of it. Most shorts are made by the watcher while the person is streaming, so the second listen runs then too, at the watcher's lowest priority like the rest of its work (decision 2026-11-28-clip-watcher-works-while-live). Without it, a GTA test short made as if live captioned only "THAT" of "Did y'all see that?", and its hook stopped just before the line. The second listen adds about 7 s of processor time to a 30 s clip (45 s in all, against 38 s without it and 33 s before these changes, measured offline on 2026-11-29). Its effect on game frames is not measured. The person chose this on 2026-12-12.

On 2026-12-15, after the installed Clips 1.0.3 skipped the second listen, the automatic teaser, the zooms on reactions and the speech levelling while live (added in #5 to keep the live watcher light), the person chose to have all four while live again: a short made during a stream looks the same as one made after it, only slower to arrive.

Turned down: skipping it while live, so only re-edits and shorts made offline got the fix; and a quick version while live that is re-listened and remade after the stream, which is more to build and shows a short that later changes.
