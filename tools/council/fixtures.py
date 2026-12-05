"""Synthetic shorts for judging the Clips window: every state it can show, on made-up clips.

    python tools/council/fixtures.py <empty folder>

Makes a few-second 1080x1920 test picture with a tone per short (FFmpeg's testsrc2), a .txt in the
format clips/shorts.py writes, and the scores.json, reedits.json, drops.json, log.txt and last.json the
window reads. Nothing here touches a real shorts folder or Kyle's PCs. Not part of a release (tools/).
"""
import datetime as dt
import json
import os
import shutil
import subprocess
import sys

NOW = TODAY = None  # set by main(), so every reset has fresh times


def iso(delta_minutes=0):
    return (NOW + dt.timedelta(minutes=delta_minutes)).isoformat(timespec="seconds")


def day(days_ago):
    return (TODAY - dt.timedelta(days=days_ago)).isoformat()


CACHE = os.path.join(os.environ.get("TMPDIR") or "/tmp", "clips-fixture-videos")


def video(path, hue, seconds=6):
    """A test picture with a tone. Each one is made once and copied after that."""
    kept = os.path.join(CACHE, f"{hue}-{seconds}.mp4")
    if os.path.isfile(kept):
        shutil.copyfile(kept, path)
        return
    os.makedirs(CACHE, exist_ok=True)
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y",
                    "-f", "lavfi", "-i", f"testsrc2=size=1080x1920:rate=30:duration={seconds}",
                    "-f", "lavfi", "-i", f"sine=frequency={300 + hue}:duration={seconds}",
                    "-vf", f"hue=h={hue}", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-shortest", kept + ".part.mp4"], check=True)
    os.replace(kept + ".part.mp4", kept)
    shutil.copyfile(kept, path)


def txt(path, title="", game="GTA VI", slug="", by="inviserlive", date=None, said="", trimmed="nothing.",
        version="", style="", changes="", made_from=""):
    lines = [f"Title: {title}" if title else
             "Title: none yet. The clip had no name of its own, so the short has no title card.",
             f"Game: {game}"]
    if slug:
        lines += [f"Twitch clip: https://clips.twitch.tv/{slug}", f"Clipped by: {by} on {date or day(0)}"]
    if version:
        lines += ["Trimmed: off (this version keeps the parts its edit plan chose).", f"Version: {version}"]
        if style:
            lines.append(f"Style: {style}")
        lines += [f"Made from: {made_from} on {day(0)}", "Changes: " + (changes or "none listed"),
                  "Kept: 0.0-6.0 s"]
    else:
        lines.append(f"Trimmed: {trimmed}")
    tag = "#" + "".join(c for c in game.lower() if c.isalnum())
    lines += [f"Said in it: {said or '(no speech found)'}", "", "Caption to paste:",
              f"{title} {tag} #twitch #gaming".strip()]
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


ALL6 = ["Moment", "Hook", "Framing", "Captions", "Title", "Overall"]


def full(*values):
    return dict(zip(ALL6, values))


