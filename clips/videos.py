"""A stream's best moments as one horizontal video, to post on YouTube by hand.

    shorts.py video list                       the channel's saved broadcasts on Twitch
    shorts.py video make <broadcast> [--out <folder>] [--minutes N] [--moments 812.5,2204]
                                               one video of that broadcast's best moments, in order

<broadcast> is a Twitch broadcast link (twitch.tv/videos/123) or its number. The video, a .txt of what is in
it and a .moments.json of every moment looked at go into <folder> ("videos to post" if left out). --moments
makes the next version of a video already there from the moments named, by where each starts in the stream.
The watcher makes one after every stream (after_stream). Nothing is posted. Never made while live, and
stopped when the person goes live. See ..\\notes\\clips.md, "Videos".
"""
import argparse
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

import numpy as np

import emphasis
import locks
import shorts

# The person, 2026-12-25: full-length videos for YouTube from the Twitch broadcasts, the way Clips makes
# shorts from clips. Of three kinds they chose "best moments": one stream becomes one video of about 8 to
# 20 minutes, the funniest and biggest moments in order, the quiet parts cut out
# (decisions/2026-12-25-videos-of-a-streams-best-moments.md).
SHORTEST = 8 * 60.0   # seconds: what a video aims for at least...
LONGEST = 20 * 60.0   # ...and at most
SHARE = 0.06          # of the stream, between those: 5 hours gives 18 minutes
W, H, FPS = 1920, 1080, 60

RATE = 16000
STEP = 0.5            # seconds per measurement of the stream's sound
BLOCK = 60            # seconds of sound worked through at a time: ten hours never sit in memory at once
USUAL_OVER = 300.0    # the usual talking level is taken over stretches this long: games differ in loudness
LIFT_FROM = 3.0       # dB above the usual talking level where a voice counts as raised...
LIFT_MOST = 15.0      # ...and where louder stops counting for more: one bang is not ten laughs
HEAT_OVER = 20.0      # seconds a moment's raised voices are averaged over: a laugh that lasts beats a shout
HEAT_APART = 60.0     # seconds between two moments found by their sound alone
HEAT_FLOOR = 95       # of the stream's raised stretches, the loudest 5 in 100 are moments worth a look
CLIP_JOIN = 5.0       # clips this close together are one moment
CLIP_WORTH = 2.0      # what a clip adds to a moment's score: someone pressing Clip beats any measurement
CLIP_MORE = 0.5       # and each further clip of the same moment
LEAD_MOST = 10.0      # seconds of lead-up kept before a moment, from a sentence's start: a clip is the half
                      # minute before someone pressed Clip, so it already holds most of its own lead-up
AFTER_MOST = 10.0     # and of what carries on after it: the laughing after the button was pressed
KEEP_JOIN = 6.0       # kept moments closer together than this play as one, with what is between them
QUIET_LEAD = 2.0      # seconds shown before things pick up, in a moment or after a cut in it: "the quiet parts cut out"
QUIET_TAIL = 1.5      # and after they die down
QUIET_CUT = 1.5       # quiet is cut only where at least this much of it goes: so 5 s of it or more becomes 3.5.
                      # From 7 s on, three pauses of 6 to 7 s stayed in and were each too quiet (2026-12-25)
TALK_UNDER = 12.0     # dB under the usual talking level where "talk" is a murmur or the detector's guess, not
                      # something to hear. In 3 h 50 min no 5 s of real talking was all that quiet, and at 10 dB
                      # three were (2026-12-25). Counted as talk, a murmur left a 5.8 s pause in
JOIN_FADE = 0.01      # seconds the sound fades across a cut inside a moment (the picture just cuts): no click
PICKS_UP_OVER = 8.0   # things have picked up where, over this many seconds...
PICKS_UP_SHARE = 0.3  # ...there is something to hear this much of the time
TEASER = 8.0          # seconds of the best moment shown first, when an opening is asked for (see make_video)
FADE = 0.15           # seconds each moment fades from and to black, so a cut reads as "later", not a glitch

# The sound. The person, 2026-12-25, for every video: "I want the audio levels mixed and mastered
# professionally. I don't want it sounding too loud, too quiet in any parts." So, in this order: every
# stretch of talk in every moment is moved toward one speaking level for the whole video (the leveller
# shorts use, emphasis.level_audio); whatever still stays well above the talk (a blast, a scream into the
# mic) is brought most of the way back; the mix is then heard through a loudness meter, and a whole moment
# quieter than the rest is turned up, and 3 seconds still too far over the rest are turned down (ride);
# the whole is set to the loudness YouTube plays at, under a limiter; and the finished file is measured,
# with the numbers written beside the video (sound_faults). Nothing is turned up between sentences alone:
# quiet that lasts is cut instead (tightened), so no hiss or game hum is pumped up in the pauses.
SOUND_RATE = emphasis.RATE  # samples a second of the finished sound, two channels
SAMPLES = SOUND_RATE // FPS  # of sound for each picture, so sound and picture stay together to the sample
OVER_TALK = 4.0       # dB above the usual talking level that a sound may stay
TAME = 0.9            # how much of what is over that is taken away. At 6 dB and 0.75 four seconds of
                      # screaming still came out 6 dB over the video's own loudness (2026-12-25)
CEILING = 0.7         # the limiter's ceiling, -3.1 dB: the finished file's true peak then stays under -1 dB.
                      # The sound's encoding adds to it: at -1.5 dB the finished file peaked at -0.8, at -2.5
                      # at -1.2 (2026-12-25)
LOUDNESS = -14.0      # LUFS: what YouTube plays at. Louder is turned down by YouTube, quieter stays quiet
LOUDNESS_WITHIN = 1.0  # how far the finished video may be off that
PEAK_MOST = -1.0      # dB: the loudest true peak a finished video may have
LOUD_OVER = 5.0       # dB over the video's own loudness that 3 seconds of it may be before they are too loud
                      # (what EBU R 128 s1 allows a short programme)
LOUD_FOR = 1.0        # seconds that has to last to count
RIDE_OVER = 3.5       # dB over the mix's own loudness that 3 seconds of it may be before they are turned down
                      # to it. The meter hears a scream or a blast as louder than its level says: tamed to
                      # 4 dB over the talk, one still read 6.1 dB over the video (2026-12-25)
RIDE_SLOPE = 1.0      # seconds the turning down and back up takes: a hand on a fader, not a jump
METER_OVER = 3.0      # seconds each of the meter's readings covers: the 3 seconds up to its time
METER_STEP = 0.1      # seconds between its readings
QUIET_UNDER = 10.0    # dB under it that counts as too quiet...
QUIET_FOR = 6.0       # ...when it lasts this long: a pause between sentences is not a fault
MOMENT_UNDER = 1.0    # dB under the mix's own loudness that a whole moment may be before it is turned up to it.
                      # Its talk can be at the right level and the moment still quiet, when little is said in
                      # it: one of 15 s came out 4.2 dB under the rest, another 2.7 (the review, 2026-12-25)
MOMENT_UP = 4.0       # dB a moment is turned up by at most. Never down: what is too loud in it is already tamed
MOMENT_WITHIN = 3.0   # dB a whole moment of a finished video may be off the rest...
MOMENT_LEAST = 8.0    # ...when it is at least this long: a few seconds are no measure of a moment

FOLDER = None         # where the videos go; None: "videos to post" beside "shorts to post" (folder())
RECORDS = None        # which streams have their video, and the switch (records()); None: videos.json in the state folder
ROOM = 10 * 10 ** 9   # bytes free before one is made: up to 3 GB of video, and 2 to 3 GB of work files
LEAST_STREAM = 60 * 60.0  # seconds: a shorter stream gets no video by itself ("very short streams are skipped").
                      # The person's saved streams were 2 and 19 minutes or 1.5 hours and more (2026-12-25)
LEAST_GAME = 30 * 60.0   # seconds a game is played before its clips decide what the video is of (main_chapter)
SETTLE = dt.timedelta(minutes=30)  # after a stream ends, before its video: Twitch mutes music and the last
                      # clips are made in that time
RETRY_AFTER = dt.timedelta(hours=1)
ASK_LIVE = 30         # seconds between asking Twitch whether the person went live while one is made
ASK_AGAIN = 5         # and when it didn't answer: one lost answer is not the end of a video...
UNSURE_MOST = 3       # ...and this many in a row are: a video is never made when it can't be told
SOUND_LIMIT = 1800.0  # seconds fetching a stream's sound may take (a fifth of the stream when that is more)

VIDEO_LINK = re.compile(r"^(?:(?:https?://)?(?:www\.|m\.)?twitch\.tv/videos/|v)?(\d+)(?:[?#].*)?$", re.I)


