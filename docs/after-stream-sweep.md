# After-stream sweep

Design proposal · 18 December 2026 · waiting on Kyle's answers

Long recordings of streams pile up on the stream PC faster than anyone clips them, and there is no room for a second copy of each. The sweep would clip each recording soon after the stream ends, so the recording can go once its best moments are shorts. Nothing here is built. Kyle decides how it works, so the questions at the end matter more than the plan.

## Where things stand today

- Twitch keeps no past broadcasts for this channel, and recording the stream on the gaming PC was turned down (`notes/clips.md`, "Still to build" and "Twitch facts").
- The stream PC saves long recordings of each stream. Its graphics card encodes the stream while live and sits idle otherwise. Clips and its window run on the gaming PC.
- A long recording becomes shorts only when it is dropped on the window. Anything over 3 minutes goes to a T3 task that writes a transcript, picks up to 8 moments of 15-60 s and makes each one. A 20-minute recording gave 4 shorts in about 13 minutes on the processor (`notes/clips.md`, "Long videos from the drop area").
- Clips never moves or deletes a recording after clipping it. "Try another cut" keeps a copy of the source and every trial render under `cut previews` for good, and the daily backup skips that folder (`notes/clips.md`, "Trying another cut"; `clips/backup.py` copies only the files directly in `shorts to post`).
- Speech-to-text runs on the processor: about 60-120 s per clip with the careful model, while long videos use the faster model. The graphics card was "left for later" because Clips does not include the libraries it needs (`decisions/2026-12-15-captions-looks-and-zooms.md`).
- First cuts of Twitch clips are moving to a small always-on server with no graphics card, and a saved editing style is being added. The sweep sits beside those: the server handles Twitch clips, and the stream PC handles long recordings while Kyle is offline.

## 1. What Kyle would see

After a stream, nothing to do. An hour or so later (Kyle picks the wait), the best moments of that stream show up in To judge like any other short, each marked with the stream's date. Judging, A/B and Finished work as they do now.

A new **Recordings** list in Activity shows each recording on the stream PC with its date, length, size and one of these labels:

- **Waiting**: the stream just ended or he is live.
- **Clipping**: being swept now.
- **Clipped: safe to delete**, with how many shorts it gave and how much space it frees.
- **Checked: nothing picked**, when the sweep found no moment worth a short. The transcript stays so he can skim it.
- **Kept**: he marked it to stay forever.

Nothing is ever deleted unless Kyle chooses it. He picks one of three settings:

1. **Delete by hand** (the default). He ticks recordings in the list and presses Delete. The window asks once, naming the files and the space freed.
2. **A rule**, such as "delete a clipped recording N days after it was clipped". Before each one goes, the list shows "deletes in 2 days" so he can press Keep. A recording with a short still in To judge is never deleted by the rule.
3. **Never**. The list only shows what could go.

**Rescuing a moment the sweep missed.** Until a recording is deleted, its row has **Add a moment**: he types where it starts and ends (or "around 1:42:00"), and it becomes a short the same way a dropped video's moment does today. **Pick again** asks for fresh moments from the same recording with a note such as "the boss fight near the end". Once a recording is deleted, its moments can't be rescued. Its transcript stays, so he can still see what was said.

## 2. Where each step runs, and why

| Step | Where | Why |
|---|---|---|
| Notice a new recording | Stream PC | The recordings are there. Copying hours of video to the gaming PC first would need the space we are short of. |
| Speech-to-text on the whole recording | Stream PC, graphics card | The card is idle offline, and this is the slow part. |
| Pick the moments | A T3 task, as for dropped videos today | Picking needs judgment; making the short does not (`decisions/0003-shorts-made-by-a-program.md`). It reads the transcript, not the video. |
| Cut and render each short | Stream PC | Only the 15-60 s moment is cut, so the full recording never travels. |
| Judge | Gaming PC window | Unchanged. The finished shorts are copied into `shorts to post` over the same link the daily backup already uses. |

**Nothing runs on the stream PC while Kyle is live.** That card is encoding the stream for every viewer, and a busy stream PC drops frames for all of them. That is why the clip watcher was kept off it (`decisions/2026-11-28-clip-watcher-works-while-live.md`), and why the daily backup already waits while live (`decisions/2026-11-28-clips-backed-up-to-the-stream-pc.md`).

**How it knows he is offline.** Twitch must say the channel is offline (the same check the watcher uses), the streaming program must not be streaming or recording, and the newest recording must have stopped growing. If any of these can't be told, it counts as live and waits. Then it waits the extra time Kyle chose, in case he restarts the stream.

**If he goes live mid-sweep**, it checks once a minute and stops its work within that minute. The recording goes back to Waiting. Shorts already finished stay. The next offline sweep starts that recording's unfinished step again. It never starts a step it can't stop.

## 3. What it takes

