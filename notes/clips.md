# Clips and shorts

How Twitch clips become vertical shorts. Facts dated when found. The program is in `clips/`; why it is built the way it is: `decisions/0003-shorts-made-by-a-program.md` to `decisions/0006-shorts-are-not-posted-automatically.md`, `decisions/2026-11-28-clip-watcher-works-while-live.md`, `decisions/0009-no-shorts-from-clips-with-twitch-subtitles.md`, `decisions/0010-captions-only-the-person-and-their-chat.md` and `decisions/2026-11-29-judging-rounds-ab-versions-and-finished.md`.

## What the program does

`clips/shorts.py watch` makes one check (about 25 seconds a clip, found 2026-11-28), and while inviserlive is live another every minute until the stream ends (asked for 2026-11-29: "if you're live, check for clips every one minute so it catches clips way faster"). The minute checks write to the log only when there is a clip to make. `watch --once` is one check only; the app's "Check now" uses it.

1. Asks Twitch whether inviserlive is live, and again before each clip. Live, or Twitch can't be asked: it works on at Windows' lowest priority. Offline: just below normal. Priority was silently not applied before 2026-11-28 (a ctypes handle cut short).
2. Reads the channel's clips from the last 7 days. Clips already made are listed in `clips/state/seen.json` and skipped. A clip that fails gets three tries, at least 10 minutes apart (so the minute checks while live don't spend them on one short hiccup, 2026-11-29).
3. For each new clip (one made in the last 90 s waits for the next check): downloads the 1080p horizontal clip. A clip with Twitch's subtitles in it is skipped (`camfind.has_live_captions`: a purple box with white letters near the bottom, in 2 of 40 frames). A vertical (portrait) copy is refused. Otherwise it fetches the stream around the clip from its saved broadcast (see "More of the stream than the clip" below), finds the face and the edges of the cam box, writes captions with speech-to-text on this PC, leaves the game's voices out of them (decision 0010), trims a quiet start, and renders a 1080x1920 short.
4. Saves the short and a `.txt` (title, game, link, who clipped it, what was said, a caption to paste) into `%USERPROFILE%\Videos\shorts to post`. Nothing is posted.

`clips/shorts.py make <clip link or video file> --title "..."` makes one short. Without `--title` there is no title card. `--no-trim` keeps the whole clip; `--start` and `--end` (seconds) make one moment of a long video. `clips/shorts.py transcript <video> <out.txt>` writes what was said, with times, and the loudest seconds. The log is `state/log.txt` in the copy that runs.

Auto-run: the app's switch. On makes and enables the Windows scheduled task "Inviser clip watcher", which runs `watch` every 15 minutes with no window while the person is logged on, live or not. A run that finds the stream live stays running and checks every minute; the task starts no second copy meanwhile ("do not start a new instance"), so the 15-minute starts are skipped until the stream ends. Going live mid-way, the first minute check comes at the next 15-minute start. Off disables it; a check already running finishes. The switch was left off on 2026-11-28, then switched on that day (`~/kit/changes/2026-11-28-clip-watcher-on.md`); on as of 2026-11-29. Switching it off also ends a run that is checking every minute, at its next minute.

## The app

"Clips" in the Start menu opens the released copy of `clips/app.py` (a window built with pywebview; see "Two copies" below). Redesigned 2026-11-28 after a panel of judges (`council/`).

One short is on screen at a time: its video, and what can be done with it beside it. The list on the left has the three steps a short goes through.

1. **To judge**: 1-10 in Moment, Hook, Framing, Captions, Title (the big text on the video), Overall, plus a note. Keys: 1-9 and 0 (= 10) score the marked row, Space plays, Enter sends for changes, J and K change short. Scores save on every click to `state/scores.json` in the copy that runs, keyed by the Twitch clip. A short stays here, round after round, until Finished (see "Judging rounds" below).
2. **Judged** (finished, ready to post), best Finished Overall first: an editable YouTube title and caption with copy buttons, "Copy for TikTok", copy the file's path, show the file, and ticks for YouTube and TikTok that the person sets by hand. Nothing is uploaded.
3. **Posted**: ticked on both.

While judging (2026-12-12), use **Mark (M)** beside the note to pause at a moment. Choose a request such as “Use this as the hook” or “Keep this for context”, or write your own. Each mark appends an editable line like `[Short v2 B @ 0:12.4] Keep the reaction`. The time is in the short on screen, which may have cuts or a teaser. Find that moment in the source before making an edit. Switching between A and B pauses the previous player. Each side keeps its own position and note.

Also in the window:

- a box for a Twitch clip link with optional "big text" (the words on the video for its first 3 seconds; the person did not know the name "title card", 2026-11-28, so the window does not use it), "Add file…" and drop anywhere. A clip or video that already has a short is asked about first, and keeps its big text;
- add, change or remove the big text, and put a trimmed start back or trim it again (each remakes the short; scores stay);
- "Set aside" moves a short and its `.txt` into `shorts to post\set aside`. Nothing is deleted; Undo or "Bring back";
- the watcher switch, the last check in one line, "Check now", and "Activity" for long videos and what happened lately.

Kept in `state/scores.json` beside the scores: `posted` (platform: date), `post_title`, `caption` (only once edited).

