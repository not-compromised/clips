# After-stream sweep

Design proposal · 18 December 2026 · waiting on the streamer's answers

Long recordings of streams pile up on the stream PC faster than anyone clips them, and there is no room for a second copy of each. The sweep would clip each recording soon after the stream ends, so the recording can go once its best moments are shorts. Nothing here is built. The streamer decides how it works, so the questions in section 5 matter more than the plan.

## Where things stand today

- Twitch keeps no past broadcasts for this channel, and recording the stream on the gaming PC was turned down (`notes/clips.md`, "Twitch facts" and "Still to build").
- The stream PC saves long recordings of each stream. Its graphics card encodes the stream while live and sits idle otherwise. Clips and its window run on the gaming PC.
- A long recording becomes shorts only when it is dropped on the window. Anything over 3 minutes goes to a T3 task that writes a transcript, picks up to 8 moments of 15-60 s and makes each. A 20-minute recording gave 4 shorts in about 13 minutes on the gaming PC's processor, picking included (`notes/clips.md`, "Long videos from the drop area").
- Clips never moves or deletes a recording. Every later version of a short (Send for changes, Try another cut) is cut again from the recording named in the short's `.txt`, so it must still exist on the PC doing the work (`source_of` in `clips/shorts.py`).
- "Try another cut" keeps a small preview copy of the source and every trial render under `cut previews` for good, and the daily backup skips that folder (`notes/clips.md`, "Trying another cut"; `clips/backup.py` copies only the files directly in `shorts to post`).
- Speech-to-text runs on the processor. The graphics card was "left for later" because Clips does not include the libraries it needs (`decisions/2026-12-15-captions-looks-and-zooms.md`).
- First cuts of Twitch clips are moving to a small always-on server with no graphics card, and a saved editing style is being added. The sweep sits beside those: the server handles Twitch clips, and the stream PC handles long recordings while the streamer is offline. Swept shorts would use the saved style like any other.

## 1. What the streamer would see

After a stream, nothing to do. Some time later (he picks the wait), the best moments show up in To judge like any other short, marked with the stream's date. Judging, A/B and Finished work as they do now, because each short keeps its own piece of the recording (section 3).

A new **Recordings** list in Activity shows each recording with its date, length, size and a label: **Waiting** (just ended, or he is live), **Clipping**, **Clipped: safe to delete** (with how many shorts it gave and the space it frees), **Checked: nothing picked** (the transcript stays so he can skim it), or **Kept** (he marked it to stay).

Nothing is deleted unless he chooses it. He picks one setting:

1. **Delete by hand.** He ticks recordings and presses Delete. The window asks once, naming the space freed.
2. **A rule**, such as "delete a clipped recording N days after clipping". The list shows "deletes in 2 days" first, so he can press Keep.
3. **Never.** The list only shows what could go.

**Rescuing a missed moment.** Until a recording is deleted, its row has **Add a moment** (type where it starts and ends) and **Pick again** (fresh picks, with a note such as "the boss fight near the end"). After it is deleted, only its transcript remains.

## 2. Where each step runs, and why

1. **The stream PC** notices a finished recording, writes its transcript, and later cuts the chosen moments into shorts. The recordings are there, and only the short pieces ever travel.
2. **A T3 task on the gaming PC**, where T3 and the drop task already run, picks the moments from the transcript, which is plain text. Picking needs judgment; making the short does not (`decisions/0003-shorts-made-by-a-program.md`). It writes the chosen times back for the stream PC to cut.
3. **The gaming PC** fetches the finished shorts into To judge over the same link the daily backup uses.

**Nothing heavy runs on the stream PC while he is live.** Its card is encoding the stream for every viewer, and a busy stream PC drops frames for all of them. That is why the clip watcher was kept off it (`decisions/2026-11-28-clip-watcher-works-while-live.md`), and why the daily backup waits while live (`decisions/2026-11-28-clips-backed-up-to-the-stream-pc.md`). The gaming PC's fetches wait too.