def folder():
    return FOLDER or os.path.join(os.path.dirname(shorts.OUT_DIR), "videos to post")


def records_path():
    return RECORDS or os.path.join(shorts.STATE, "videos.json")


def guard_path():
    """Held while a video is made. lock_path() only says which process makes it."""
    return os.path.join(shorts.STATE, "video-guard.lock")


def lock_path():
    """One video at a time on this PC, from the window, a trial or the watcher."""
    return os.path.join(shorts.STATE, "video.lock")


class WentLive(RuntimeError):
    """The person is live, or it can't be told: no video now, and it doesn't count as a try."""


class NothingToKeep(RuntimeError):
    """The stream has no moment worth a video. Trying again would find the same."""


class NotNow(RuntimeError):
    """Something on this PC is in the way (no room, another video being made): not a try either."""


def broadcast_id(text):
    """The broadcast's number from a Twitch link (twitch.tv/videos/123), v123 or 123; None for anything else."""
    m = VIDEO_LINK.match((text or "").strip())
    return m.group(1) if m else None


def clock(seconds):
    """1:02:03 or 2:03, as YouTube writes a time in a description."""
    s = int(seconds)
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


# ---------------------------------------------------------------- Twitch

def local_date(created):
    return dt.datetime.fromisoformat(created.replace("Z", "+00:00")).astimezone().date().isoformat()


def ended(created, length):
    return dt.datetime.fromisoformat(created.replace("Z", "+00:00")) + dt.timedelta(seconds=length)


def saved_broadcasts():
    """The channel's broadcasts Twitch still has, newest first."""
    d = shorts.gql('query{ user(login:"%s"){ videos(first:50, type:ARCHIVE, sort:TIME){ edges{ node{ '
                   'id title lengthSeconds createdAt status game{ name } } } } } }' % shorts.CHANNEL, strict=True)
    return [{"video": n["id"], "title": n["title"] or "", "length": float(n["lengthSeconds"] or 0),
             "date": local_date(n["createdAt"]), "game": (n.get("game") or {}).get("name") or "",
             "ended": ended(n["createdAt"], float(n["lengthSeconds"] or 0)), "live": n.get("status") == "RECORDING"}
            for n in (e["node"] for e in ((d["user"] or {}).get("videos") or {}).get("edges") or [])]


def clips_of(video):
    """Every clip made from a broadcast, as where it sits in it. Twitch says where each clip ends."""
    out, after = [], ""
    while True:
        d = shorts.gql('query{ video(id:"%s"){ clips(first:100%s){ pageInfo{ hasNextPage } edges{ cursor node{ '
                       'slug title durationSeconds videoOffsetSeconds curator{ login } } } } } }'
                       % (video, f', after:"{after}"' if after else ""), strict=True)
        page = ((d.get("video") or {}).get("clips")) or {}
        edges = page.get("edges") or []
        for e in edges:
            n, after = e["node"], e["cursor"]
            if n.get("videoOffsetSeconds") is None:
                continue
            end = float(n["videoOffsetSeconds"])
            out.append({"slug": n["slug"], "title": n["title"] or "", "by": (n.get("curator") or {}).get("login") or "",
                        "start": max(0.0, end - float(n["durationSeconds"] or 30)), "end": end})
        if not edges or not (page.get("pageInfo") or {}).get("hasNextPage") or not after:
            return sorted(out, key=lambda c: c["start"])


def about(video):
    """What Twitch says of one saved broadcast: its title, length, the games played in it (chapters), the
    stretches Twitch muted, and the clips made from it."""
    d = shorts.gql('query{ video(id:"%s"){ id title lengthSeconds createdAt status game{ name } '
                   'muteInfo{ mutedSegmentConnection{ nodes{ offset duration } } } '
                   'moments(momentRequestType: VIDEO_CHAPTER_MARKERS){ edges{ node{ positionMilliseconds '
                   'durationMilliseconds description type } } } } }' % video, strict=True)
    v = d.get("video")
    if not v:
        raise RuntimeError("Twitch has no saved broadcast with that number. It keeps a broadcast about two weeks.")
    length = float(v["lengthSeconds"] or 0)
    chapters = [{"start": n["positionMilliseconds"] / 1000, "game": n.get("description") or "",
                 "end": min(length, (n["positionMilliseconds"] + n["durationMilliseconds"]) / 1000)}
                for n in (e["node"] for e in (v.get("moments") or {}).get("edges") or [])
                if n.get("type") == "GAME_CHANGE"]
    game = (v.get("game") or {}).get("name") or ""
    muted = [(float(n["offset"]), float(n["offset"]) + float(n["duration"]))
             for n in (((v.get("muteInfo") or {}).get("mutedSegmentConnection") or {}).get("nodes") or [])]
    return {"video": str(v["id"]), "title": v["title"] or "", "length": length, "date": local_date(v["createdAt"]),
            "game": game, "live": v.get("status") == "RECORDING", "muted": muted, "clips": clips_of(video),
            "chapters": chapters or [{"start": 0.0, "end": length, "game": game}]}


def main_chapter(stream, around=None):
    """The game a video is of: the one with the most clipped moments, and of those the one played longest.
    One game, because its title names one, and moments of another at the end would be a different video. Clips
    first, because they say where the best moments are: the longest game alone skipped the clipped one in 3 of
    the 5 saved streams with more than one game (2026-12-25). A game played under LEAST_GAME comes last.
    around: a second of the stream, for the game played then (a video made again stays with its game)."""
    if around is not None:
        for c in stream["chapters"]:
            if c["start"] <= around < c["end"]:
                return c

    def worth(c):
        long = c["end"] - c["start"]
        return long >= LEAST_GAME, len(clip_moments(stream["clips"], (c["start"], c["end"]))), long
    return max(stream["chapters"], key=worth)


# ---------------------------------------------------------------- listening to the whole stream

def fetch_sound(video, length=0.0):
    """The broadcast's sound alone (about 100 MB an hour), into the work folder. length: the broadcast's, in
    seconds, which says how long fetching it may take."""
    os.makedirs(shorts.WORK, exist_ok=True)
    out = os.path.join(shorts.WORK, f"{video}.sound.{os.getpid()}.mp4")
    if os.path.exists(out):
        os.remove(out)
    try:
        shorts.run([shorts.tool("yt-dlp"), "--no-warnings", "--no-part", "-N", "4",
                    "--ffmpeg-location", os.path.dirname(shorts.tool("ffmpeg")),
                    "-f", "Audio_Only/bestaudio/worst", "-o", out, f"https://www.twitch.tv/videos/{video}"],
                   limit=max(SOUND_LIMIT, length / 5))
    except BaseException:
        for name in os.listdir(shorts.WORK):  # and the pieces it was fetched in
            if name.startswith(f"{video}.sound.{os.getpid()}."):
                shorts.remove(os.path.join(shorts.WORK, name))
        raise
    if not os.path.exists(out):
        raise RuntimeError("Twitch gave none of the broadcast's sound")
    return out


def speech_in(audio):
    """(start, end) seconds of talk in 16 kHz sound, by the detector shorts use (shorts.speech_parts)."""
    return shorts.speech_parts(audio)