def main(out):
    global NOW, TODAY
    NOW = dt.datetime.now().replace(microsecond=0)
    TODAY = NOW.date()
    os.makedirs(out, exist_ok=True)
    aside = os.path.join(out, "set aside")
    os.makedirs(aside, exist_ok=True)
    scores, edits = {}, []
    hue = [0]

    def short(name, folder=out, seconds=6, **info):
        hue[0] += 37
        video(os.path.join(folder, name + ".mp4"), hue[0] % 360, seconds)
        txt(os.path.join(folder, name + ".txt"), **info)

    # 1. Fresh, not looked at.
    short("HE DIDNT SEE THE TRAIN", title="HE DIDN'T SEE THE TRAIN", slug="FreshTrainClip-a1", date=day(0),
          said="bro bro bro the train the train no no no", trimmed="1.8 s off the start (nothing said, no loud "
          "sound, little moving there). The app can put it back.")
    # 2. Half scored, with a note.
    short("Rocket League 2026-11-30 CeilingShot", game="Rocket League", slug="CeilingShot-b2", date=day(0),
          said="no way that went in off the ceiling bro what was that, chat did you see that")
    scores["CeilingShot-b2"] = {"file": "Rocket League 2026-11-30 CeilingShot.mp4", "v": 3, "version": 1,
                                "scores": {"Moment": 8, "Hook": 6, "Framing": 7}, "note": "Hook is slow: start on the shot",
                                "updated": iso(-30)}
    # 3. Sent for changes less than a minute ago: the Undo minute.
    short("THE BARRELS", title="THE BARRELS", slug="Barrels-c3", date=day(1),
          said="watch this, through the barrels, yes yes")
    scores["Barrels-c3"] = {"file": "THE BARRELS.mp4", "v": 3, "version": 1, "changes": iso(0),
                            "rounds": [{"at": iso(0), "file": "THE BARRELS.mp4", "version": 1,
                                        "scores": full(7, 4, 8, 7, 6, 6), "note": "open on the crash, cut the driving"}]}
    edits.append({"id": "e-undo", "kind": "changes", "key": "Barrels-c3", "name": "THE BARRELS.mp4", "version": 2,
                  "added": iso(0), "due": iso(1), "status": "waiting"})
    # 4. With T3, being made now.
    short("Fortnite 2026-11-29 BoxFight", game="Fortnite", slug="BoxFight-d4", date=day(1),
          said="he's one shot, he's one shot, get him")
    scores["BoxFight-d4"] = {"file": "Fortnite 2026-11-29 BoxFight.mp4", "v": 3, "version": 1, "changes": iso(-6),
                             "rounds": [{"at": iso(-6), "file": "Fortnite 2026-11-29 BoxFight.mp4", "version": 1,
                                         "scores": full(6, 5, 7, 6, 5, 6), "note": "too long, cut to the last fight"}]}
    edits.append({"id": "e-work", "kind": "changes", "key": "BoxFight-d4", "name": "Fortnite 2026-11-29 BoxFight.mp4",
                  "version": 2, "added": iso(-6), "due": iso(-5), "sent_at": iso(-5), "status": "working"})
    # 5. With T3 over three hours: stuck.
    short("COP CHASE", title="COP CHASE", slug="CopChase-e5", date=day(2), said="they're on me, they're on me")
    scores["CopChase-e5"] = {"file": "COP CHASE.mp4", "v": 3, "version": 1, "changes": iso(-250),
                             "rounds": [{"at": iso(-250), "file": "COP CHASE.mp4", "version": 1,
                                         "scores": full(8, 7, 6, 6, 7, 7), "note": "louder sound, bigger captions"}]}
    edits.append({"id": "e-stuck", "kind": "changes", "key": "CopChase-e5", "name": "COP CHASE.mp4", "version": 2,
                  "added": iso(-250), "due": iso(-249), "sent_at": iso(-249), "status": "sent"})
    # 6. The re-edit failed.
    short("Minecraft 2026-11-28 Creeper", game="Minecraft", slug="Creeper-f6", date=day(2),
          said="no no no not the house")
    scores["Creeper-f6"] = {"file": "Minecraft 2026-11-28 Creeper.mp4", "v": 3, "version": 1, "changes": iso(-40),
                            "rounds": [{"at": iso(-40), "file": "Minecraft 2026-11-28 Creeper.mp4", "version": 1,
                                        "scores": full(7, 6, 6, 7, 5, 6), "note": "add big text, start later"}]}
    edits.append({"id": "e-fail", "kind": "changes", "key": "Creeper-f6", "name": "Minecraft 2026-11-28 Creeper.mp4",
                  "version": 2, "added": iso(-40), "due": iso(-39), "sent_at": iso(-39), "status": "failed",
                  "why": "the clip couldn't be downloaded from Twitch again"})
    # 7. Not sent: the T3 link is missing.
    short("SNIPED FROM SPAWN", title="SNIPED FROM SPAWN", slug="Sniped-g7", date=day(3), said="from spawn? from SPAWN?")
    scores["Sniped-g7"] = {"file": "SNIPED FROM SPAWN.mp4", "v": 3, "version": 1, "changes": iso(-15),
                           "rounds": [{"at": iso(-15), "file": "SNIPED FROM SPAWN.mp4", "version": 1,
                                       "scores": full(9, 8, 7, 7, 8, 8), "note": "tighter, keep the reaction"}]}
    edits.append({"id": "e-notsent", "kind": "changes", "key": "Sniped-g7", "name": "SNIPED FROM SPAWN.mp4",
                  "version": 2, "added": iso(-15), "due": iso(-14), "sent_at": iso(-14),
                  "status": "not sent: T3 link missing"})
    # 8. T3 skipped it (live), no new versions: Back to judging.
    short("Valorant 2026-11-27 Ace", game="Valorant", slug="Ace-h8", date=day(3), said="ace ace ace let's go")
    scores["Ace-h8"] = {"file": "Valorant 2026-11-27 Ace.mp4", "v": 3, "version": 1, "changes": iso(-90),
                        "rounds": [{"at": iso(-90), "file": "Valorant 2026-11-27 Ace.mp4", "version": 1,
                                    "scores": full(8, 6, 7, 7, 6, 7), "note": "start on the first kill"}]}
    edits.append({"id": "e-skip", "kind": "changes", "key": "Ace-h8", "name": "Valorant 2026-11-27 Ace.mp4",
                  "version": 2, "added": iso(-90), "due": iso(-89), "sent_at": iso(-89), "status": "skipped",
                  "why": "you were live, so nothing was made"})
    # 8b-8d. With T3 waiting its turn; its Undo minute just ended; back with no new versions.
    for name, slug, game, ago, status, extra in (
            ("Apex 2026-11-26 Third Party", "ThirdParty-w1", "Apex Legends", -10, "sent", {}),
            ("ONE TAP", "OneTap-w2", "Valorant", -1, "waiting", {"due": (NOW - dt.timedelta(seconds=5)).isoformat(timespec="seconds")}),
            ("Rocket League 2026-11-25 Pinch", "Pinch-w3", "Rocket League", -70, "done", {"why": "both versions came out the same as the first one"})):
        short(name, title=name if name.isupper() else "", game=game, slug=slug, date=day(4),
              said={"sent": "they third partied us again, every single fight", "done": "pinch off the post and it goes in"}.get(status, "one tap, one tap"))
        scores[slug] = {"file": name + ".mp4", "v": 3, "version": 1, "changes": iso(ago),
                        "rounds": [{"at": iso(ago), "file": name + ".mp4", "version": 1,
                                    "scores": full(7, 6, 7, 7, 6, 7), "note": "shorter start"}]}
        edit = {"id": "e-" + slug, "kind": "changes", "key": slug, "name": name + ".mp4", "version": 2,
                "added": iso(ago), "due": iso(ago + 1), "status": status}
        if status != "waiting":
            edit["sent_at"] = iso(ago + 1)
        edit.update(extra)
        edits.append(edit)
    # 9. An A/B pair, A fully scored, B partly.
    short("PARACHUTE FAIL", title="PARACHUTE FAIL", slug="Parachute-i9", date=day(4),
          said="wait where's my parachute where's my parachute")
    short("PARACHUTE FAIL v2 A", title="PARACHUTE FAIL", slug="Parachute-i9", date=day(4), version="2 A",
          style="Teaser first", made_from="PARACHUTE FAIL.mp4",
          changes="Opens on the landing for 2.1 s as a teaser; Cut 6 s of flying before the jump; Sound evened out",
          said="wait where's my parachute where's my parachute")
    short("PARACHUTE FAIL v2 B", title="NO PARACHUTE??", slug="Parachute-i9", date=day(4), version="2 B",
          style="Tight", made_from="PARACHUTE FAIL.mp4",
          changes="Every pause cut out; New big text: NO PARACHUTE??; Captions fixed: parachute",
          said="wait where's my parachute where's my parachute")
    scores["Parachute-i9"] = {"file": "PARACHUTE FAIL.mp4", "v": 3, "version": 1,
                              "rounds": [{"at": iso(-200), "file": "PARACHUTE FAIL.mp4", "version": 1,
                                          "scores": full(8, 3, 7, 6, 6, 6), "note": "no hook, open on the landing"}],
                              "ab": {"2": {"A": {"file": "PARACHUTE FAIL v2 A.mp4", "style": "Teaser first",
                                                 "scores": full(8, 8, 7, 7, 7, 8), "note": "teaser works"},
                                           "B": {"file": "PARACHUTE FAIL v2 B.mp4", "style": "Tight",
                                                 "scores": {"Moment": 8, "Hook": 6}}}}}
    edits.append({"id": "e-done", "kind": "changes", "key": "Parachute-i9", "name": "PARACHUTE FAIL.mp4",
                  "version": 2, "added": iso(-200), "due": iso(-199), "sent_at": iso(-199), "status": "done"})
    # 10. A picked version 2, scored again: ready for Finished.
    short("JUMP THE GAP", title="JUMP THE GAP", slug="Gap-j10", date=day(5), said="full send full send")
    short("JUMP THE GAP v2 A", title="JUMP THE GAP", slug="Gap-j10", date=day(5), version="2 A", style="Straight in",
          made_from="JUMP THE GAP.mp4", changes="Starts on the run-up; Sound evened out", said="full send full send")
    scores["Gap-j10"] = {"file": "JUMP THE GAP v2 A.mp4", "v": 3, "version": 2, "scores": full(9, 8, 8, 8, 8, 9),
                         "note": "", "rounds": [{"at": iso(-600), "file": "JUMP THE GAP.mp4", "version": 1,
                                                 "scores": full(8, 5, 8, 7, 7, 7), "note": "start on the run-up"}],
                         "ab": {"2": {"picked": "A", "why": "starts faster",
                                      "A": {"style": "Straight in", "scores": full(9, 8, 8, 8, 8, 9)},
                                      "B": {"style": "Full story", "scores": full(8, 6, 8, 8, 7, 7)}}}}
    # A "Work on it in T3" thread open on one of them.
    edits.append({"id": "t-talk", "kind": "talk", "key": "Gap-j10", "name": "JUMP THE GAP v2 A.mp4", "version": 3,
                  "added": iso(-3), "due": iso(-3), "sent_at": iso(-3), "status": "sent"})
    # Judged: finished, ready to post.
    judged = [
        ("TOP 1 WITH A PISTOL", "Fortnite", "Pistol-k11", 6, full(9, 9, 8, 8, 9, 9), {},
         "Top 1 with only a pistol", None),
        ("BACKFLIP SAVE", "Rocket League", "Backflip-l12", 6, full(8, 7, 8, 8, 7, 8), {"youtube": day(1)},
         None, "Backflip save at the last second #rocketleague #twitch #gaming"),
        ("Rocket League 2026-11-24 Demo", "Rocket League", "Demo-m13", 7, full(7, 6, 7, 7, 6, 7), {}, None, None),
        ("NOBODY SAW THAT", "GTA VI", "Nobody-n14", 8, full(6, 6, 7, 6, 5, 6), {"tiktok": day(2)}, None, None),
    ]
    for name, game, slug, ago, final, posted, post_title, caption in judged:
        title = name if name.isupper() else ""
        short(name, title=title, game=game, slug=slug, date=day(ago),
              said="that's going straight in the shorts, clip it clip it" if not title else "let's go let's go")
        entry = {"file": name + ".mp4", "v": 3, "version": 1, "sent": iso(-60 * 24 * (ago - 4)),
                 "final_scores": final, "scores": final, "posted": posted, "updated": iso(-100)}
        if post_title is not None:
            entry["post_title"] = post_title
        if caption is not None:
            entry["caption"] = caption
        scores[slug] = entry
    # Posted on both.
    for name, slug, ago in (("THE LONGEST SHOT", "Longest-o15", 10), ("LAG SWITCH", "Lag-p16", 12)):
        short(name, title=name, game="Rocket League", slug=slug, date=day(ago), said="what what what")
        scores[slug] = {"file": name + ".mp4", "v": 3, "version": 1, "sent": iso(-60 * 24 * (ago - 2)),
                        "final_scores": full(8, 8, 8, 7, 8, 8), "scores": full(8, 8, 8, 7, 8, 8),
                        "posted": {"youtube": day(ago - 3), "tiktok": day(ago - 3)}, "updated": iso(-1000)}
    # Set aside.
    short("Minecraft 2026-11-20 AFK", folder=aside, game="Minecraft", slug="Afk-q17", date=day(10))

    with open(os.path.join(out, "scores.json"), "w", encoding="utf-8") as f:
        json.dump(scores, f, indent=1)
    with open(os.path.join(out, "reedits.json"), "w", encoding="utf-8") as f:
        json.dump(edits, f, indent=1)
    drops = [
        {"id": "d-long", "path": "C:\\stream\\recordings\\2026-11-29 stream.mkv", "name": "2026-11-29 stream.mkv",
         "seconds": 3 * 3600 + 1260, "added": iso(-25), "sent_at": iso(-25), "status": "working"},
        {"id": "d-fail", "path": "C:\\stream\\recordings\\2026-11-27 stream.mkv", "name": "2026-11-27 stream.mkv",
         "seconds": 2 * 3600 + 300, "added": iso(-900), "sent_at": iso(-900), "status": "not sent: couldn't reach T3"},
        {"id": "d-done", "path": "C:\\stream\\recordings\\2026-11-25 stream.mkv", "name": "2026-11-25 stream.mkv",
         "seconds": 4 * 3600, "added": iso(-3000), "sent_at": iso(-3000), "status": "done",
         "moments": [{"result": "a.mp4"}, {"result": "b.mp4"}, {"result": "failed: no face"}]},
    ]
    with open(os.path.join(out, "drops.json"), "w", encoding="utf-8") as f:
        json.dump(drops, f, indent=1)
    state = os.path.join(out, "state")
    os.makedirs(state, exist_ok=True)
    stamp = lambda m: (NOW + dt.timedelta(minutes=m)).strftime("%Y-%m-%d %H:%M:%S")
    log = [
        f"{stamp(-300)}  watcher switched on in the app",
        f"{stamp(-120)}  live on Twitch: working at lowest priority",
        f"{stamp(-118)}  21 clips in the last 7 days, 2 to make",
        f"{stamp(-117)}  making one: https://clips.twitch.tv/FreshTrainClip-a1",
        f"{stamp(-116)}  ready: C:\\Users\\x\\Videos\\shorts to post\\HE DIDNT SEE THE TRAIN.mp4",
        f"{stamp(-61)}  making: 'COP CHASE 2' (CopChase2-x9)",
        f"{stamp(-60)}  failed (try 1 of 3): Twitch gave no clip to download",
        f"{stamp(-30)}  skipped: it has Twitch's subtitles in it",
        f"{stamp(-2)}  21 clips in the last 7 days, 0 to make",
    ]
    with open(os.path.join(state, "log.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(log) + "\n")
    with open(os.path.join(state, "last.json"), "w", encoding="utf-8") as f:
        json.dump({"at": iso(-2), "text": "21 clips this week, none new"}, f)
    # A long video for "Add file…" and a short one for the "remake it?" ask.
    drops_dir = os.path.join(out, "_drops")
    os.makedirs(drops_dir, exist_ok=True)
    video(os.path.join(drops_dir, "dropped clip.mp4"), 200, 5)
    print(out)


if __name__ == "__main__":
    main(os.path.abspath(sys.argv[1]))