**How it knows he is offline.** The streaming program must not be streaming or recording, Twitch must say the channel is offline (the watcher's check), and the newest recording must have stopped growing. If any of these can't be told, it counts as live. Then it waits the extra time he chose, in case he restarts.

**If he goes live mid-sweep**, the sweep checks the streaming program every few seconds and stops its work. A minute of work overlapping the start of a stream is the risk to design out. Whether the streaming program can be asked that quickly is not yet known (fact 6 below). The recording goes back to Waiting, finished shorts stay, and the unfinished step starts again next time.

## 3. What it takes

- **Graphics-card speech-to-text** on the stream PC. Clips' speech-to-text library can use an NVIDIA card with NVIDIA's support libraries installed beside it. Our estimate is a 1-2 GB extra download; we have not measured it. It would speed up the transcript, which is the slow part, and nothing else. Graphics cards are usually several times faster at this than processors, but there is no measurement on these PCs. A card that isn't NVIDIA needs a different plan.
- **Clips on the stream PC without its window.** Today an update goes in only when the window opens or on Restart now (`decisions/2026-12-04-clips-installs-and-updates-itself.md`), so a window-less copy would never update. It needs its own rule: put a downloaded update in at the start of a sweep, when nothing is running. Its setup is a step by hand in `UPDATES.md`.
- **Noticing new recordings**: a check every 15 minutes of the one folder he names, for finished videos over 3 minutes.
- **Each short keeps its own piece.** Alongside each short, the gaming PC keeps the moment plus a margin either side (say 30 s), and the short's `.txt` names that piece as its source. Re-edits and Try another cut then work after the recording is gone, within that margin. A recording is "safe to delete" only once every short from it has its piece.
- **One record of what was clipped**, on the stream PC beside the recordings: size, length, label, moments, shorts. The gaming PC keeps a read-only copy for the window, so the list shows while the stream PC is busy or off, and that copy goes in the daily backup.
- **`cut previews`** only grows today. It is a separate question (question 8), not part of the sweep.

## 4. What could go wrong

- **A deleted recording is gone.** Twitch keeps no copy. The Recycle Bin doesn't free the space, so it can't be the safety net.
- **The pick misses a moment.** The picker reads words and loudness, not silent plays or faces. A short delete rule makes misses permanent sooner.
- **Shorts can't grow past their piece.** Once a recording is deleted, a re-edit can't reach further than the kept margin.
- **The disk fills before the sweep runs.** The daily backup of shorts also lands on the stream PC, and grows. The list should warn when free space drops below one usual stream.
- **The two PCs disagree** if the gaming PC is off or the link drops halfway. The stream PC's record is the truth. The gaming PC fetches whatever is listed there and missing here, so a dropped copy is fetched again next time.
- **Duplicates with live clips.** A moment already clipped on Twitch may be picked again (question 5).

## 5. Questions for the streamer

Answer by number. The first answer is what we recommend.

1. **Where are recordings saved, and in what format?** (a) One folder, one file per stream. (b) Several folders, or split files. (c) Not sure: your agent can check. Tell the folder to your agent or the owner, never on GitHub.
2. **Do you ever go back to old recordings?** (a) Rarely, so clipped ones can go. (b) Sometimes, so use Keep. (c) Often: keep them all, and the sweep only clips.
3. **Which delete choice?** (a) Delete by hand. (b) A rule: N days after clipping (say N). (c) Never.
4. **How long after a stream should it start?** (a) 1 hour. (b) Overnight, from a time you name. (c) Right away, once offline.
5. **Streams you already clipped live?** (a) Sweep them, skipping moments already clipped on Twitch. (b) Sweep everything, duplicates and all. (c) Only streams with no Twitch clips.
6. **Is the stream PC used for anything else when you're not live?** (a) Yes or sometimes: sweep at low priority. (b) No: normal priority. (c) Yes: only at night.
7. **How many moments per stream?** (a) Up to 8, as for dropped videos. (b) Another number. (c) As many as look good.
8. **`cut previews` on the gaming PC?** (a) Show its size in Activity and delete by hand. (b) Delete a short's previews 30 days after it is posted. (c) Leave it.

### Facts your agent can gather

Read-only, on each PC. Your agent first runs your live check and does nothing while you're live. It changes, moves, opens and deletes nothing, and reports numbers only: no folder names, file names or paths on GitHub.

1. Where the streaming program saves recordings (tell the streamer, not GitHub), in what format, and whether one stream is one file or several.
2. How many recordings there are, their total size, the oldest and newest dates, and the size and length of the three most recent.
3. Free and total space on the disk with the recordings, and how big the Clips backup folder on that disk is.
4. Free and total space on the gaming PC's disk with `shorts to post`, and the size of its `cut previews`.
5. The graphics card on each PC: maker, model, video memory and driver version.
6. Whether the streaming program can tell other programs it is streaming or recording (for example a built-in remote-control setting), and whether that is turned on. Report only yes or no.

## 6. Smallest first version

1. On the stream PC, while offline only: notice new recordings and write transcripts on the processor. The T3 task on the gaming PC picks moments, the stream PC cuts them, and the gaming PC fetches the shorts and their pieces into To judge.
2. The Recordings list with labels, sizes, Add a moment, and **delete by hand only**.

Left out on purpose:

- **The graphics card.** The processor is free offline too. Scaling the one measurement (20 minutes in about 13, on the other PC's processor, picking included), a 3-hour stream might take around 2 hours. That is a guess, and fine overnight. Add the card once real streams are measured.
- **Delete rules**, until the streamer trusts the picks.
- **Skipping moments already clipped on Twitch.** Until then a duplicate can be set aside.
- **Any backup of the recordings themselves.** Not without the streamer.