def sound_profile(path, start=0.0, end=None):
    """How loud the sound is every STEP (dB), and where someone talks [(start, end)], from `start` to `end`
    seconds of a file. Times count from the file's own start. Worked through a minute at a time."""
    cut = ["-ss", f"{start:.3f}"] + (["-t", f"{end - start:.3f}"] if end is not None else [])
    win, size = int(RATE * STEP), RATE * BLOCK * 4
    levels, speech, at = [], [], start
    with tempfile.TemporaryFile() as errors:
        p = subprocess.Popen([shorts.tool("ffmpeg"), "-v", "error", *cut, "-i", path, "-vn", "-ac", "1",
                              "-ar", str(RATE), "-f", "f32le", "-"], stdout=subprocess.PIPE, stderr=errors,
                             creationflags=shorts.NO_WINDOW)
        try:
            while True:
                if shorts.KEEP_GOING:
                    shorts.KEEP_GOING()
                raw = p.stdout.read(size)
                audio = np.frombuffer(raw[:len(raw) // 4 * 4], np.float32)
                if audio.size >= win:
                    whole = audio[:audio.size // win * win].reshape(-1, win)
                    levels.append(20 * np.log10(np.sqrt(np.mean(whole.astype(np.float64) ** 2, axis=1)) + 1e-9))
                    for a, b in speech_in(audio):
                        if speech and at + a - speech[-1][1] <= 0.3:  # one stretch of talk across two minutes
                            speech[-1] = (speech[-1][0], at + b)
                        else:
                            speech.append((at + a, at + b))
                at += audio.size / RATE
                if len(raw) < size:
                    break
        except BaseException:
            p.kill()
            p.stdout.close()
            p.wait()
            raise
        else:
            p.stdout.close()
            if p.wait() != 0:
                errors.seek(0)
                raise RuntimeError("FFmpeg could not read the sound: "
                                   + errors.read().decode("utf-8", "replace").strip()[-400:])
    lead = np.full(int(round(start / STEP)), -120.0)  # so the k-th value is at k * STEP seconds of the file
    return np.concatenate([lead] + levels).astype(np.float32), speech


def talking(speech, n, step=STEP):
    """True for each step someone talks in."""
    out = np.zeros(n, bool)
    for a, b in speech:
        out[max(0, int(a / step)):min(n, int(np.ceil(b / step)))] = True
    return out


def usual_level(db, talk, step=STEP):
    """The level people usually talk at, for each step: the median of the talking around it. A quiet game
    and a loud one in the same stream each get their own."""
    n, size = len(db), max(1, int(USUAL_OVER / step))
    whole = float(np.median(db[talk])) if talk.any() else (float(np.median(db)) if n else 0.0)
    out = np.full(n, whole, np.float32)
    for k in range(0, n, size):
        a, b = max(0, k - size), min(n, k + 2 * size)  # this stretch and the ones either side of it
        here = db[a:b][talk[a:b]]
        if here.size >= 40:
            out[k:k + size] = float(np.median(here))
    return out


def heat(db, speech, step=STEP):
    """(heat, lift) for each step. lift: how far the sound is above the usual talking level, where someone
    talks or within a second of it (a laugh, a scream), nothing elsewhere: game noise alone is not a
    moment. heat: lift averaged over HEAT_OVER seconds around the step, so raised voices that go on count
    for more than one loud second."""
    n = len(db)
    if not n:
        return np.zeros(0, np.float32), np.zeros(0, np.float32)
    talk = talking(speech, n, step)
    near, reach = talk.copy(), max(1, int(round(1.0 / step)))
    for k in range(1, reach + 1):
        near[k:] |= talk[:-k]
        near[:-k] |= talk[k:]
    lift = np.where(near, np.clip(db - usual_level(db, talk, step) - LIFT_FROM, 0, LIFT_MOST), 0).astype(np.float32)
    size = max(1, int(round(HEAT_OVER / step)))
    return np.convolve(lift, np.ones(size) / size, "same").astype(np.float32), lift


# ---------------------------------------------------------------- which moments

def clip_moments(clips, within=None):
    """The clips made from the stream as moments: clips that overlap, or sit within CLIP_JOIN seconds of
    each other, are one moment. within: (start, end), only clips wholly inside it."""
    out = []
    for c in sorted(clips, key=lambda c: c["start"]):
        if within and not (within[0] <= c["start"] and c["end"] <= within[1]):
            continue
        if out and c["start"] <= out[-1]["end"] + CLIP_JOIN:
            out[-1]["end"] = max(out[-1]["end"], c["end"])
            out[-1]["clips"].append(c["slug"])
        else:
            out.append({"start": c["start"], "end": c["end"], "clips": [c["slug"]]})
    return out


def heat_moments(hot, taken, within=None, step=STEP):
    """Moments nobody clipped, found by their sound: the hottest stretches of the stream, HEAT_APART apart,
    that touch no moment in `taken`. Each is HEAT_OVER seconds around its peak."""
    raised = hot[hot > 0]
    if not raised.size:
        return []
    floor, half = float(np.percentile(raised, HEAT_FLOOR)), HEAT_OVER / 2
    lo, hi = within or (0.0, len(hot) * step)
    spans = [(m["start"], m["end"]) for m in taken]
    out = []
    for k in np.argsort(hot)[::-1]:
        if hot[k] < floor:
            break
        t = k * step
        a, b = t - half, t + half
        if a < lo or b > hi:
            continue
        if any(a < y + HEAT_APART and x - HEAT_APART < b for x, y in spans):
            continue
        spans.append((a, b))
        out.append({"start": round(a, 3), "end": round(b, 3), "clips": []})
    return sorted(out, key=lambda m: m["start"])


def score(moment, hot, scale, step=STEP):
    """How much a moment is worth: its hottest point against the stream's own scale, and more when someone
    clipped it."""
    a, b = int(moment["start"] / step), max(int(moment["start"] / step) + 1, int(np.ceil(moment["end"] / step)))
    peak = float(hot[a:b].max()) if hot[a:b].size else 0.0
    clipped = (CLIP_WORTH + CLIP_MORE * (len(moment["clips"]) - 1)) if moment["clips"] else 0.0
    # The sound never counts for as much as one clip. Of the four hottest moments nobody clipped in a
    # 4-hour stream, three were ordinary talk said loudly (2026-12-25); every clipped one was a moment.
    return round(clipped + min(peak / scale, CLIP_WORTH - 0.01), 3)


def shaped(moment, speech, sound, limits):
    """The moment with its lead-up and what carries on after it, as a short of a clip keeps them
    (shorts.plan_span): back to the pause before the talk that runs into it, on to the pause after it. Here
    at most LEAD_MOST before and AFTER_MOST after, the lead-up starting at a sentence.
    sound(a, b): 16 kHz samples of the stream from a to b. limits: (start, end) it must stay inside."""
    lo, hi = limits
    a = max(lo, moment["start"] - shorts.FOOTAGE_BEFORE)
    b = min(hi, moment["end"] + shorts.FOOTAGE_AFTER)
    near = [(max(x, a) - a, min(y, b) - a) for x, y in speech if y > a and x < b]
    start, end = shorts.plan_span(sound(a, b), near, [], b - a, (moment["start"] - a, moment["end"] - a), trim=False)
    start, end = start + a, end + a
    if start < moment["start"] - LEAD_MOST:  # too much lead-up: from the first sentence that starts late enough
        later = [x for x, _ in speech if moment["start"] - LEAD_MOST <= x - shorts.CONTEXT_LEAD <= moment["start"]]
        start = (min(later) - shorts.CONTEXT_LEAD) if later else moment["start"]
    end = min(end, moment["end"] + AFTER_MOST)
    return dict(moment, start=round(max(lo, start), 3), end=round(min(hi, end), 3),
                core=(moment["start"], moment["end"]))


def heard(db, speech, step=STEP):
    """True for each step with something to hear: talk, or sound raised above the usual talking level (a
    scream, a blast). Quiet game sound with nobody talking is not, and neither is "talk" more than
    TALK_UNDER below the usual talking level."""
    talk = talking(speech, len(db), step)
    return (talk & (db > usual_level(db, talk, step) - TALK_UNDER)) | (heat(db, speech, step)[1] > 0)


def tightened(moment, busy, step=STEP):
    """The moment with its quiet cut out: "parts", the stretches of it that are shown [(start, end)], and
    its start and end moved in to the first and last of them. A clip is the half minute before someone
    pressed Clip. It often starts with 15 to 25 s of nothing (sneaking, walking) before it picks up, and
    can go dead in the middle (2026-12-25), and the person wants no part of a video too quiet.
    A part starts QUIET_LEAD before things pick up and ends QUIET_TAIL after they die down, where "picked
    up" is something to hear (heard) for PICKS_UP_SHARE of PICKS_UP_OVER seconds: a word on its own in the
    quiet is not that. Quiet is only cut where at least QUIET_CUT of it goes. A moment that never picks up
    has no parts: there is nothing in it to hear."""
    a, b = int(moment["start"] / step), min(len(busy), int(np.ceil(moment["end"] / step)))
    inside = busy[a:b]
    n = min(len(inside), int(round(PICKS_UP_OVER / step)))
    alive = np.zeros(len(inside), bool)
    if n:
        share = np.convolve(inside.astype(float), np.ones(n) / n, "valid")  # of the n steps from each step on
        for k in np.flatnonzero(share >= PICKS_UP_SHARE - 1e-9):
            alive[k:k + n] = True
    sounds = np.flatnonzero(inside & alive)  # what is heard while things are picked up
    if not sounds.size:
        return dict(moment, parts=[])
    most = (QUIET_LEAD + QUIET_TAIL + QUIET_CUT) / step  # steps of quiet that are worth cutting
    parts = []
    for group in np.split(sounds, np.flatnonzero(np.diff(sounds) - 1 >= most) + 1):
        parts.append((round(max(moment["start"], (a + group[0]) * step - QUIET_LEAD), 3),
                      round(min(moment["end"], (a + group[-1] + 1) * step + QUIET_TAIL), 3)))
    return dict(moment, start=parts[0][0], end=parts[-1][1], parts=parts)


def shown(moment):
    """Seconds of a moment that are shown: its parts."""
    return sum(y - x for x, y in moment["parts"])


def aim(length, minutes=None):
    """Seconds a video of a stream this long aims for."""
    if minutes:
        return float(minutes) * 60
    return min(LONGEST, max(SHORTEST, length * SHARE))


def pick(moments, target):
    """The moments a video keeps: the best first until it is `target` seconds long, then put back in the
    order they happened. One that would overshoot is passed over for a shorter one, and one with nothing
    to hear in it (no parts) is never kept. Kept moments that run into each other, or are less than
    KEEP_JOIN apart, become one with the seconds between them: a fade to black and back over a 2-second gap
    looks like a fault."""
    kept, total = [], 0.0
    for m in sorted(moments, key=lambda m: (-m["score"], m["start"])):
        if m["parts"] and total + shown(m) <= target + 20:
            kept.append(m)
            total += shown(m)
    return joined(kept)


def joined(kept, left_out=()):
    """Moments in the order they happened. Ones that run into each other, or are less than KEEP_JOIN apart,
    are one with what is between them, unless a moment left out by hand is there. No second of the stream is in
    it twice, however they overlap."""
    out = []
    for m in sorted(kept, key=lambda m: m["start"]):
        if out and (m["start"] <= out[-1]["end"] or m["start"] <= out[-1]["end"] + KEEP_JOIN
                    and not any(x["start"] < m["start"] and x["end"] > out[-1]["end"] for x in left_out)):
            last = out[-1]
            between = [(last["end"], m["start"])] if m["start"] > last["end"] else []
            out[-1] = dict(last, end=max(last["end"], m["end"]), clips=last["clips"] + m["clips"],
                           parts=united([*last["parts"], *between, *m["parts"]]), score=max(last["score"], m["score"]),
                           core=(last["core"][0], max(last["core"][1], m["core"][1])))
        else:
            out.append(m)
    return out


def united(parts):
    """Stretches [(start, end)] in order, with the ones that touch or overlap made one."""
    out = []
    for a, b in sorted(tuple(p) for p in parts):
        if out and a <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def chosen(candidates, starts):
    """The moments the person ticked, by where each starts in the stream, joined as a video's are."""
    kept = []
    for t in starts:
        m = next((m for m in candidates if abs(m["start"] - t) < 0.01 and m["parts"]), None)
        if not m:
            raise RuntimeError("That video's moments have changed. Open the Videos tab again and choose once more.")
        if m not in kept:
            kept.append(m)
    if not kept:
        raise RuntimeError("Choose at least one moment for the video.")
    return joined(kept, [m for m in candidates if m["parts"] and m not in kept])


def heard_still(kept, muted, least=1.0):
    """(the moments without what Twitch has muted of them, the ones nothing is left of). One that lost a part
    says "muted". Twitch may mute a broadcast days after a video of it was made."""
    out, lost = [], []
    for m in kept:
        whole = [tuple(p) for p in m["parts"]]
        parts = whole
        for a, b in muted:
            parts = [q for x, y in parts for q in ((x, min(y, a)), (max(x, b), y)) if q[1] > q[0]]
        if parts != whole:
            parts = [(x, y) for x, y in parts if y - x >= least]
            m = dict(m, muted=True)
        if parts:
            out.append(dict(m, parts=parts))
        else:
            lost.append(m)
    return out, lost


def is_in(moment, kept):
    """True when a moment looked at is shown in the video made of `kept`."""
    return bool(moment["parts"]) and any(k["start"] - 0.01 <= moment["start"] and moment["end"] <= k["end"] + 0.01
                                         for k in kept)


def teaser_of(kept, lift, speech, step=STEP):
    """(start, end) of the stream shown first: the TEASER seconds with the most raised voices in one part
    of the best moment kept, starting where a sentence starts when one starts just before. None when
    nothing is kept or no part of the best moment is longer than a teaser."""
    if not kept:
        return None
    best = max(kept, key=lambda m: m["score"])
    n, found = int(round(TEASER / step)), None
    for x, y in best["parts"]:
        a, b = int(np.ceil(x / step)), min(len(lift), int(y / step))
        if b - a <= n + int(1 / step):
            continue
        sums = np.convolve(lift[a:b], np.ones(n), "valid")
        k = int(np.argmax(sums))
        if found is None or sums[k] > found[0]:
            found = (float(sums[k]), (a + k) * step, x, y)
    if found is None:
        return None
    _, start, x, y = found
    before = [s for s, _ in speech if start - 1.5 <= s <= start]
    if before:
        start = max(x, before[-1] - 0.2)
    start = min(start, y - TEASER)
    return round(start, 3), round(start + TEASER, 3)


def plan(stream, db, speech, sound, minutes=None):
    """What a video of this stream is made of: {"keep": the moments in order, "teaser", "chapter", "target",
    "candidates": every moment looked at with its score}. Pure but for `sound`."""
    chapter = main_chapter(stream)
    limits = (chapter["start"], min(chapter["end"], len(db) * STEP))
    hot, lift = heat(db, speech)
    raised = hot[hot > 0]
    scale = float(np.percentile(raised, HEAT_FLOOR)) if raised.size else 1.0
    found = clip_moments(stream["clips"], limits)
    found += heat_moments(hot, found, limits)
    muted = stream.get("muted") or []  # Twitch's silence where it heard music: nothing of it is shown
    found = [m for m in found if all(m["end"] <= a or b <= m["start"] for a, b in muted)]
    candidates, busy = [], heard(db, speech)
    for m in found:
        free = (max([limits[0]] + [b for _, b in muted if b <= m["start"]]),  # its lead-up and what comes
                min([limits[1]] + [a for a, _ in muted if a >= m["end"]]))    # after stop there too
        m = tightened(shaped(m, speech, sound, free), busy)
        candidates.append(dict(m, score=score(dict(m, start=m["core"][0], end=m["core"][1]), hot, scale or 1.0)))
    target = aim(limits[1] - limits[0], minutes)
    keep = pick(candidates, target)
    return {"keep": keep, "teaser": teaser_of(keep, lift, speech), "chapter": chapter, "target": target,
            "candidates": sorted(candidates, key=lambda m: m["start"])}


# ---------------------------------------------------------------- the sound

def as_words(talk):
    """Stretches of talk [(start, end)] in the shape the leveller takes its caption words in."""
    return [{"start": a, "end": b} for a, b in talk]


def tame_gains(db, usual):
    """A gain in dB for every frame (emphasis.FRAME) of sound whose talk is already evened: what stays more
    than OVER_TALK above the usual talking level loses TAME of what it is over by. What counts is how loud
    it is over the 0.4 s around each frame, as an ear hears loudness: a consonant's own peak is left to
    the limiter, and the gain is already down when a blast starts."""
    if not len(db):
        return np.zeros(0)
    reach = 10
    power = np.pad(10 ** (np.asarray(db, np.float64) / 10), reach, mode="edge")
    around = 10 * np.log10(np.convolve(power, np.ones(2 * reach + 1) / (2 * reach + 1), mode="valid") + 1e-12)
    gain = -np.maximum(0.0, around - (usual + OVER_TALK)) * TAME
    window = 5
    return np.convolve(np.pad(gain, window, mode="edge"), np.ones(window) / window, mode="same")[window:-window]


def faded(samples, fade_in=True, fade_out=True):
    """The sound fading in over its first FADE seconds and out over its last, like its picture. An end that
    is a cut inside a moment (fade_in or fade_out False) only gets JOIN_FADE, so the cut does not click."""
    out = np.array(samples, np.float32)
    for seconds, at_start in ((FADE if fade_in else JOIN_FADE, True), (FADE if fade_out else JOIN_FADE, False)):
        n = min(int(seconds * SOUND_RATE), len(out) // 2)
        if n:
            ramp = np.linspace(0.0, 1.0, n, dtype=np.float32)[:, None]
            if at_start:
                out[:n] *= ramp
            else:
                out[-n:] *= ramp[::-1]
    return out


def evened(samples, talk, usual, fade_in=True, fade_out=True):
    """One piece's sound (n, 2), mixed for the video: each stretch of talk in it moved toward `usual`, the
    one speaking level of the whole video; then what still stays far above the talk tamed; and faded at
    both ends (see faded). usual None (nobody talks anywhere in the video): only faded.
    The piece as a whole is never turned up or down to match the others: in a moment that is quiet and then
    screams, the screams are its talk, and turning it all down for them made its quiet half 9 dB quieter
    than the rest of the video (2026-12-25). Each stretch of talk is moved on its own instead."""
    if usual is None:
        return faded(samples, fade_in, fade_out)
    even = emphasis.level_audio(samples, as_words(talk), SOUND_RATE, usual)
    return faded(emphasis.with_gains(even, tame_gains(emphasis.frame_db(even, SOUND_RATE), usual), SOUND_RATE),
                 fade_in, fade_out)


def usual_of(sounds):
    """The one speaking level for a whole video, from each piece's (samples, talk); None when nobody talks."""
    chunks = []
    for samples, talk in sounds:
        chunks += emphasis.speech_levels(emphasis.frame_db(samples, SOUND_RATE), as_words(talk), len(samples) / SOUND_RATE)
    return emphasis.usual_level(chunks) if chunks else None


SOUND_FRAME = re.compile(r"t:\s*([\d.]+)\s+TARGET:.*?\bM:\s*(-?[\d.]+)\s+S:\s*(-?[\d.]+)")


def stretches(frames, wrong, least, worst):
    """[(start, seconds, the worst reading)] of sound where the meter's readings (time, level) stay `wrong`
    for at least `least` seconds. A reading covers the METER_OVER seconds before it, so the stretch of
    sound starts that long before the first wrong reading. worst: max for too loud, min for too quiet."""
    out, run = [], []
    for t, level in list(frames) + [(None, None)]:
        if t is not None and wrong(level):
            run.append((t, level))
            continue
        if run and run[-1][0] - run[0][0] >= least:
            out.append((round(max(0.0, run[0][0] - METER_OVER), 1), round(run[-1][0] - run[0][0] + METER_OVER, 1),
                        round(worst(level for _, level in run), 1)))
        run = []
    return out


def readings(log):
    """(the whole's loudness in LUFS, [(time, how far the 3 seconds up to it are over the whole, dB)]) from
    the text of FFmpeg's loudness meter. Only readings that cover a full 3 seconds."""
    found = re.findall(r"\bI:\s+(-?[\d.]+) LUFS", log)
    if not found:
        raise RuntimeError("FFmpeg did not report the sound's loudness")
    lufs = float(found[-1])
    frames = [(float(t), float(s) - lufs) for t, _, s in SOUND_FRAME.findall(log) if float(t) >= METER_OVER]
    if not frames:
        raise RuntimeError("FFmpeg did not report the sound's loudness over time")
    return lufs, frames


def loudness_between(log, a, b):
    """The loudness (LUFS) of the sound from a to b seconds, from the meter's 0.4-second readings, worked
    out as the meter works out the whole's: readings under -70 don't count, nor those more than 10 under
    the rest of the stretch. None when there is nothing in it to measure."""
    power = np.array([10 ** (float(m) / 10) for t, m, _ in SOUND_FRAME.findall(log)
                      if a + 0.4 <= float(t) <= b + 1e-6 and float(m) > -70.0])
    if not power.size:
        return None
    return float(10 * np.log10(power[power > power.mean() / 10].mean()))


def moment_spans(show):
    """(start, end) in seconds of the video of each moment shown, its pieces together (see make_video)."""
    spans, at = [], 0
    for p in show:
        a, at = at, at + p["frames"]
        if p["fade_in"] or not spans:
            spans.append([a / FPS, at / FPS])
        else:
            spans[-1][1] = at / FPS
    return [tuple(x) for x in spans]


def lift_gains(log, spans):
    """A gain in dB for each moment of a mix (spans, see moment_spans): one that is, as a whole, more than
    MOMENT_UNDER under the mix's own loudness is turned up to that, by MOMENT_UP at most. Nothing for one
    shorter than MOMENT_LEAST, and never down."""
    lufs = readings(log)[0]
    gains = []
    for a, b in spans:
        level = loudness_between(log, a, b) if b - a >= MOMENT_LEAST else None
        gains.append(0.0 if level is None else float(np.clip(lufs - MOMENT_UNDER - level, 0.0, MOMENT_UP)))
    return gains


def ride_gains(frames, seconds):
    """A gain in dB for every METER_STEP of a mix `seconds` long: down wherever 3 seconds of it read more
    than RIDE_OVER over the whole, by what they are over, for all of those 3 seconds; nothing elsewhere and
    never up. Sliding there and back over RIDE_SLOPE, from outside the 3 seconds. frames: see readings."""
    n = int(np.ceil(seconds / METER_STEP)) + 1
    gain, edge = np.zeros(n), RIDE_SLOPE / 2
    for t, over in frames:
        if over > RIDE_OVER:
            a = max(0, int(np.floor((t - METER_OVER - edge) / METER_STEP)))
            b = min(n, int(np.ceil((t + edge) / METER_STEP)) + 1)
            gain[a:b] = np.minimum(gain[a:b], RIDE_OVER - over)
    size = max(1, int(round(RIDE_SLOPE / METER_STEP)))
    return np.convolve(np.pad(gain, size, mode="edge"), np.ones(size) / size, mode="same")[size:-size]


def ride(path, spans=()):
    """The raw mix at `path` ridden like a fader, in place, by what a loudness meter hears in it: first each
    whole moment that is quieter than the rest is turned up (lift_gains; spans: the moments, see
    moment_spans), then wherever 3 seconds are too far over the rest they are turned down (ride_gains), a
    minute at a time. Returns (the most a moment was turned up, the most a stretch was turned down), dB."""
    log = measure(path, raw=True)
    lifts = lift_gains(log, spans)
    if any(lifts):
        sound = np.memmap(path, np.float32, "r+").reshape(-1, 2)
        for (a, b), gain in zip(spans, lifts):
            if gain:  # a moment starts and ends in a fade, so its gain can start and end there
                sound[int(round(a * SOUND_RATE)):int(round(b * SOUND_RATE))] *= np.float32(10 ** (gain / 20))
        sound.flush()
        del sound
        log = measure(path, raw=True)
    _, frames = readings(log)
    gain = ride_gains(frames, os.path.getsize(path) / (8 * SOUND_RATE))
    if (gain < -0.05).any():
        at = np.arange(len(gain)) * METER_STEP * SOUND_RATE
        sound = np.memmap(path, np.float32, "r+").reshape(-1, 2)
        size = 60 * SOUND_RATE
        for k in range(0, len(sound), size):
            factor = 10 ** (np.interp(np.arange(k, min(len(sound), k + size)), at, gain) / 20)
            sound[k:k + size] = (sound[k:k + size] * factor[:, None]).astype(np.float32)
        sound.flush()
        del sound
    return round(max(lifts, default=0.0), 1), round(float(-gain.min()), 1) if (gain < -0.05).any() else 0.0


def gain_for(path):
    """The dB that bring the raw mix at `path` to YouTube's loudness once it is under the limiter. The
    limiter takes the tops off, so the gain that is right before it leaves the video about half a dB
    short (-14.5, 2026-12-25): the mix is heard through it once and the shortfall added."""
    gain = float(np.clip(LOUDNESS - readings(measure(path, raw=True))[0], -20, 20))
    short = LOUDNESS - readings(measure(path, raw=True, gain=gain))[0]
    return gain + float(np.clip(short, 0.0, 1.5))


def sound_report(log, spans=()):
    """What FFmpeg's loudness meter (ebur128=peak=true) heard in a finished video: {"lufs": the whole,
    "peak": its loudest true peak in dB, "range": how far its loud and quiet parts are apart (LU), "high" and
    "low": its loudest and quietest 3 seconds against the whole (dB), "pause": seconds its longest quiet
    stretch lasts, "loud" and "quiet": the stretches that are too loud or too quiet, each (start in the
    video, seconds, how far over or under the whole), "moments": for each moment of at least MOMENT_LEAST
    (spans, see moment_spans) [its start in the video, how far the whole of it is over or under the rest]."""
    def last(pattern):
        found = re.findall(pattern, log)
        if not found:
            raise RuntimeError("FFmpeg did not report the video's loudness")
        return float(found[-1])
    lufs, frames = readings(log)
    pauses = stretches(frames, lambda s: s < -QUIET_UNDER, 0.0, min)
    moments = [[round(a, 1), level] for a, level in ((a, loudness_between(log, a, b)) for a, b in spans
                                                     if b - a >= MOMENT_LEAST) if level is not None]
    return {"lufs": lufs, "peak": last(r"\bPeak:\s+(-?[\d.]+) dBFS"), "range": last(r"\bLRA:\s+([\d.]+) LU"),
            "high": round(max(s for _, s in frames), 1), "low": round(min(s for _, s in frames), 1),
            "pause": max((seconds for _, seconds, _ in pauses), default=0.0),
            "moments": [[a, round(level - lufs, 1)] for a, level in moments],
            "loud": stretches(frames, lambda s: s > LOUD_OVER, LOUD_FOR, max),
            "quiet": stretches(frames, lambda s: s < -QUIET_UNDER, QUIET_FOR - METER_OVER, min)}


def sound_faults(report):
    """What is wrong with a finished video's sound, in plain sentences; none when it is as it should be."""
    faults = []
    if abs(report["lufs"] - LOUDNESS) > LOUDNESS_WITHIN:
        faults.append(f"the whole video is at {report['lufs']:.1f} LUFS, not near YouTube's {LOUDNESS:.0f}")
    if report["peak"] > PEAK_MOST:
        faults.append(f"its loudest peak is {report['peak']:.1f} dB, over {PEAK_MOST:.0f}")
    for start, seconds, over in report["loud"]:
        faults.append(f"too loud for {seconds:.0f} s from {clock(start)} ({over:.1f} dB over the rest)")
    for start, seconds, under in report["quiet"]:
        faults.append(f"too quiet for {seconds:.0f} s from {clock(start)} ({-under:.1f} dB under the rest)")
    for start, off in report["moments"]:
        if abs(off) > MOMENT_WITHIN:
            faults.append(f"the moment at {clock(start)} is {abs(off):.1f} dB "
                          f"{'louder' if off > 0 else 'quieter'} than the rest")
    return faults


def sound_line(report):
    """The .txt's Sound line: the measurements, and what needs a look if anything does."""
    faults = sound_faults(report)
    off = [x for _, x in report["moments"]]
    moments = (f" Its quietest moment is {max(0.0, -min(off)):.1f} dB under the rest and its loudest "
               f"{max(0.0, max(off)):.1f} over (more than {MOMENT_WITHIN:.0f} is a fault)." if off else "")
    return (f"Sound: evened and mastered. {report['lufs']:.1f} LUFS overall (YouTube plays at {LOUDNESS:.0f}), "
            f"loudest peak {report['peak']:.1f} dB. Its loudest 3 seconds are {report['high']:.1f} dB over the "
            f"video's own level (more than {LOUD_OVER:.0f} is too loud) and its longest quiet stretch is "
            f"{report['pause']:.1f} s ({QUIET_FOR:.0f} or more is too quiet).{moments}"
            + (" NEEDS A LOOK: " + "; ".join(faults) + "." if faults else ""))


# ---------------------------------------------------------------- making the video

def frames_in(seconds):
    return max(1, int(seconds * FPS + 1e-6))


def graph(show):
    """The FFmpeg filter graph that joins the pieces' pictures, in the order shown, into one 1920x1080
    picture [v]. show: the pieces (see make_video), each "frames" pictures long. A piece fades from black
    where a moment starts ("fade_in") and to black where it ends ("fade_out"); a cut inside a moment just
    cuts. A piece a picture short of its length holds its last one, so the picture is exactly as long as
    the sound made for it."""
    parts = []
    for i, p in enumerate(show):
        n = p["frames"]
        fades = ((f",fade=t=in:st=0:d={FADE}" if p["fade_in"] else "")
                 + (f",fade=t=out:st={max(0.0, n / FPS - FADE):.3f}:d={FADE}" if p["fade_out"] else ""))
        parts.append(
            f"[{i}:v]fps={FPS},scale={W}:{H}:force_original_aspect_ratio=decrease:flags=lanczos,"
            f"pad={W}:{H}:(ow-iw)/2:(oh-ih)/2,setsar=1,format=yuv420p,tpad=stop_mode=clone:stop_duration=1,"
            f"trim=end_frame={n},setpts=PTS-STARTPTS{fades}[v{i}];")
    return "".join(parts) + "".join(f"[v{i}]" for i in range(len(show))) + f"concat=n={len(show)}:v=1:a=0[v]"


def render(show, sound_file, gain, out_file):
    """show: the pieces in the order shown (see make_video). sound_file: their mixed sound, raw, the same
    length. gain: dB that brings it to YouTube's loudness. One video at out_file."""
    inputs = [x for p in show for x in ("-ss", f"{p['at']:.3f}", "-t", f"{p['frames'] / FPS + 0.5:.3f}",
                                        "-i", os.path.abspath(p["file"]))]
    inputs += ["-f", "f32le", "-ar", str(SOUND_RATE), "-ac", "2", "-i", os.path.abspath(sound_file)]
    # In a file: with some 85 pieces the command is longer than Windows takes.
    graph_file = os.path.abspath(sound_file) + ".graph"
    with open(graph_file, "w", encoding="utf-8") as f:
        f.write(graph(show))
    common = ["-/filter_complex", graph_file, "-map", "[v]", "-map", f"{len(show)}:a",
              "-af", mastering(gain),
              "-r", str(FPS), "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-movflags", "+faststart"]
    try:
        last = None
        for enc in shorts.encoders():
            try:
                shorts.run([shorts.tool("ffmpeg"), "-v", "error", "-y"] + inputs + common + enc + ["-f", "mp4", out_file])
                return out_file
            except WentLive:  # not the encoder's fault: the next one is not tried
                raise
            except RuntimeError as e:
                last = e
                if os.path.exists(out_file):
                    os.remove(out_file)
        raise last
    finally:
        shorts.remove(graph_file)


def mastering(gain):
    """The FFmpeg sound filters that finish a mix: `gain` dB, under the limiter."""
    return f"volume={gain:.2f}dB,alimiter=limit={CEILING}:level=false"


def measure(path, raw=False, gain=None):
    """FFmpeg's loudness meter over a finished video's sound, or over a raw mix (raw=True), as text for
    readings and sound_report. gain: hear the mix as it will be mastered with that gain."""
    form = ["-f", "f32le", "-ar", str(SOUND_RATE), "-ac", "2"] if raw else []
    first = mastering(gain) + "," if gain is not None else ""
    p = shorts.run([shorts.tool("ffmpeg"), "-hide_banner", "-nostats", *form, "-i", path, "-vn",
                    "-af", first + "ebur128=peak=true", "-f", "null", "-"])
    return p.stderr.decode("utf-8", "replace") if isinstance(p.stderr, bytes) else p.stderr


def description(stream, made, kept, teaser, sound, version=1):
    """The .txt beside a video: what it is, what is in it and where each part is in the stream. sound: its
    Sound line."""
    at = TEASER if teaser else 0.0
    rows = []
    for i, m in enumerate(kept, 1):
        why = (f"{len(m['clips'])} clip{'s' if len(m['clips']) != 1 else ''} made of it" if m["clips"]
               else "raised voices, nobody clipped it")
        cut = m["end"] - m["start"] - shown(m)
        said = (f", {cut:.0f} s cut out of it, muted by Twitch or quiet" if m.get("muted")
                else f", {cut:.0f} s of quiet cut out of it" if len(m["parts"]) > 1 else "")
        rows.append(f"{clock(at)}  moment {i}: {clock(m['start'])}-{clock(m['end'])} of the stream "
                    f"({shown(m):.0f} s{said}; {why}; score {m['score']:.1f})")
        at += shown(m)
    chapter = made["chapter"]
    lines = [f"Title: {stream['title']}", f"Game: {chapter['game'] or stream['game'] or 'not known'}",
             f"Twitch broadcast: https://www.twitch.tv/videos/{stream['video']}",
             f"Streamed: {stream['date']}", f"Stream length: {clock(stream['length'])}",
             f"Video length: {clock(at)}", f"Version: {version}",
             "Kept: " + ", ".join(f"{x:.3f}-{y:.3f}" for m in kept for x, y in m["parts"]),
             "Opening: " + (f"{teaser[0]:.3f}-{teaser[1]:.3f}" if teaser else "off")]
    others = [c for c in stream["chapters"] if c is not chapter]
    left = []
    if others:
        left.append(", ".join(f"{clock(c['end'] - c['start'])} of {c['game'] or 'another game'}"
                              for c in others).rstrip(".") + ". A video is of one game.")
    if made.get("muted"):
        left.append("the moment at " + ", ".join(clock(m["start"]) for m in made["muted"])
                    + " of the stream, which Twitch has muted since.")
    if any(m.get("muted") for m in kept):
        left.append("part of the moment at " + ", ".join(clock(m["start"]) for m in kept if m.get("muted"))
                    + " of the stream, which Twitch has muted since.")
    if left:
        lines.append("Left out: " + " Also ".join(left))
    lines += [sound, "", "In it:"]
    if teaser:
        lines.append(f"{clock(0)}  opening: {TEASER:.0f} s of the best moment, from {clock(teaser[0])} of the stream")
    return "\n".join(lines + rows) + "\n"


def staying_offline(ask_every=ASK_LIVE, clock_now=time.monotonic):
    """What shorts.KEEP_GOING is while a video is made: every ask_every seconds it asks Twitch, and raises
    WentLive once the person is live. When Twitch doesn't answer it is asked again within ASK_AGAIN seconds,
    and UNSURE_MOST times in a row without an answer count as live, as everywhere."""
    last, unsure = [clock_now()], [0]

    def check():
        if clock_now() - last[0] < (ASK_AGAIN if unsure[0] else ask_every):
            return
        last[0] = clock_now()
        try:
            live = shorts.is_live()
        except Exception:
            unsure[0] += 1
            if unsure[0] >= UNSURE_MOST:
                raise WentLive("Twitch stopped answering, so it can't be told whether you're live. Try again later.")
            return
        unsure[0] = 0
        if live:
            raise WentLive("You went live, so the video was stopped. Try again when you're offline.")
    return check


def clear_leftovers(out_dir):
    """What a video that was cut off left behind (the PC was switched off after the stream): up to 3 GB. Only
    called with lock_path() held, so none of it is in use."""
    for where, left in ((shorts.WORK, r"\d+\.(?:sound|mixed|\d+\.stream)\.\d+\..*"), (out_dir, r".*\.part\.mp4")):
        for name in os.listdir(where) if os.path.isdir(where) else []:
            if re.fullmatch(left, name):
                try:
                    os.remove(os.path.join(where, name))
                except OSError:
                    pass


def enough_room(out_dir):
    for where in (shorts.WORK, out_dir):
        free = shutil.disk_usage(where).free
        if free < ROOM:
            raise NotNow(f"There isn't enough room for a video: {free / 1e9:.0f} GB free where {ROOM / 1e9:.0f} GB "
                         "is needed. Make some room and try again.")


def made_already(where, video):
    """The videos made of a broadcast that are in a folder: [(version, name)], newest version last."""
    out = []
    for name in os.listdir(where) if os.path.isdir(where) else []:
        if name.lower().endswith(".mp4") and not name.endswith(".part.mp4"):
            info = read_about(os.path.join(where, name))
            if info["video"] == video:
                out.append((info["version"], name))
    return sorted(out)


def read_about(path):
    """What the .txt beside a video says: {"video": the broadcast, "version", "title", "game", "date", "stream",
    "sound", "fault": what NEEDS A LOOK in its sound}."""
    try:
        with open(os.path.splitext(path)[0] + ".txt", encoding="utf-8", errors="replace") as f:
            text = f.read()
    except OSError:
        text = ""

    def line(key):
        m = re.search(rf"^{key}: (.*)$", text, re.M)
        return m.group(1).strip() if m else ""
    sound, _, fault = line("Sound").partition(" NEEDS A LOOK: ")
    return {"video": line("Twitch broadcast").rsplit("/", 1)[-1], "title": line("Title"), "game": line("Game"),
            "version": int(line("Version")) if line("Version").isdigit() else 1, "date": line("Streamed"),
            "stream": line("Stream length"), "sound": sound, "fault": fault, "left_out": line("Left out")}


def read_moments(path):
    """The .moments.json beside a video, or {} when it has none that can be read."""
    try:
        with open(os.path.splitext(path)[0] + ".moments.json", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def make_video(target, out_dir=None, minutes=None, opening=False, moments=None):
    """One video at a time: make_one_video with lock_path() held, stopped if the person goes live."""
    lock, inside = lock_path(), False
    try:
        with locks.only_one(guard_path(), wait=2.0):
            inside = True
            with open(lock, "w") as f:
                f.write(str(os.getpid()))
            shorts.KEEP_GOING = staying_offline()
            try:
                return make_one_video(target, out_dir or folder(), minutes, opening, moments)
            finally:
                shorts.KEEP_GOING = None
                shorts.remove(lock)
                making()
    except locks.Held:
        if inside:
            raise
        raise NotNow("Another video is being made. Try again when it's done.") from None


def being_made():
    """Whether a video is being made now, by this window, another or the watcher."""
    return locks.held(guard_path())


def making(video=None, title=""):
    """Tells the window which video is being made, also one it started itself before it was closed; None: none."""
    def change(data):
        had = data.pop("making", None)
        if video:
            data["making"] = {"video": video, "title": title,
                              "since": dt.datetime.now().astimezone().isoformat(timespec="seconds")}
        return bool(video or had)
    try:
        change_records(change)
    except (OSError, ValueError) as e:  # only what the tab says: never what a video that is made, or stopped, comes to
        shorts.log(f"  could not note which video is being made ({e})")


def make_one_video(target, out_dir, minutes=None, opening=False, moments=None):
    """One best-moments video of a saved broadcast, into out_dir with its .txt and the moments looked at.
    Refused while live, or when Twitch can't be asked: it fetches a lot and works the PC hard.
    moments: where the moments the person chose start in the stream, for the next version of a video already
    in out_dir; the moments are the ones looked at for that video.
    opening: start with TEASER seconds of the best moment. Off unless asked for: nobody asked for one, and
    picked by its sound alone the first one was a loading screen (the review, 2026-12-25)."""
    video = broadcast_id(target)
    if not video:
        raise RuntimeError("That is not a Twitch broadcast. Give its link (twitch.tv/videos/...) or its number.")
    try:
        live = shorts.is_live()
    except Exception:
        live = True
    if live:
        raise WentLive("Not while live. Try again when Twitch confirms you are offline.")
    before = made_already(out_dir, video)
    looked_at = None
    if moments is not None:
        looked_at = read_moments(os.path.join(out_dir, before[-1][1])).get("candidates") if before else None
        if not looked_at:
            raise RuntimeError("The list of moments beside that video is gone. Make the video again from its stream.")
        chosen(looked_at, moments)
    stream = about(video)
    if stream["live"]:
        raise WentLive("That broadcast is still being streamed.")
    chapter = main_chapter(stream, min(moments) if looked_at else None)
    shorts.log(f"video of {video}: {stream['title']} ({clock(stream['length'])}, {len(stream['clips'])} clips)")
    making(video, stream["title"])
    os.makedirs(out_dir, exist_ok=True)
    os.makedirs(shorts.WORK, exist_ok=True)
    clear_leftovers(out_dir)
    enough_room(out_dir)
    version = before[-1][0] + 1 if before else 1
    name = f"{shorts.safe_name(stream['title'])} ({stream['date']})" + (f" v{version}" if version > 1 else "")
    out_file = shorts.unique_path(out_dir, name, ".mp4")
    base = os.path.splitext(out_file)[0]
    part, mixed = base + ".part.mp4", os.path.join(shorts.WORK, f"{video}.mixed.{os.getpid()}.f32")
    made_files = [part, mixed]
    try:
        sound_file = fetch_sound(video, stream["length"])
        made_files.append(sound_file)
        db, speech = sound_profile(sound_file, chapter["start"], chapter["end"])
        shorts.log(f"  listened to {clock(chapter['end'] - chapter['start'])} of {chapter['game'] or 'the stream'}")

        def sound(a, b):
            raw = shorts.run([shorts.tool("ffmpeg"), "-v", "error", "-ss", f"{a:.3f}", "-t", f"{b - a:.3f}",
                              "-i", sound_file, "-vn", "-ac", "1", "-ar", str(RATE), "-f", "f32le", "-"]).stdout
            return np.frombuffer(raw, np.float32)

        if looked_at:
            keep, lost = heard_still(chosen(looked_at, moments), stream.get("muted") or [])
            for m in lost:
                shorts.log(f"  left out the moment at {clock(m['start'])}: Twitch has muted it since")
            if not keep:
                raise RuntimeError("Twitch has muted every moment you chose. Choose others.")
            made = {"keep": keep, "teaser": None, "chapter": chapter, "target": None, "candidates": looked_at,
                    "muted": lost}
        else:
            made = plan(stream, db, speech, sound, minutes)
        kept, teaser = made["keep"], made["teaser"] if opening else None
        if not kept:
            raise NothingToKeep("No moment worth keeping was found in that broadcast.")
        shorts.log(f"  keeping {len(kept)} of {len(made['candidates'])} moments, "
                   f"{clock(sum(shown(m) for m in kept))} in all")
        # The pieces in the order shown. Each: the "file" it is in, where it starts in that file ("at") and
        # in the stream ("stream"), how many pictures long it is ("frames"), and whether a moment starts
        # ("fade_in") or ends ("fade_out") there; a cut inside a moment has neither.
        show, first, whole = [], None, []
        for i, m in enumerate(kept):
            try:
                path = shorts.download_stream(video, m["start"], m["end"], f"{video}.{i}")
            except shorts.Damaged as e:  # one moment less, not no video
                shorts.log(f"  left out the moment at {clock(m['start'])}: {e}")
                continue
            whole.append(m)
            made_files.append(path)
            got = m["start"] + shorts.probe(path)[2]
            for k, (x, y) in enumerate(m["parts"]):
                show.append({"file": path, "at": x - m["start"], "stream": x, "frames": frames_in(min(y, got) - x),
                             "fade_in": k == 0, "fade_out": k == len(m["parts"]) - 1})
                if teaser and x <= teaser[0] and teaser[1] <= y:
                    first = {"file": path, "at": teaser[0] - m["start"], "stream": teaser[0],
                               "frames": frames_in(TEASER), "fade_in": True, "fade_out": True}
        kept = whole
        if not kept:
            raise RuntimeError("Twitch gave none of that broadcast's moments whole. Try again later.")
        if first:
            show.insert(0, first)
        else:
            teaser = None
        shorts.log(f"  fetched {len(kept)} moments; mixing the sound")

        def sound_of(p):
            a, n, at = p["at"], p["frames"], p["stream"]
            samples = shorts.sound_track(p["file"], a, a + n / FPS)
            exact = np.zeros((n * SAMPLES, 2), np.float32)
            if samples is not None:
                exact[:min(len(samples), len(exact))] = samples[:len(exact)]
            b = at + n / FPS
            return exact, [(max(x, at) - at, min(y, b) - at) for x, y in speech if y > at and x < b]

        usual = usual_of(sound_of(p) for p in show)
        os.makedirs(shorts.WORK, exist_ok=True)
        with open(mixed, "wb") as f:
            for p in show:
                samples, talk = sound_of(p)
                evened(samples, talk, usual, p["fade_in"], p["fade_out"]).tofile(f)
        spans = moment_spans(show)
        up, down = ride(mixed, spans)
        if up:
            shorts.log(f"  turned its quietest moments up by up to {up:.1f} dB")
        if down:
            shorts.log(f"  turned its loudest stretches down by up to {down:.1f} dB")
        render(show, mixed, gain_for(mixed), part)
        report = sound_report(measure(part), spans)
        for fault in sound_faults(report):
            shorts.log(f"  sound needs a look: {fault}")
        with open(base + ".txt", "w", encoding="utf-8") as f:  # before the video shows up, as with a short
            f.write(description(stream, made, kept, teaser, sound_line(report), version))
        with open(base + ".moments.json", "w", encoding="utf-8") as f:
            json.dump({"video": video, "target": made["target"], "teaser": teaser, "kept": kept, "sound": report,
                       "candidates": made["candidates"]}, f, indent=1)
        os.replace(part, out_file)
        if os.path.abspath(out_dir) == os.path.abspath(folder()):
            try:
                record(video, done=os.path.basename(out_file))
            except (OSError, ValueError) as e:  # the video is there: after_stream finds it
                shorts.log(f"  could not note that the video is made ({e})")
        return out_file
    finally:
        for path in made_files:
            try:
                os.remove(path)
            except OSError:
                pass


# ---------------------------------------------------------------- after every stream

def read_records():
    """{"auto": whether a stream gets its video by itself, "since": when that began, "streams": {broadcast:
    {"done": file | "skipped": why | "failed": why, "tries", "at"}}, "making": what the watcher is on}.
    Raises when the file is there and can't be read: it is never taken for an empty one and written over."""
    data = {}
    for left in reversed(range(10)):
        try:
            with open(records_path(), encoding="utf-8") as f:
                data = json.load(f)
            break
        except FileNotFoundError:
            break
        except PermissionError:  # Windows, while another Clips is writing it
            if not left:
                raise
            time.sleep(0.1)
    if not isinstance(data, dict) or not isinstance(data.get("streams", {}), dict):
        raise ValueError("videos.json is damaged")
    data.setdefault("auto", True)
    data.setdefault("streams", {})
    return data


def records():
    """read_records for showing. One that can't be read shows as switched off, which it then is."""
    try:
        return read_records()
    except (OSError, ValueError):
        return {"auto": False, "streams": {}, "unreadable": True}


def change_records(change):
    """One change to the records, with every other Clips kept out from the reading to the writing. change(data)
    returns False when there is nothing to save."""
    with locks.only_one(os.path.join(shorts.STATE, "videos-records.lock")):
        data = read_records()
        if change(data) is not False:
            save_records(data)


def save_records(data):
    path = records_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1, ensure_ascii=False)
    for left in reversed(range(10)):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:  # Windows, while the tab is reading it
            if not left:
                raise
            time.sleep(0.1)


def record(video, **said):
    def change(data):
        data["streams"][video] = dict(said, at=dt.datetime.now().isoformat(timespec="seconds"))
    change_records(change)


def begin():
    """The watcher's first run with this in it, live or not: streams that end from here on get their video. Set
    only once offline, it left out the stream that was on when Clips updated."""
    def change(data):
        if data.get("since") or not data["auto"]:
            return False
        data["since"] = dt.datetime.now().astimezone().isoformat(timespec="seconds")
    if not read_records().get("since"):
        change_records(change)


def here_already(video):
    """The newest video of a broadcast in the folder, or set aside there; None without one."""
    for where in (folder(), os.path.join(folder(), shorts.ASIDE)):
        made = made_already(where, video)
        if made:
            return made[-1][1]
    return None


def due(broadcasts, data, now):
    """The streams whose video is still to be made by itself, the oldest first: Twitch lets go of that one
    first. Only streams that ended after this began, so an update never sets off a video of each of the two
    weeks of streams Twitch has. now: with its time zone."""
    since = dt.datetime.fromisoformat(data["since"]).astimezone()
    out = []
    for b in broadcasts:
        had = data["streams"].get(b["video"]) or {}
        if b["live"] or b["length"] < LEAST_STREAM or b["ended"] < since or now - b["ended"] < SETTLE:
            continue
        if had.get("done") or had.get("skipped") or had.get("tries", 0) >= shorts.MAX_TRIES:
            continue
        if had.get("failed") and now - dt.datetime.fromisoformat(had["at"]).astimezone() < RETRY_AFTER:
            continue
        out.append(b)
    return sorted(out, key=lambda b: b["ended"])


def after_stream():
    """The watcher, once the person is offline and the new shorts are made: the video of one stream that
    ended, if one is due. "live" when they went live meanwhile, else None. One a run: the next is 15 minutes
    later, after another look for new clips."""
    begin()
    data = read_records()
    if not data["auto"] or being_made():
        return None
    waiting = []
    for b in due(saved_broadcasts(), data, dt.datetime.now().astimezone()):
        made = here_already(b["video"])
        if made:  # made, but that could not be noted then
            record(b["video"], done=made)
        else:
            waiting.append(b)
    if not waiting:
        return None
    b = waiting[0]
    try:
        out = make_video(b["video"])
        shorts.log(f"  ready: {out}")
    except WentLive as e:
        shorts.log(f"  the video waits: {e}")
        return "live"
    except NotNow as e:
        shorts.log(f"  the video waits: {e}")
        record(b["video"], waits=str(e), tries=(data["streams"].get(b["video"]) or {}).get("tries", 0))
    except NothingToKeep as e:
        shorts.log(f"  no video: {e}")
        record(b["video"], skipped=str(e))
    except Exception as e:
        tries = (data["streams"].get(b["video"]) or {}).get("tries", 0) + 1
        shorts.log(f"  the video failed (try {tries} of {shorts.MAX_TRIES}): {e}")
        record(b["video"], failed=str(e)[:500], tries=tries)
    return None


# ---------------------------------------------------------------- the command line

def cli(argv):
    ap = argparse.ArgumentParser(prog="shorts.py video", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list", help="the channel's saved broadcasts")
    m = sub.add_parser("make", help="one video of a broadcast's best moments")
    m.add_argument("broadcast", help="a Twitch broadcast link, or its number")
    m.add_argument("--out", help='the folder the video goes in; "videos to post" if left out')
    m.add_argument("--minutes", type=float, help="how long to aim for; 8 to 20 by the stream's length if left out")
    m.add_argument("--opening", action="store_true",
                   help="start with 8 s of the best moment, picked by its sound alone (it may show a loading screen)")
    m.add_argument("--moments", help="the next version of a video already in the folder, of these moments: where each "
                                     "starts in the stream, in seconds, with commas between")
    a = ap.parse_args(argv)
    if a.cmd == "list":
        for b in saved_broadcasts():
            print(f"{b['video']}  {b['date']}  {clock(b['length']):>8}  {b['game'] or '-'}  {b['title']}"
                  + ("  (being streamed)" if b["live"] else ""))
        return 0
    try:
        moments = [float(x) for x in a.moments.split(",") if x.strip()] if a.moments is not None else None
        out = make_video(a.broadcast, a.out, a.minutes, a.opening, moments)
    except Exception as e:
        shorts.log(f"  failed: {e}")
        return 1
    shorts.log(f"  ready: {out}")
    return 0
