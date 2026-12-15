# Captions, title looks and zooms (2026-12-15)

## Context

Judging the shorts to judge, the person found captions that start halfway through or are wrong, a name and title that look machine-made, and too few zooms and cuts: "make all this look like AI did not edit it and it was a real human being". Measuring 8 clips showed why the captions fail (`notes/clips.md`, "Captions, looks and zooms").

## Decision

- Captions of a clip use Whisper large-v3 with beam search, the person's names as hints (a file kept on the PC), and recovery in 8 s pieces when word timing fails. Slower (about 1-2 minutes a clip on the CPU), chosen because wrong captions were the biggest complaint. Long videos keep large-v3-turbo.
- Titles and the name use Anton in six looks the person picked from mock-ups (Shadow, Stack, Outline, Slam, Fill, Neon), in the three colourways they picked (red-yellow, purple-gold, pink-cyan). Not every short looks the same: the program picks per clip, and an agent or plan can choose. Bangers, the slanted strip and the CapCut-like widened title are gone.
- More emphasis: more face punch-ins, and punch-ins on the game's own big moments.

## Turned down

- One look for every short (the person wants variety). Looks turned down from the mock-ups: 2 "clean" (sentence case, soft shadow), 3 "TikTok native" (black on a white box), 6 sticker, 7 highlighter, 8 size stack, 10 banner, 11 3D, 12 speech bubble, 13 tape name ("plainly boring"), and the moving C glitch, E stamp and F burst. Colourways turned down: lime-violet, orange-blue, aqua-magenta.
- Speech-to-text on the graphics card: the CUDA libraries it needs are not part of Clips; left for later.
