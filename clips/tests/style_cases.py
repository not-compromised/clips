"""What the program makes from fixed synthetic inputs, for checking that the built-in style still makes
exactly what Clips made before My style (golden_default_style.json was written by Clips 1.0.7's code).

    python clips/tests/style_cases.py <folder with that version's shorts.py> <out.json>

Only calls that both versions have are used, with the same arguments. No FFmpeg, model or network.
"""
import json
import os
import re
import sys
import tempfile
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

WORDS = [(0.4, "Okay"), (0.8, "watch"), (1.1, "this"), (1.5, "jump."), (4.0, "Did"), (4.25, "y'all"), (4.6, "see"),
         (4.9, "that?"), (7.2, "Absolutely"), (7.9, "unbelievable"), (9.0, "no"), (9.3, "WAY!"), (12.4, "fuck"),
         (12.8, "it"), (13.1, "we"), (13.3, "go"), (13.6, "again."), (17.0, "Skippy"), (17.4, "help"), (17.7, "me")]


def words(shift=0.0):
    return [{"start": t + shift, "end": t + shift + 0.28, "raw": w, "p": 0.9} for t, w in WORDS]


def scrub(text, work, root):
    text = text.replace(work, "<WORK>").replace(work.replace("\\", "/"), "<WORK>").replace(root, "<ROOT>")
    text = re.sub(r"<(?:WORK|ROOT)>\\[^\s\"',;]*", lambda m: m[0].replace("\\", "/"), text)  # Windows separators
    text = re.sub(r"fontsdir=[^,]+,", "fontsdir=<ASSETS>,", text)
    return re.sub(r"\.(\d+)\.([0-9a-f]{8})\.", ".<pid>.<id>.", re.sub(r"captions\.\d+\.[0-9a-f]{8}\.ass", "captions.ass", text))


def track(n, seed):
    rng = np.random.default_rng(seed)
    t = {k: rng.random(n) * 0.5 for k in ("change", "mouth", "shift", "away", "up")}
    for at, k in ((95, "change"), (96, "mouth"), (150, "away"), (151, "up"), (152, "away"), (210, "mouth")):
        t[k][at:at + 6] += 30.0
    return t


def audio(seconds, seed):
    rng = np.random.default_rng(seed)
    a = (rng.standard_normal(int(seconds * 16000)) * 0.01).astype(np.float32)
    for t, _ in WORDS:
        a[int(t * 16000):int((t + 0.28) * 16000)] *= 12
    a[int(14.6 * 16000):int(15.0 * 16000)] = 0.6
    a[int(20.0 * 16000):int(20.3 * 16000)] = 0.5
    return a


def outputs(shorts):
    em = shorts.emphasis
    out = {}
    out["chunks"] = [[w["text"] for w in c] for c in shorts.chunk_words(words())]
    out["looks"] = [list(shorts.pick_look(f"https://clips.twitch.tv/Clip{i}", t)) for i in range(40)
                    for t in (None, "Short one", "A much longer title than twenty two letters")]
    ass = {}
    for font in shorts.CAPTION_FONTS:
        for look in (("Shadow", "red-yellow"), ("Slam", "purple-gold"), ("Neon", "pink-cyan"), ("Fill", "red-yellow")):
            for title in ("", "NO WAY HE DID THAT"):
                ass[f"{font}|{look}|{title}"] = shorts.build_ass(words(), 21.0, title, big=[(7.0, 8.5)],
                                                                bodies=[(12.0, 15.0)], font=font, look=look)
    out["ass"] = ass
    n = 260
    t = track(n, 3)
    a = audio(n * em.STEP, 4)
    score, body, talking = em.score_moments(a, words(), t, n * em.STEP)
    out["moments"] = [list(m) for m in em.find_moments(score, body, talking, n * em.STEP, words())]
    out["game"] = [list(m) for m in em.game_moments(a, words(), n * em.STEP, quiet_face=score < em.SURE)]
    out["hook"] = em.pick_hook([tuple(m) for m in out["moments"]], words(), n * em.STEP)
    motion = list(np.r_[np.zeros(30), np.full(70, 9.0), np.ones(20)])
    quiet = np.zeros(30 * 16000, np.float32)
    quiet[int(9 * 16000):] = 0.3
    out["trim"] = [shorts.plan_trim(quiet, [], motion, 30.0), shorts.plan_trim(quiet, words(9.0), motion, 30.0),
                   shorts.plan_trim(quiet, [], motion[:50], 12.0)]
    out["makes"] = makes(shorts)
    return json.loads(json.dumps(out))