`clips/app.py --out <folder>` runs the window on another folder for trying it out: its scores and drops live in that folder, and the watcher, Twitch checks and sending to T3 are off. `council/check_app.py --from <folder with shorts>` drives the real window on copies and checks what lands on disk.

The window plays the videos through a small server on this PC only (127.0.0.1).

## Clip IDs (2026-12-15)

Every short has a number such as C-142, to tell an agent which clip to work on. The window shows it beside the date in the list and as a "Copy ID" button beside the title. It belongs to the clip, so every version shares it. Numbers go oldest clip first and are never reused; they are kept in `state/ids.json`. To find a short from its ID: `clips-cli.exe id C-142` (from source `clips\.venv\Scripts\python.exe clips\shorts.py id C-142`) prints its Twitch link or source and every version's video, newest first. Why: `decisions/2026-12-15-clip-ids.md`.

## What's working (2026-12-18)

A fourth tab beside To judge, Judged and Posted. It takes the whole window under the tabs and shows, from the judging already kept: a one-sentence answer (getting better, holding steady, slipping, or too early to say); First cut against Finished by week for Overall and each row; how many re-edits finished shorts took; which A or B styles and Compare cuts style, opening and pace win, by game; the notes grouped into the requests that keep coming back, with clip IDs; each game; and where every short is, with buttons to those shorts. Views from YouTube and TikTok are a greyed slot, not built. Nothing on it changes a short.

- Every number is worked out in `clips/insights.py`; the window asks `Api.whats_working()` when the tab opens and every 15 s while it stays open.
- First cut: the six scores of version 1. Finished: `final_scores`. Weeks: the clip's date, Monday to Sunday. An average needs 3 shorts; the chart needs two such weeks. A or B and Compare cuts winners use Compare cuts' rule (tried 3 times, won 2 of every 3). "Make this my default" calls `Api.style_set` for the few winners My style has a setting for (`insights.STYLE_FOR`, `ASK_STYLE`), under All games only; its notice's Undo is `Api.style_undo(revision)`.
- Compare cuts votes in `state/cut-choices.json` keep the clip's `key`, `game`, `pace` and `at` from 2026-12-18; older votes count under All games only.
- Notes are grouped by the words in `insights.GROUPS`; unmatched ones show under Other. `state/note-groups.json` (in `Clips data\state` for the installed app) can add groups and place single notes, for a later agent pass (not built).
- Why: `decisions/2026-12-18-whats-working-page.md`.

## Judging rounds, A/B versions and Finished (2026-11-29)

Why: `decisions/2026-11-29-judging-rounds-ab-versions-and-finished.md`. Replaced the earlier flow of the same day, where Send moved a short to Judged and a re-edit made one "(final)".