- **Speech-to-text on the graphics card.** Clips' speech-to-text library can use an NVIDIA card if NVIDIA's support libraries are installed beside it. Our estimate is 1-2 GB more download, on the stream PC only; we have not measured it. It would speed up the transcript, the slow part. It would not speed up picking or rendering. Graphics-card speech-to-text is usually several times faster than the processor, but we have no measurement on these PCs, and step 1 of the first version would measure it. A card that isn't NVIDIA needs a different plan.
- **Clips on the stream PC**, without its window: the same release, updated the same way, running one scheduled job. Its setup goes in `UPDATES.md` as a step by hand.
- **A way to notice new recordings**: a check every 15 minutes of the one folder Kyle names, for finished video files longer than 3 minutes.
- **Handing shorts to the window**: the gaming PC fetches finished shorts and their `.txt` files over the link it already uses for the backup, then they appear in To judge.
- **One record of what was clipped**, kept on the stream PC beside the recordings it describes. For each recording it holds the size, length, label, moments picked and shorts made. The window reads it and never keeps its own copy, so the two PCs can't disagree. It goes in the daily backup.
- **Cleaning up `cut previews`.** Today it only grows. Proposed: delete a short's previews once that short is posted or set aside for 30 days, and show the folder's size in Activity. This is on the gaming PC and is independent of the rest. It could ship first.

## 4. What could go wrong

- **A deleted recording is gone.** There is no second copy anywhere, and Twitch keeps none. Every delete is Kyle's choice, by hand or by a rule he set, and the rule warns days ahead. A mistake still can't be undone, and Windows' Recycle Bin doesn't free the space, so it can't be the safety net.
- **The pick misses a moment.** The picker reads words and loudness. It can't see a silent play or a funny face. The rescue buttons only work while the recording exists, so a short rule (say, 1 day) makes misses permanent sooner.
- **The disk fills before the sweep runs**, after a long stream or a few days of streaming without a sweep. The sweep can't help if the recording itself failed for lack of space. The list should warn when free space drops below what one usual stream takes.
- **The two PCs disagree** about what was clipped, if the gaming PC is off when shorts are made or the link drops halfway. The one record on the stream PC is the truth. The gaming PC only fetches what is listed there and still missing on its side, so a dropped copy is fetched again on the next try.
- **Duplicates with live clips.** A moment Kyle or chat already clipped on Twitch could be picked again. The picker can be told the times of that stream's Twitch clips and skip them (question 5).
- **The stream PC is busy offline for other reasons**, such as editing or a game. The sweep would run at low priority, but it would still use the card.

## 5. Questions for Kyle

Answer by number. The first answer is what we recommend.

1. **Where does the stream PC save recordings, and in what format?** (a) One folder, one file per stream, in the format the streaming program already uses. (b) Several folders, or split files. (c) Not sure: your agent can check (list below).
2. **How much is there now, and how fast does it grow?** Your agent can measure it (list below). Tell us if a usual stream is longer or shorter than you'd guess.
3. **Do you ever go back to old recordings?** (a) Rarely, so clipped ones can go. (b) Sometimes, for specific streams, so use Keep. (c) Often: keep them all, and the sweep only clips.
4. **Which delete choice do you want?** (a) Delete by hand from the list. (b) A rule: delete N days after clipping (say N). (c) Never.
5. **Do you want the sweep for streams you already clipped live?** (a) Yes, skipping moments already clipped on Twitch. (b) Yes, everything, duplicates and all. (c) No: only streams with no Twitch clips.
6. **How long after a stream should it wait before starting?** (a) 1 hour. (b) Overnight, starting at a time you name. (c) Right away, once offline.
7. **Is the stream PC used for anything else when you're not live?** (a) No, so it can sweep at normal priority. (b) Yes, so run it at low priority. (c) Yes, so only sweep at night.
8. **How many moments per stream?** (a) Up to 8, as for dropped videos. (b) A different number. (c) As many as the picker finds good.

### Facts your agent can gather

Read-only. Your agent first runs your live check and does nothing while you're live. It changes, moves, opens and deletes nothing, and reports numbers only: no folder names, file names or paths in anything posted to GitHub.

1. On the stream PC: the folder the streaming program saves recordings to (tell Kyle, not GitHub), the recording format and whether a stream is one file or several.
2. In that folder: how many recordings there are, their total size, the oldest and newest dates, and the size and length of the three most recent.
3. Free and total space on the disk that holds them, and on the gaming PC's disk that holds `shorts to post`.
4. The graphics card on each PC: maker, model and video memory, and the driver version.
5. The size of `shorts to post\cut previews` on the gaming PC.

## 6. Smallest first version

1. Clean up `cut previews` on the gaming PC (section 3). It is independent and frees space at once.
2. On the stream PC, while offline only: notice new recordings, make the transcript on the processor, have the T3 task pick moments, cut them, and copy the shorts to the gaming PC's To judge.
3. The Recordings list with labels, sizes, Add a moment, and **delete by hand only**.

Deliberately left out of the first version:

- **The graphics card.** The processor is free offline too. At the measured rate (20 minutes in about 13), a 3-hour stream would take roughly 2 hours. That is a guess from one measurement, and it is fine overnight. Add the card once the first version has measured real streams, so the speed-up is a number, not a hope.
- **Delete rules.** Hand deletion first, until Kyle trusts what the sweep picks.
- **Skipping moments already clipped on Twitch**, unless question 5 says it matters.
- **Any backup of the recordings themselves.** Not without Kyle.