def make(shorts, title=None, cam=True, seconds=26.0, heard=None, sound=None, motion=None, state=None, **kw):
    """make_short with the outside world stood in for. Returns {"calls": what FFmpeg was asked (each
    render followed by its captions file), "txt": the .txt, "work", "root"}; nothing is left behind."""
    em = shorts.emphasis
    with tempfile.TemporaryDirectory() as root:
        work, out_dir = os.path.join(root, "work"), os.path.join(root, "out")
        calls = []

        def run(args, **k):
            calls.append(list(args))
            if args[-1].endswith(".part.mp4"):
                with open(args[-1], "wb") as f:
                    f.write(b"x")
                graph = args[args.index("-filter_complex") + 1]
                m = re.search(r"ass=([^:]+):", graph)
                with open(os.path.join(work, m.group(1)), encoding="utf-8") as f:
                    calls.append(f.read())
            return SimpleNamespace(stdout=b"", stderr=b"")

        heard = words() if heard is None else heard
        face = {"crop": (1500, 40, 380, 300), "face": (1600, 80, 120, 140)} if cam else {"crop": None}
        stubs = dict(WORK=work, OUT_DIR=out_dir, STATE=state or os.path.join(root, "state"), LOG=os.path.join(root, "log.txt"),
                     tool=lambda n: n, run=run, probe=lambda p: (1920, 1080, seconds), has_nvidia=lambda: True,
                     decode_audio=lambda p: audio(seconds, 4) if sound is None else sound,
                     transcribe=lambda *a, **k: [dict(w) for w in heard],
                     without_game_voices=lambda v, w, notes=None: (w, []),
                     motion_profile=lambda p: [0.0] * 8 + [9.0] * 96 if motion is None else motion,
                     sound_track=lambda s, a, b: np.full((int((b - a) * em.RATE), 2), 0.1, np.float32),
                     loudness_of=lambda p: -20.0)
        with patch.multiple(shorts, **stubs), \
                patch.multiple(shorts.camfind, has_live_captions=lambda s: False, find_cam=lambda s: dict(face)), \
                patch.multiple(em, cam_track=lambda v, c, d, a, b: track(int(np.ceil((b - a) / em.STEP)), 3)), \
                patch.object(shorts.cv2, "FaceDetectorYN", SimpleNamespace(create=lambda *a: None)), \
                patch.object(shorts.compare, "enqueue", lambda p: None):
            os.makedirs(out_dir)
            made = shorts.make_short(os.path.join(root, "clip.mp4"), title,
                                     {"url": "https://clips.twitch.tv/SomeClip-abc", "game": "GTA VI",
                                      "curator": "someone", "date": "2026-12-01"}, out_dir, **kw)
            with open(os.path.splitext(made)[0] + ".txt", encoding="utf-8") as f:
                txt = f.read()
        return {"calls": calls, "txt": txt, "work": work, "root": root}


def makes(shorts):
    """What FFmpeg is asked, the captions and the .txt, for a few kinds of short."""
    cases = {}
    for name, cam, kw in (("face", True, {}), ("face, Mochi and Neon", True, {"font": "Mochi", "look": ("Neon", "pink-cyan")}),
                          ("no face", False, {}), ("titled, whole clip", True, {"trim": False}),
                          ("teaser asked for", True, {"hook_at": 11.0}), ("no zooms or teaser", True, {"hook": False, "zoom": False}),
                          ("light pass", True, {"quick": True})):
        got = make(shorts, "NO WAY" if "titled" in name else None, cam, **kw)
        txt = "".join(line for line in got["txt"].splitlines(True) if not line.startswith("My style: "))
        cases[name] = {"calls": [(json.dumps([scrub(a, got["work"], got["root"]) for a in c]) if isinstance(c, list)
                                  else scrub(c, got["work"], got["root"]))
                                 for c in got["calls"]], "txt": txt}
    return cases


if __name__ == "__main__":
    sys.path.insert(0, os.path.abspath(sys.argv[1]))
    import shorts  # noqa: E402
    with open(sys.argv[2], "w", encoding="utf-8") as f:
        json.dump(outputs(shorts), f, indent=1, ensure_ascii=False)