- **A round**: score all six and write in the note what to change, then **Send for changes** (or Enter). The scores and note move into the clip's `rounds` in `scores.json`, the next version starts blank, and the clip shows "Being re-edited…" in To judge. An entry goes into `state\reedits.json` as `waiting`; a minute later (Undo stops it), or at once when Clips is closed, the app wakes the T3 task "Clips: re-edit a judged short" (stream project) with only the entry's id. Its link is in Windows Credential Manager under `stream-clips-t3-reedit`.
- **T3 facts (2026-11-29)**: a wake-up can take about 3 minutes to start a run. Wake-ups within 30 seconds of each other (a burst, as when Clips is closed) now merge into one run (the task's dedupe key is the app's client name), because three at once each took all three clips and ran the same speech-to-text five times over; a run claims one clip at a time.
- **The thread** (prompt `tools/t3-reedit-prompt.md`; the T3 task holds a copy, so change both): live check first and nothing while live; reads the last round's scores and note, earlier rounds and A/B picks; makes **two versions in two styles** with `shorts.py reedit ... --version N --label A|B`; looks at both; records `done` with the plans.
- **A or B?**: the pair shows side by side (two players; clicking one, the A/B buttons, or keys A and B choose which the rows score). Score both fully with a note each, then "A is better" or "B is better", with an optional why. The winner's scores and note become the clip's; the other version and any older one move to `shorts to post\other versions` (nothing is deleted). Then send it for more changes, or press Finished.
- **Finished…**: six fresh rows, the finished short's own scores (`final_scores`); "Done: ready to post" (or Enter) moves it to step 2. "Back to To judge" in step 2 undoes it and keeps the Finished scores.
- **Styles** (`STYLES` in `shorts.py`; the program refuses others): Teaser first, Straight in, Tight, Full story. Each version's `.txt` has `Style:`. The To judge list shows the A/B wins per style; the thread leans towards winners and tries an untried one now and then.
- **Work on it in T3** (in the judge box): wakes the T3 task "Clips: work on a clip in T3" (prompt `tools/t3-talk-prompt.md`, link under `stream-clips-t3-talk`), which starts a new thread on that clip, names it "Clip: ...", sums up its scores and notes, and asks what to change. What it makes comes back to To judge as the next version. Nothing is made while live.
- Statuses in `reedits.json` (`kind` `changes` or `talk`): `waiting`, `sent`, `working`, `done`, `skipped`, `failed`, `taken back`, `not sent: ...`. "Send again" for one not sent, failed, or with T3 three hours or more; "Back to judging" when a re-edit ended without new versions.
- **The program**: `shorts.py source <short> <out.mp4> [--out-dir <shorts folder>]` fetches the clip or moment a short was made from. `shorts.py words <video> <out.json>` writes the caption words the program would use (game voices already out). `shorts.py reedit <short> --plan <plan.json> --version N [--label A|B] [--out <shorts folder>]` makes `<name> vN A.mp4` beside it. The plan, in seconds of the source clip: `style`, `keep` (parts in order), `hook` (at most 4 s shown first as a teaser), `title` (big text; "" for none; left out keeps the short's own), `words` (fixed captions; left out: heard again), `level_audio` (on unless false: `dynaudnorm` then `loudnorm` to about -14 LUFS, what YouTube and TikTok play at; measured -13.7 to -15.5), `changes` (plain sentences the window lists above each version). A plan that would break something is refused with the reason before anything is downloaded.
- A version's `.txt` has `Version: N A`, `Style:`, `Made from:`, `Changes:` and `Kept:` lines and the same clip link, so all versions share one judging. The window shows the highest version of a clip; big text and trim can't be remade on a re-edited version (the note and Send for changes do that).
- Judging from before the rounds (sent under the old Send) counts as finished, its scores as its Finished scores (`migrate_scores`, at start-up).
- First re-edit on 2026-11-29, from the person's GTA short scored Hook 1 ("no hook or hype"): it opened on the crash as a 2.4 s teaser, cut 8 s of plain driving, added big text, and the sound went from -29 to -14 LUFS. About 40 s for the program to make one version, after the agent's few minutes of looking.

## Caption fonts (2026-12-12)

On a first cut in To judge, **More → Caption font** shows samples of Classic (Montserrat Black), Apex (angular with a red shadow), Mochi (rounded with a plum shadow) and Respawn (pixel lettering with a blue shadow). A different choice remakes the short. The sidecar's `Caption font` line carries it through new titles, trims, teasers and A/B re-edits. Missing or unknown values use Classic. The command line accepts `make --caption-font Apex`, for example.

The installer bundles the original uppercase fonts and their advance widths in `clips/assets`. Only rebuilding the fonts with `tools/draw_caption_fonts.py` needs FontTools and Shapely. The renderer reserves space for the active word at its largest size. For characters outside a design's alphabet, the whole caption group uses Montserrat Black.

## First cuts and reactions (2026-12-12)

- On a first cut, pause on the action, then **More → Open from here**. The three seconds starting there play first. Near the end, the teaser starts earlier to include the last frame. **Remove teaser** keeps the main cut. Either choice remakes the video with the existing big text and scores. A/B edits still follow their own plans.
- The sidecar stores `Opening` (auto, off, or the requested second in the source), `Timeline` (seconds trimmed and teaser length), and `Hook` (the range actually shown first). For a moment from a long video the source clock starts at the beginning of that moment. Changing the title or restoring the start keeps a manual choice. A teaser never displaces the ending to fit the three-minute limit.
- Automatic teasers need a distinct later reaction and at least 12 seconds of footage. The detector samples the camera ten times a second, looking for changes in expression, gestures, and speech peaks. It can miss events in the game. A face reaction gets a punch-in, a body reaction gets a taller camera panel with the handle following the seam. Re-edit plans can set `emphasis` to false or specify a list of `{start, end, kind}` in source seconds, with kind `face` or `body`.
- Speech levels are adjusted in short stretches toward the usual voice level, then the mix is aimed at −14 LUFS with a peak limiter. Voices sharing the same track at the same time cannot be adjusted independently.
- A second listen without voice activity filtering fills gaps where the first pass missed most of a line. Low-confidence segments and common false sign-offs are ignored. The existing game dialogue filter runs after that. The window flags versions where no speech was found.
- While live or if the Twitch check fails, the watcher and regular Make command do the same work as offline (the second listen, automatic reactions, automatic teaser and speech leveling), only at the lowest priority, because most shorts are made during a stream (`decisions/2026-12-12-second-listen-while-live.md`; from 2026-12-12 to 2026-12-15 they skipped all four while live). Trial output folders skip the Twitch check. Command options include `--hook-at SECONDS`, `--no-hook`, `--no-zoom` and `--no-level`.
- The new opening uses white lettering, a yellow last line on multiline titles, and a red offset. The Twitch handle sits on an angled red and black strip. Captions keep the spoken word yellow and grow on reactions. The earlier design references below describe the original layout. (Replaced on 2026-12-15: see "Captions, looks and zooms" below.)

## Captions, looks and zooms (2026-12-15)

The person, on the shorts to judge: captions "only halfway through the clip" or "completely incorrect"; the name and title should look "like AI didnt edit it"; more zooms and quick cuts on big faces, reactions, wordplay and game moments. Why it is built this way: `decisions/2026-12-15-captions-looks-and-zooms.md`.

- **What was wrong with the captions** (8 clips measured, 2026-12-15): on 3 of 8 the second listen hit faster-whisper's word-timing error (IndexError in `find_alignment`) and was thrown away whole, so lines were missing until halfway; large-v3-turbo misheard names ("Skippy" as "tip", "Cal" as "cow") and fast talk ("on my nerves" as "on my yard ho ho").
- **Now**: a clip's captions use Whisper large-v3 (beam 5) instead of large-v3-turbo; long videos are still scanned with turbo. large-v3 downloads (about 3 GB) into the models folder the first time; without it the program falls back to turbo. About 60-120 s a clip on the CPU instead of 25. When word timing fails, the clip is heard again in 8 s pieces, and a piece that still fails uses line timings to place its words. Sign-offs, loops of the same words and stretches the model itself doubts (song lyrics under gunfire, 2026-12-15) are left out of both listens.
- **Names**: `state\caption names.txt` (in `Clips data\state` for the installed app), one name or word per line, is given to speech-to-text as hints. A repeated list of hint names is filtered out, while lines such as “Cal help Skippy” stay. It stays on the PC: the names are the person's own and never go in this repository.
- **Captions** show at most 13 letters at a time (was 18), so they stay big. With Classic, the lit word takes the short's accent colour.
- **Title looks** (picked by the person from mock-ups): Shadow (a hard offset copy in the pop colour), Stack (a dark and a coloured stacked shadow), Outline (hollow white letters, the key word filled), Slam (each word slams in and settles), Fill (hollow letters filling with colour left to right) and Neon (a glowing outline that flickers on). Each in red-yellow, purple-gold or pink-cyan. All in Anton (SIL Open Font License, `clips/assets`). The title's last word is the key word, in the accent colour. Titles fit the width on one to three lines (Anton's drawn width is measured in `assets/title-widths.json`).
- **Varied per clip**: the program picks a look for each clip from its link (the same clip keeps its look when remade; long titles never get the hollow looks). The `.txt` says `Look: Slam, purple-gold`; a re-edit plan can set `"look"` and `"colours"`; `make --look "Neon, pink-cyan"` too.
- **The name**: TWITCH.TV/INVISERLIVE in Anton on a tab on the seam between cam and game, which slides in from the left when it first shows: a pop-colour tab (Shadow, Outline, Fill) or a dark tab with a coloured edge (Stack, Slam, Neon). It replaces the slanted red and black strip.
- **More zooms**: up to 8 big moments, about one per 6 s (was 5, one per 10 s), and a lower cut (2.7, was 3.0). **Game moments**: a sudden loud game sound (a crash, a blast) while the person is not talking and shows no reaction gets a 1.6 s punch-in of 1.3 times on the game. A plan can name them: `{"start": 12, "end": 13.6, "kind": "game", "at": [0.4, 0.6]}` (`at`: the point zoomed toward, as parts of the game panel's width and height; the middle if left out).

## The engine on Linux (2026-12-18)

The engine (`shorts.py watch`, `make` and the rest of the command line, not the window) also runs on a Linux server, so that first cuts can be made away from the gaming PC. Why and how it differs: `decisions/2026-12-18-engine-runs-on-linux.md`. The window can fetch the first cuts a server makes: see "Making new shorts on a server" below.

- **Needs**: Python 3.12, about 5 GB of memory free for one short with large-v3 (measured peak 4.7 GB for the whole job), and about 4.4 GB of disk for the speech models. FFmpeg with libass. No graphics card.
- **Install**, from a checkout: `python3 -m venv clips/.venv`, then `clips/.venv/bin/pip install -r clips/requirements.txt`. That installs the engine's pinned packages and yt-dlp, and leaves out the window's Windows-only ones. Put a static FFmpeg build's `ffmpeg` and `ffprobe` in `clips/bin/`, or have them on PATH.
- **Run**: `clips/.venv/bin/python clips/shorts.py watch --once`, or `make <clip link>`. Run one at a time, under `nice -n 19` if the machine does other work. Start it as `shorts.py`: the check lock recognises a running check by that name in its command line.
- **Where things go**: `$CLIPS_DATA`, or else `~/.local/share/clips`: `state`, `work`, `models` (the speech models download there on first use) and `shorts to post`. `--out` still sends a short elsewhere, relative or not.
- **What differs from Windows**: priority is niceness 10 offline and 19 while live; speech-to-text uses one thread per core (8 on the 8-core server; 4 on Windows); x264 only, with no NVENC try; the game's subtitles are read by a small model in `clips/ocr/`, and if it can't run, the log and the `.txt` say "Game voices: NOT left out". There is no watcher switch: on a server set up with `tools/server/install.sh`, a systemd timer runs `watch`.
- **Measured 2026-12-18** on the server (Ryzen 7 7730U, 8 cores, no graphics card): a 30 s GTA VI clip took 186 s through `make` (largest process 4.0 GB), and 286 s through `watch --once` while another short was being made beside it, with large-v3, the second listen, the subtitle reading, teaser, zooms and levelling. Speech-to-text alone: 88 s at 8 threads, against 125 s at 4. The game's printed lines were left out of the captions (43 words).
- **Tests**: `clips/.venv/bin/python -B tools/check_change.py` (README, "Tests").

## Making new shorts on a server (2026-12-18)

The person makes most shorts while live, on the PC they game on. The window can now leave the making of first cuts to a Linux server, so it never touches the stream or the game. Why it is built this way: `decisions/2026-12-18-clips-server.md`.

- **Setting it up**: on the server, `tools/server/install.sh` (the person's agent follows `tools/t3-server-setup-prompt.md` for "set up the Clips server"). It installs into `~/.local/share/clips-server`, keeps shorts, models and records in `~/.local/share/clips`, puts the service on the tailnet with `tailscale serve` on port 8743, runs a self-test and prints one line, `clips-server https://<address> <token>`. In the window: Activity, **Make new shorts on…**, My server, paste the line, Connect: "Connected: my server last checked 4:12 PM". The line is kept in Windows Credential Manager under `stream-clips-server`.
- **What changes on the PC**: its watcher (same switch, same 15 minutes, every minute while live, same Check now) fetches instead of making. The footer line and Activity show the server's state: when it last checked, what it is making, and warnings (older version, style settings it doesn't know, memory, failures, a failed update). Check now asks the server to check Twitch now and waits up to 15 minutes for its shorts. Everything else (judging, re-edits, Compare cuts, dropped videos, posting) stays on the PC.
- **Away**: the window says "Can't reach your server since …" and when the PC takes over. After 30 minutes the PC's watcher makes new shorts itself, and hands back at the first check the server answers. No clip is made twice: each side keeps `state/made-elsewhere.json`, and the PC skips a download of a clip it already has. A new server makes nothing until the PC has told it which clips it has (pasting the line does that), and nothing while the person has chosen This PC. A clip the server skipped (Twitch's subtitles) or gave up on is recorded in the PC's `seen.json` too, so What's working counts it under Found on Twitch; one it gave up on stays the PC's to try during a takeover or under This PC.
- **On the server**: `clips-server.service` (127.0.0.1:8742, token required), `clips-watch.timer` (every 15 minutes, full quality always, one short at a time, waits while less than 5 GiB of memory is available), `clips-update.timer` (newest release every 6 hours, never during a make, rolled back if its self-test fails). Shorts stay until the PC confirms them, then 7 days; one the PC never fetches, 30 days. Each version under `versions/` links to its own packages (`venvs/<hash of requirements.txt>`) and FFmpeg (`ffmpeg/<its SHA-256>`), so a rolled-back update has its old packages. Check now on the PC starts `clips-watch.service`, so restarting the service doesn't stop a make. The log is `~/.local/share/clips/state/log.txt`. `tools/server/uninstall.sh` removes it and keeps the data folder.
- **Measured 2026-12-18** on the server (8 cores, at `nice -n 19`): install from a checkout with the models already there, 20 s (21 s with the per-version packages); again, 1 s with the same token; an update whose self-test failed put the previous version, packages and FFmpeg back; a 30 s Path of Exile 2 clip made in 2 min 23 s by the server's watcher, a 33 s one in 2 min 46 s; the PC fetched the 48 MB short and showed it in To judge as C-1 within seconds. A style changed in the window reached the server on the next contact and the next short carried it (Bigger captions, the spoken word in Green).

## More of the stream than the clip (2026-12-22)

The person: a Twitch clip is 30 s, but its editor can drag it out to a minute or more; make every short from the longest footage there is, for context, but leave nothing boring in. Why it is built this way: `decisions/2026-12-22-shorts-from-the-stream-around-the-clip.md`.

- **Fetching** (`fetch_clip`): Twitch's `clip { video { id } videoOffsetSeconds }` says which saved broadcast a clip is from and where it ends (about a second off; three clips measured 2026-12-22 ended 0.5 to 1.2 s after it). yt-dlp's `--download-sections` fetches seconds 60 + 8 before the clip to 30 + 8 after it from `twitch.tv/videos/<id>`, 1080p60, in about 6 s; exact to the frame and the same file every time (checked by sound and by picture). A broadcast still being streamed gives what it has, about 7 s behind live. The clip is found in it by its sound (`find_in`, at 2 kHz): likeness 0.86 to 0.94 for the real place, 0.02 to 0.06 for a wrong one; 0.5 is needed.
- **Without it**: no broadcast (clips from before about 2026-12-09), the fetch failing, stalling for five minutes or coming twice with a piece missing (`hole`), or the clip not found in it (a muted stretch): the clip alone, as before. The log says which. That is for a new short. A remake whose fetch fails is not made, and the short there is stays (`fetch_again`).
- **What is kept** (`plan_span`), so a short makes sense to a viewer who wasn't there (the person, 2026-12-22):
  - the whole clip;
  - before it, talk that runs into the clip or ends at most 2.5 s before it, back to the first 2.5 s pause (`CONTEXT_GAP_BEFORE`);
  - after it, talk that carries on, up to the first 1.5 s pause (`CONTEXT_GAP`);
  - a laugh or shout right at either end, but no loud sound linking two stretches of talk;
  - 0.4 s either side; at most 90 s in all (`SPAN_MOST`), the lead-up giving way first, from a sentence's start.
  - Pauses come from the speech detector (`speech_parts`, faster-whisper's Silero VAD, 300 ms), because the words' own times stretch over pauses.
  - With nothing leading into the clip, its dull start is trimmed as `plan_trim` does.
  - The log says `kept: X s of the stream before the clip, Y s after it`.
  - On 7 real clips (2026-12-22): 0 to 29 s before, 0 to 5.5 s after, shorts of 25 to 89 s.
- **The automatic teaser** comes only from the clip itself or after it (`plan_emphasis(hook_from=)`): on the first real short it picked chat 25 s before the clip, not the payoff. No clear reaction in the clip: no teaser, as before.
- **While live** (or Twitch can't be asked) the stretch is read at 4 times its speed (`-readrate 4` for FFmpeg through `--downloader-args`; yt-dlp's `--limit-rate` does nothing for a stretch). The file is byte for byte the same either way (checked 2026-12-22).
- **The `.txt`'s `Footage:` line** keeps the broadcast, the stretch, the clip's place in it and what the first cut kept. Remakes pass it (`make --footage`), re-edits and Try another cut fetch the same stretch (`source_of`), and versions copy it, so times in the source hold. A short from before has none and is remade from the clip alone (`--clip-only`). Once Twitch drops the broadcast, the clip is held at its place with a still picture and no sound around it (`frozen_around`).
- **Time**: a new short or a new version is transcribed, read and searched for the cam and its zooms only in the part it keeps or shows, so the extra footage costs about the fetch (6 s) and one pass for pauses over it. A version whose plan has no `keep` keeps what the first cut kept. Try another cut (`compare.analyze`) still hears and reads the whole source and then drops what comes after the first cut's end, so it can reach back into the lead-up; only its cam search is narrowed. Through `make` from source on the gaming PC, offline (2026-12-22): a 30 s Path of Exile 2 clip with 106 s of footage, kept to a 60 s short, took 1 min 55 s; a 30 s GTA VI clip with nothing worth keeping around it took 2 min 30 s before this was narrowed.

## Trimming (2026-11-28)

The person's first judging note asked for a better hook, and said some clips have context with no sound that matters. A silent event can look no different from quiet driving (2026-11-28: a car through barrels), so only the start is trimmed, never the end: at most 5 s, keeping 3 s before the first speech, louder sound or clearly bigger movement, and at least 10 s left (`plan_trim` in `clips/shorts.py`). The first version cut up to 12 s from both ends and cut off a clip's payoff.

## Long videos from the drop area (2026-11-28)

- Dropped videos are made one at a time (each make takes about 2 GB of memory); closing the app forgets the ones still waiting. A dropped video of 3 minutes or less is made into a short at once. A longer one is added to `state\drops.json` in the data folder (the installed Clips: `%LOCALAPPDATA%\Clips data\state\drops.json`) with status `sent`, and the app wakes the T3 scheduled task "Clips: pick moments from a dropped long video" (stream project).
- The task's thread writes a transcript, picks up to 8 moments of 15-60 s, makes each with the released `shorts.py make --start --end --title`, and records them in the drop's `moments`. Statuses: `sent`, `working`, `done`, `failed`, `not sent: ...`. The app offers "Send again" for a not sent or failed one, and for one stuck for three hours. The thread runs the live check first and does nothing while the person is live. Proven end to end on 2026-11-28: a 20-minute recording gave 4 shorts in about 13 minutes. T3 gives each run its own git worktree, so the task works by full paths.
- The task is woken by a webhook. Its link is in Windows Credential Manager under `stream-clips-t3-drop`, never in a file. Only the drop's id is sent, not the path. The relay refuses Python's default client name with 403 (2026-11-28), so the app names itself. Any request to the link starts the task, a plain read too.

## Where agents work, and how a change reaches the person (2026-12-13)

- The program is changed only in this repository, https://github.com/not-compromised/clips. Read `AGENTS.md` for the shared upstream check. A PC may still be running a source copy. Before switching, compare any local code changes against main and preserve them in a branch. The installer imports data, never source edits.
- The installed edition of Clips lives in `%LOCALAPPDATA%\Clips` with data in `%LOCALAPPDATA%\Clips data`. A change reaches it only through a release: a pull request into `main`, then a tag such as `v1.0.2`. The installed Clips downloads the release by itself and puts it in the next time its window opens.
- **Tests**: `clips\.venv\Scripts\python.exe -B -m unittest discover -s clips/tests`, from this folder. No internet, no FFmpeg, no speech model. Every bug a review or the person finds gets a test that fails without the fix. GitHub runs the same tests on Windows on every pull request and push to main, and on Ubuntu with the judging panel's tests (`.github/workflows/clips.yml`, jobs `test` and `linux`).
- **The old copy (2026-11-28 to the switch to the installed Clips)**: the Start menu "Clips" and the watcher task ran a separate copy, `%USERPROFILE%\apps\clips`, with its own `.venv`, `models` and `state` (`decisions/2026-11-28-clips-runs-from-its-own-copy.md`). The installed Clips' first start copies that copy's judging and speech model and points both tasks at itself. **Never run `tools\release-clips.ps1` on a PC with the installed Clips** (`%LOCALAPPDATA%\Clips\Update.exe` exists): it would point the watcher back at the old copy. It stays only for running from source on a PC without the installed Clips. How it worked: commit, then `powershell -NoProfile -ExecutionPolicy Bypass -File tools\release-clips.ps1`. It takes the newest commit (never uncommitted edits), runs the tests on exactly that version, builds a new Python beside the old one when `clips/requirements.txt` changed (close Clips first then), copies the code across, and points the Start menu and the watcher task at the copy. A failure before the copy says NOT RELEASED and leaves the running version as it was; if the copy itself stops partway, run the release again to finish it. One release runs at a time. Each release is a line in the copy's `RELEASED.txt`. An open Clips window keeps the old version until it is closed and opened again.
- **Packages**: `clips/requirements.txt` pins what the copy installs; `clips/requirements-test.txt` is the little the tests need.

## Backup to the stream PC (2026-11-28)

- Once a day the scheduled task "Inviser clips backup" (on the gaming PC, as the person, every hour, no window) runs `Clips.exe backup` in the installed Clips (or `backup.py` in a copy run from source). It copies the data folder's `state` (the installed Clips: `%LOCALAPPDATA%\Clips data\state`) (as `state\<date>.zip`, the newest 30 kept) and every file in `Videos\shorts to post` and `Videos\uploaded shorts` to `D:\Backups\clips` on the stream PC, through the person's `ssh stream`. Every file there is read back by SHA-256 each run, and one that is missing or not the same is sent again. A short deleted here stays there. Why: `decisions/2026-11-28-clips-backed-up-to-the-stream-pc.md`.
- After the day's copy is done, later runs that day stop at once. While live on Twitch, or when Twitch can't be asked, it waits for the next hour.
- How the last run went: the last line of `%LOCALAPPDATA%\Clips data\state\backup.log` (`BACKED UP`, `WAITING` or `NOT BACKED UP` with why). By hand: `%LOCALAPPDATA%\Clips\current\Clips.exe backup --again`. Once the installed Clips is on a PC, never run the old copy's `backup.py` there: it would send the old copy's stale state over today's zip. (A copy run from source keeps its log in its own `state` and runs `.venv\Scripts\python.exe backup.py --again`.)
- To get something back: the shorts are plain files in `D:\Backups\clips` on the stream PC; a day's state is a zip there to unpack over the copy's `state` folder with Clips closed.
- Windows OpenSSH facts it is built around: more than about 4 KB on ssh's stdin never reaches the other side, the other PC's command line takes 8191 characters at most, and Windows sftp mangles names with `[` in them. So files go by sftp under numbered names, with a list of the real names.
- First copy 2026-11-28: 77 files, 4.2 GB, 67 seconds; a run with nothing new, about 20 seconds.

## The look

Copied on 2026-11-28 from the person's CapCut drafts (`%USERPROFILE%\AppData\Local\CapCut\User Data\Projects\com.lveditor.draft`) and their finished shorts in `%USERPROFILE%\Videos\uploaded shorts`:

- 1080x1920, 60 fps, cam on top (608 px), game below.
- Title card for the first 3 seconds, white with a red glow, centre. CapCut font SpeedLines.
- "TWITCH @INVISERLIVE" white with a red glow at the cam/game join, from 3 seconds to the end.
- Captions a few words at a time, the spoken word yellow (#F0EB00), white with a black outline, 1500 px down. CapCut font ZY Resolve, template "shrink and change colour, yellow".
- Swears starred the way they do it: f**k, s**t, b***h; slurs starred after the first letter.
- They download Twitch's portrait copy of the clip from the Twitch dashboard and finish it in CapCut.

## Twitch facts (2026-11-28)

- Clips: about 20 a week, most made by inviserlive. Most keep the stream's title, which is no use as a title card.
- Twitch's two clip lists each leave out a few clips on any ask; the program reads both, every check.
- Past broadcasts are not saved: the channel has no videos. (2026-11-28. Changed by 2026-12-22: 14 broadcasts were saved, back to 2026-12-09; clips from before about 2026-12-09 have none. The channel is an Affiliate.)
- Some clips have Twitch's subtitles in the picture, centred about 975-1035 px down (of 1080). The portrait copy of the same clip has them at the cam and game join instead, so Twitch adds them to the clip; they are not part of the stream picture. GTA VI's own subtitles sit about 905-980 px down.

## Known limits (2026-11-28)

- When the cam has no box (GTA layout, bottom right), game subtitles can show beside the streamer in the cam part.
- When a clip has no face in it, the short is the whole picture over a blurred copy.
- In "chatting" scenes (big cam over a blurred game) the game half of the short is that blur.
- The subtitle check knows the purple-highlight style only. A clip whose subtitles use another style would be edited.
- Game voices are left out of captions only when the game prints them on screen and the words heard match closely, so a badly misheard game line can stay. A sentence of yours that is much like the line on screen at that moment can be taken for the game's. Faint text over bright ground can be missed (one line on sand, 2026-11-28); radio songs and announcers are captioned.
- GTA's own subtitles show in the short, cut off at the sides, uncensored. The person chose to keep it that way (decision 0009).
- Only Twitch clip links are made into shorts; a channel or stream link is refused, and nothing live or longer than 3 minutes is downloaded.
- The daily backup copies the files in `shorts to post`, not its `set aside` or `other versions` folders, so a short set aside, or a version that lost an A/B pick, before its first daily copy is only on this PC (2026-11-28; `other versions` 2026-11-29).
- yt-dlp needs updating when Twitch changes its site: `winget upgrade yt-dlp.yt-dlp` (on Linux: raise its pin in `clips/requirements.txt` and reinstall).
- A game line that speech-to-text splits into a very short sentence can stay in the captions when the next sentence is a game line too, on Windows and Linux alike (found 2026-12-18 on a GTA VI clip: "Take the money." stayed; the rest of the line went). `gametext.drop_game_lines` decides short sentences in one pass, before their neighbours are settled.

## Still to build (2026-11-28)

- Whole past streams by link: Twitch keeps no past broadcasts now (2026-11-28; it does by 2026-12-22, see "More of the stream than the clip"), and the person has not asked for that to be turned on. They don't want to record the stream on this PC.
- An upload scheduler (wishlist). The person posts by hand for now.

## Trying another cut (2026-12-15)

An unposted first cut can have a private comparison alongside the usual judging. Checking the clip uses the source clock and the same speech models as a regular cut. A small movie of the full source lets the person audition different openings without rendering each one. An analysis and a render each check for offline status before fetching and again after fetching. A trial folder uses local files only. The source fingerprint guards against changing a file between analysis and render.

- **Style** offers Comedy, Chaos, Gameplay, Cinematic, Storytime and Classic. These are editing presets. The four T3 judging styles are still separate. The suggestion uses words, pauses, audio and reaction timing. It cannot tell whether a joke landed. An optional faster pace shortens only stretches that look still and quiet and keeps words, zoom points, the teaser and ending.
- **Opening** offers cold open and available candidates among question, stakes, reaction and surprise. The app keeps the existing start trim and the whole ending. A selected teaser must fit within 180 seconds.
- **Captions** highlights disagreements, uncertain words, timing, possible names, detected speech gaps and proximity to filtered game dialogue. Missing checks are reported. A person can replay, add, correct, emphasize, reposition in time or omit words. Me and Chat are manual colour labels. Remember name writes one local hint for future listens. A hint never substitutes words unconditionally.
- **Zooms** looks for localized changes in the game crop around audio events and across the low-resolution movie. It does not classify objects. A manual point takes priority. Gameplay increases the game panel height. Without a face the full picture stays visible.
- The comparison lives under `cut previews` in the shorts folder, separate from the videos the app judges and the versions T3 delivers. The source preview, transcript and rendered alternatives use local disk space and are outside the daily shorts backup. The ordinary state backup includes the feedback and name hints. A successful new render becomes the displayed alternative. Old videos are retained.
- **Compare cuts** uses the actual first cut for A. The creator can leave without voting. Both cuts need all six scores to vote. The latest vote per first cut replaces that cut's earlier vote in `state/cut-choices.json`. Suggestions appear for options present in at least three comparisons that won at least two thirds of them. The choices were bundled together, so a win cannot establish which option mattered. Try previous winners only affects the open edit. Only an explicit B pick followed by Use B as version 2 promotes a cut. That first file stays on disk. The ordinary judging screen starts fresh, archiving prior scores on the next judging write. Finished, posted and active T3 work are protected.
- **Editing while live** is stored in `state/stream-editing.json`. Full quality retains the existing watcher behaviour. Performance uses one turbo listen without automatic teasers, zooms or leveling. Balanced permits full processing while live when the CPU is more than half idle over a half-second sample and at least 4 GiB of physical memory is available. Unknown status or resource readings use Performance in Balanced mode. This is a starting heuristic. It cannot guarantee frame rates. Offline checks try one queued alternative at a time and never silently switch videos. Explicit manual opening and effect choices still take precedence.

## My style (2026-12-18)

The person kept asking for the same change on every short (fewer zooms, a longer teaser, bigger captions), and each one needed a program change and a release. My style lets them set those themselves, for new shorts only. Why it is built this way: `decisions/2026-12-18-my-style.md`.

- **Where**: the My style button in the window's header opens a panel of 18 settings in ten groups (teaser, reaction zooms, how zooms look, game zooms, dead air, captions, caption font and colour, big text looks, channel name, language). The style is saved in `state\style.json` in the data folder; a missing file is the built-in style, which is today's look exactly.
- **Save** changes new shorts only and says so. **Back to the built-in style** resets it. The history lists each change (what, when, by you or an agent) and **Undo the last change** puts the latest one back. A save made on an old revision (an agent changed it meanwhile) is refused and the panel reloads.
- **Show before and after** renders one of the person's shorts in the draft style next to its current version, under `style preview` in the shorts folder. It is refused while live, except in a trial folder.
- **Shorts keep their look**: each `.txt` has `My style: <revision> <values>`, and remakes, re-edits and cut comparisons use it. A short from before My style counts as the built-in style. **Remake with My style** in a short's panel puts that one short in the current style, as a separate choice.
- **Broken file**: an unreadable file, or one from a newer Clips, is left as it is. The button is marked, the panel says why, Save is off, and shorts use the built-in style.
- **For agents**: `clips-cli style show`, `style set <setting> <value>`, `style reset`, `style undo` (from source: `shorts.py style ...`). `set` refuses a value with the reason and the allowed values, and records the change as made by an agent; only the window records one as yours. In code, `style.set_value(setting, value, by)` is the one call. The "Work on it in T3" task changes My style only after the person agrees to the before and after; the automatic re-edit task never changes it. Neither edits the program for taste.
- **What stays fixed**: the 180 s length, the teaser range of 2 to 4 s, at most 8 s trimmed off the start, the spacing between zooms. A plan's `look`, `hook` or `emphasis` for one short still wins over My style.
- **Shorten pauses** (off by default) cuts still, quiet stretches in the middle of a clip, with a short sound fade at each join, and lists them on the `.txt`'s `Shortened:` and `Cuts:` lines. Words, zoom moments, the teaser and the ending are never cut.
