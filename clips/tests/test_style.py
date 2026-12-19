"""My style: one saved style that every new short starts from (decisions/2026-12-18-my-style.md).
No FFmpeg, model, network or window: the program's outside world is stood in for (style_cases.py)."""
import contextlib
import io
import json
import os
import re
import sys
import unittest
import unittest.mock
from types import SimpleNamespace
from unittest.mock import patch

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
import numpy as np  # noqa: E402

import app  # noqa: E402
import shorts  # noqa: E402
import style  # noqa: E402
import style_cases  # noqa: E402
from test_features import Stubbed  # noqa: E402


def mine(**values):
    """(revision, values) as a short records them: the built-in style with these laid over it."""
    return 7, style.merged(values)


def make(**kw):
    return style_cases.make(shorts, **kw)


def renders(got):
    """(FFmpeg's arguments, the captions file) of each render."""
    calls = got["calls"]
    return [(calls[i], calls[i + 1]) for i, c in enumerate(calls) if isinstance(c, list) and c[-1].endswith(".part.mp4")]


def graph(got):
    args = renders(got)[-1][0]
    return args[args.index("-filter_complex") + 1]


def captions(ass):
    """The caption lines' text, without their styling."""
    return [re.sub(r"\{[^}]*\}", "", line.split(",", 9)[9]) for line in ass.splitlines()
            if line.startswith("Dialogue: 5,")]


def sizes(ass):
    return [int(s) for s in re.findall(r"Dialogue: 5,.*?\\fs(\d+)", ass)]


class BuiltInStyle(unittest.TestCase):
    """With no style saved, every short comes out exactly as Clips 1.0.7 made it."""

    def test_the_built_in_style_makes_exactly_what_clips_made_before(self):
        with open(os.path.join(HERE, "golden_default_style.json"), encoding="utf-8") as f:
            before = json.load(f)
        now = style_cases.outputs(shorts)
        for part in before:
            self.assertEqual(now[part], before[part], part)

    def test_the_built_in_values_are_the_engine_values_of_before(self):
        e = style.engine()
        em = shorts.emphasis
        self.assertEqual(e["zooms"], {"most": em.MAX_ZOOMS, "every": em.ZOOM_EVERY, "apart": em.ZOOM_APART, "keep": em.KEEP})
        self.assertEqual((e["hook"], e["hook_seconds"], e["face_zoom"], e["gradual"]), (True, em.HOOK_SECONDS, em.ZOOM, False))
        self.assertEqual((e["game_every"], e["trim_max"], e["tighten"]), (em.GAME_EVERY, shorts.TRIM_MAX_SECONDS, False))
        self.assertEqual((e["caption_scale"], e["caption_words"], e["caption_letters"], e["font"], e["spoken"]),
                         (1.0, 3, 13, "Classic", None))
        self.assertEqual((e["looks"], e["colours"], e["tag"], e["language"]),
                         (shorts.TITLE_LOOKS, tuple(shorts.COLOURWAYS), shorts.TAG_TEXT, "en"))
        self.assertEqual(set(style.CAPTION_FONTS), set(shorts.CAPTION_FONTS))

    def test_a_short_records_the_style_it_was_made_with(self):
        got = make(made_with=mine(zoom_amount="More"))
        revision, values = style.of_short({"my_style": re.search(r"^My style: (.*)$", got["txt"], re.M).group(1)})
        self.assertEqual((revision, values["zoom_amount"]), (7, "More"))
        self.assertEqual(style.of_short({}), (0, style.DEFAULTS))


class EachSetting(unittest.TestCase):
    """Each setting changes what the program makes, the way the window says it does."""

    def test_open_on_a_teaser_never_and_its_length(self):
        self.assertIn("-ss\", \"14.400\", \"-t\", \"3.000", json.dumps(renders(make())[0][0]))
        never = make(made_with=mine(opening="Never"))
        self.assertNotIn("Hook:", never["txt"])
        self.assertEqual(json.dumps(renders(never)[0][0]).count("\"-i\""), 2)  # the clip and the sound, no teaser
        longer = make(made_with=mine(teaser_seconds=4))
        self.assertRegex(longer["txt"], r"Hook: Opens with 14\.4–18\.4 s")
        self.assertRegex(longer["txt"], r"Timeline: 0\.000 4\.000")

    def test_zoom_amount_finds_more_or_fewer_reactions(self):
        em = shorts.emphasis
        n = 400  # 40 s, a big reaction every 2.5 s
        rng = np.random.default_rng(1)
        track = {k: rng.random(n) * 0.5 for k in ("change", "mouth", "shift", "away", "up")}
        for at in range(20, n - 20, 25):
            track["change"][at:at + 5] += 6.0
            track["mouth"][at:at + 5] += 6.0
        heard = [{"start": t * 0.1, "end": t * 0.1 + 0.3, "raw": "oh"} for t in range(0, n, 12)]
        score, body, talking = em.score_moments(np.zeros(n * 1600, np.float32), heard, track, n * em.STEP)
        counts = {}
        for amount in ("Fewer", "Standard", "More"):
            z = style.engine({"zoom_amount": amount})["zooms"]
            counts[amount] = len(em.find_moments(score, body, talking, n * em.STEP, heard, **z))
        self.assertLess(counts["Fewer"], counts["Standard"])
        self.assertLess(counts["Standard"], counts["More"])

    def test_zoom_feel_hard_cut_or_eased_and_how_far(self):
        self.assertIn("[cam01]", graph(make()))
        self.assertIn("crop=800:450:", graph(make()))  # the face, a hard cut to 1.35 times
        self.assertIn("crop=720:404:", graph(make(made_with=mine(zoom_strength="Strong"))))  # 1.5 times
        eased = graph(make(made_with=mine(zoom_feel="Eased")))
        self.assertIn("zoompan=z='1+0.12*(", eased)
        self.assertNotIn("crop=800:450:", eased)
        self.assertIn("zoompan=z='1+0.20*(", graph(make(made_with=mine(zoom_feel="Eased", zoom_strength="Strong"))))

    def test_game_moment_zooms_off_or_more_often(self):
        self.assertIn("[game0z]", graph(make()))
        self.assertNotIn("game0", graph(make(made_with=mine(game_zooms="Off"))))
        em = shorts.emphasis
        loud = np.full(60 * 16000, 0.01, np.float32)
        for t in range(5, 58, 5):
            loud[t * 16000:t * 16000 + 4000] = 0.6
        counts = [len(em.game_moments(loud, [], 60.0, every=style.engine({"game_zooms": g})["game_every"]))
                  for g in ("Fewer", "Standard", "More")]
        self.assertEqual(counts, [2, 5, 10])

    def test_dead_air_trims_less_of_a_quiet_start(self):
        heard = style_cases.words(9.0)
        quiet = np.zeros(int(30 * 16000), np.float32)
        motion = [0.0] * 120
        self.assertRegex(make(seconds=30.0, heard=heard, sound=quiet, motion=motion)["txt"], r"Trimmed: 5\.0 s off the start")
        two = make(seconds=30.0, heard=heard, sound=quiet, motion=motion, made_with=mine(trim_start=2))
        self.assertRegex(two["txt"], r"Trimmed: 2\.0 s off the start")
        self.assertIn("Trimmed: nothing.", make(seconds=30.0, heard=heard, sound=quiet, motion=motion,
                                                made_with=mine(trim_start=0))["txt"])

    def still_middle(self, **values):
        heard = [w for w in style_cases.words() if w["start"] < 5] + style_cases.words(14.0)[:6]
        sound = np.full(int(30 * 16000), 0.01, np.float32)
        for w in heard:
            sound[int(w["start"] * 16000):int(w["end"] * 16000)] = 0.2
        motion = [5.0] * 24 + [0.5] * 28 + [5.0] * 68  # still from 6 s to 13 s
        return make(seconds=30.0, heard=heard, sound=sound, motion=motion, cam=False, made_with=mine(**values))

    def test_dead_air_in_the_middle_is_shortened_only_when_asked(self):
        plain = self.still_middle()
        self.assertNotIn("Cuts:", plain["txt"])
        tight = self.still_middle(shorten_pauses=True)
        self.assertIn("Shortened: 1 still, quiet stretch (6.2 s) in the middle.", tight["txt"])
        self.assertIn("Cuts: 6.250-12.500", tight["txt"])
        self.assertRegex(json.dumps(renders(tight)[0][0]), r'"-ss", "0.000", "-t", "6.250".*"-ss", "12.500", "-t", "17.500"')
        # every word is still captioned, in the shortened short's own time
        self.assertEqual(captions(renders(tight)[0][1]), captions(renders(plain)[0][1]))
        self.assertIn("Timeline: 0.000 0.000", tight["txt"])

    def test_caption_size_words_and_letters(self):
        plain = renders(make())[0][1]
        bigger = renders(make(made_with=mine(caption_size="Bigger")))[0][1]
        self.assertGreater(sum(sizes(bigger)), sum(sizes(plain)))
        self.assertTrue(all(s <= 172 for s in sizes(bigger)))
        one = captions(renders(make(made_with=mine(caption_words=1)))[0][1])
        self.assertTrue(all(len(line.split()) == 1 for line in one))
        roomy = captions(renders(make(made_with=mine(caption_letters=24)))[0][1])
        self.assertIn("ABSOLUTELY UNBELIEVABLE", roomy)
        self.assertNotIn("ABSOLUTELY UNBELIEVABLE", captions(plain))

    def test_caption_font_and_the_spoken_words_colour(self):
        ass = renders(make(made_with=mine(caption_font="Respawn", spoken_colour="Green")))[0][1]
        self.assertIn("Style: Cap,Clips Respawn,", ass)
        self.assertIn(r"{\c&H0014FF39&\fscx", ass)
        self.assertIn("Caption font: Respawn", make(made_with=mine(caption_font="Respawn"))["txt"])

    def test_title_looks_and_colours_in_rotation_or_fixed(self):
        picks = {shorts.pick_look(f"clip{i}", "Short", ("Slam", "Fill"), ("purple-gold",)) for i in range(30)}
        self.assertEqual(picks, {("Slam", "purple-gold"), ("Fill", "purple-gold")})
        got = make(made_with=mine(title_looks=["Neon"], title_colours=["pink-cyan"]))
        self.assertIn("Look: Neon, pink-cyan", got["txt"])
        long = shorts.pick_look("clip1", "A title much longer than twenty two letters", ("Outline",), ("red-yellow",))
        self.assertEqual(long, ("Stack", "red-yellow"))  # hollow letters don't read on a long title

    def test_channel_name_text_and_whether_it_shows(self):
        ass = renders(make(made_with=mine(channel_name="youtube.com/@someone")))[0][1]
        self.assertIn("YOUTUBE.COM/@SOMEONE", ass)
        self.assertNotIn("INVISERLIVE", ass)
        hidden = renders(make(made_with=mine(show_channel_name=False)))[0][1]
        self.assertNotIn(",Tag,", hidden.split("[Events]")[1])
        self.assertNotIn(",Bar,", hidden.split("[Events]")[1])

    def test_a_longer_channel_name_gets_a_wider_tab(self):
        out = []
        shorts.tag_events([(0, 5, 608)], ("Shadow", "red-yellow"), lambda *a: out.append(a), text="TWITCH.TV/AVERYLONGNAME1")
        width = int(re.search(r"l (\d+) 0", out[0][4]).group(1))
        self.assertGreater(width, shorts.text_width("TWITCH.TV/AVERYLONGNAME1", shorts.TAG_SIZE))

    def test_language_is_given_to_speech_to_text(self):
        asked = []

        class Model:
            def __init__(self, *a, **kw):
                pass

            def transcribe(self, audio, **kw):
                asked.append(kw["language"])
                return [], None

        with patch.dict(sys.modules, faster_whisper=SimpleNamespace(WhisperModel=Model)), \
                patch.object(shorts, "log", lambda m: None):
            shorts.transcribe("x.mp4", np.ones(16000, np.float32), language="es")
            shorts.transcribe("x.mp4", np.ones(16000, np.float32), language=style.engine({"language": "auto"})["language"])
        self.assertEqual(set(asked[:2]), {"es"})
        self.assertIn(None, asked)


class Precedence(unittest.TestCase):
    """Built-in, then the style, then a choice for one short. Safety limits last, never changed."""

    def test_a_choice_for_one_short_wins_over_the_style(self):
        got = make(font="Apex", look=("Shadow", "red-yellow"), made_with=mine(caption_font="Mochi", title_looks=["Neon"]))
        self.assertIn("Caption font: Apex", got["txt"])
        self.assertIn("Look: Shadow, red-yellow", got["txt"])
        asked = make(hook_at=11.0, made_with=mine(opening="Never"))
        self.assertIn("Hook: Opens with 11.0–14.0 s", asked["txt"])
        whole = make(trim=False, seconds=30.0, heard=style_cases.words(9.0), sound=np.zeros(30 * 16000, np.float32),
                     motion=[0.0] * 120, made_with=mine(trim_start=8, shorten_pauses=True))
        self.assertIn("Trimmed: off", whole["txt"])
        self.assertNotIn("Cuts:", whole["txt"])
        self.assertNotIn("zoompan", graph(make(zoom=False, made_with=mine(zoom_feel="Eased"))))

    def test_a_re_edit_plan_wins_over_the_style_its_short_was_made_with(self):
        info = {"my_style": style.snapshot(*mine(caption_font="Mochi", title_looks=["Neon"])), "url": "https://clips.twitch.tv/X"}
        self.assertEqual(shorts.plan_look({}, info)[0], "Neon")
        self.assertEqual(shorts.plan_look({"look": "Slam"}, info)[0], "Slam")

    def test_the_length_limit_is_never_part_of_a_style(self):
        tune = style.engine({"teaser_seconds": 4})
        with patch.object(shorts, "find_emphasis", lambda *a, **k: [(170.0, 172.0, 9.0, "face")]):
            plan, _, total = shorts.plan_emphasis("x", 0.0, 178.5, [], (0, 0, 9, 9), (1, 1, 2, 2), hook=True, zoom=False,
                                                  level=False, tune=tune)
            self.assertEqual((plan["teaser"], total), (None, 178.5))  # the ending stays; the teaser gives way
            with self.assertRaisesRegex(ValueError, "isn't room for a teaser"):
                shorts.plan_emphasis("x", 0.0, 178.5, [], (0, 0, 9, 9), (1, 1, 2, 2), hook_at=170.0, level=False, tune=tune)
        for key in ("max_clip_seconds", "min_left", "teaser_gives_way"):
            self.assertNotIn(key, style.BY_KEY)


class AppTest(Stubbed):
    def setUp(self):
        super().setUp()
        self.stub(app, STYLE=None, _jobs={}, task_state=lambda: {"exists": False, "on": False})


class SavedStyle(AppTest):
    def setUp(self):
        super().setUp()
        self.path = style.path_in(shorts.STATE)

    def test_missing_file_is_the_built_in_style(self):
        now = style.read(self.path)
        self.assertEqual((now["values"], now["revision"], now["problem"]), (style.DEFAULTS, 0, None))
        self.assertEqual(shorts.my_style(), (0, style.DEFAULTS))

    def test_a_file_that_cant_be_read_or_is_newer_is_kept_and_the_built_in_style_used(self):
        os.makedirs(shorts.STATE)
        for text, why in (("{not json", "can't be read"), (json.dumps({"schema": 9, "values": {"zoom_amount": "More"}}), "newer Clips"),
                          (json.dumps([1, 2]), "can't be read"),
                          (json.dumps({"schema": 1, "revision": "x", "values": {}}), "can't be read"),
                          (json.dumps({"schema": 1, "revision": 2, "values": {}, "history": [1]}), "can't be read")):
            with open(self.path, "w", encoding="utf-8") as f:
                f.write(text)
            now = style.read(self.path)
            self.assertIn(why, now["problem"])
            self.assertEqual(now["values"], style.DEFAULTS)
            self.assertEqual(shorts.my_style(), (0, style.DEFAULTS))
            result = style.set_value("zoom_amount", "More", path=self.path)
            self.assertFalse(result["ok"])
            self.assertIn("Move or fix that file first", result["error"])
            with self.assertRaises(ValueError):
                style.undo(self.path, "you")
            with open(self.path, encoding="utf-8") as f:
                self.assertEqual(f.read(), text)
            self.assertIn("built-in style", app.Api().state()["style"]["problem"])
            self.assertIn(why, app.Api().style_state()["problem"])
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(style.cli(["show"], self.path), 0)

    def test_saved_atomically_with_a_revision_and_history_and_undo(self):
        style.set_value("caption_size", "bigger", "an agent", path=self.path)
        style.save(self.path, {"zoom_amount": "More", "opening": "Never"}, "you")
        now = style.read(self.path)
        self.assertEqual((now["revision"], now["values"]["caption_size"], now["values"]["zoom_amount"]), (2, "Bigger", "More"))
        self.assertEqual([h["by"] for h in now["history"]], ["an agent", "you"])
        self.assertEqual(now["history"][1]["changes"], ["Open on a teaser · Show a later moment first: Automatic → Never",
                                                        "Zooms on your reactions · How many: Standard → More"])
        self.assertEqual(os.listdir(shorts.STATE), ["style.json"])
        style.undo(self.path, "an agent")
        self.assertEqual(style.read(self.path)["values"], dict(style.DEFAULTS, caption_size="Bigger"))
        style.undo(self.path, "you")
        self.assertEqual(style.read(self.path)["values"], style.DEFAULTS)
        with self.assertRaisesRegex(ValueError, "nothing to undo"):
            style.undo(self.path, "you")
        self.assertEqual(style.read(self.path)["revision"], 4)

    def test_a_change_made_on_an_old_revision_is_refused(self):
        style.set_value("caption_size", "Bigger", "an agent", path=self.path)
        with self.assertRaisesRegex(ValueError, "changed meanwhile"):
            style.save(self.path, {"zoom_amount": "More"}, "you", expect=0)
        self.assertFalse(app.Api().style_save({"zoom_amount": "More"}, 0)["ok"])
        self.assertTrue(app.Api().style_save({"zoom_amount": "More"}, 1)["ok"])
        style.set_value("opening", "Never", "an agent", path=self.path)
        self.assertFalse(app.Api().style_undo(2)["ok"])  # the window's history didn't show the agent's change
        self.assertEqual(style.read(self.path)["values"]["opening"], "Never")
        self.assertTrue(app.Api().style_undo(3)["ok"])
        self.assertEqual(style.read(self.path)["values"]["opening"], "Automatic")

    def test_a_save_waits_out_a_moment_when_windows_has_the_file_open(self):
        real, calls = os.replace, []
        def busy(a, b, fails):
            calls.append(a)
            if len(calls) <= fails:
                raise PermissionError(13, "in use")
            real(a, b)
        with unittest.mock.patch.object(style.os, "replace", lambda a, b: busy(a, b, 2)):
            self.assertTrue(style.set_value("caption_size", "Bigger", path=self.path)["ok"])
        calls.clear()
        with unittest.mock.patch.object(style.os, "replace", lambda a, b: busy(a, b, 99)):
            got = style.set_value("zoom_amount", "More", path=self.path)
        self.assertEqual((got["ok"], "busy" in got["error"]), (False, True))
        self.assertEqual(style.read(self.path)["values"]["zoom_amount"], "Standard")
        self.assertEqual([f for f in os.listdir(shorts.STATE) if f.endswith(".tmp")], [])

    def test_reset_goes_back_to_the_built_in_style_and_can_be_undone(self):
        style.set_value("caption_size", "Bigger", path=self.path)
        style.reset(self.path, "you")
        self.assertEqual(style.read(self.path)["values"], style.DEFAULTS)
        style.undo(self.path, "you")
        self.assertEqual(style.read(self.path)["values"]["caption_size"], "Bigger")

    def test_the_watcher_makes_new_shorts_in_the_saved_style(self):
        self.assertIn("Caption font: Classic", make(state=shorts.STATE)["txt"])
        style.set_value("caption_font", "Mochi", path=self.path)
        got = make(state=shorts.STATE)  # make_short given no style reads the saved one, as the watcher's does
        self.assertIn("Caption font: Mochi", got["txt"])
        self.assertEqual(style.of_short({"my_style": re.search(r"^My style: (.*)$", got["txt"], re.M).group(1)})[0], 1)


class TheCommand(Stubbed):
    """`clips-cli style ...`: the door agents use."""

    def cli(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = style.cli(list(args), style.path_in(shorts.STATE))
        return code, out.getvalue()

    def test_set_checks_the_value_and_refuses_with_the_reason_and_what_is_allowed(self):
        cases = [(("set", "zoomies", "1"), "there is no setting 'zoomies'. The settings are: opening, teaser_seconds"),
                 (("set", "caption_letters", "30"), "out of range: caption_letters is a number from 8 to 24"),
                 (("set", "teaser_seconds", "2.7"), "in steps of 0.5"),
                 (("set", "zoom_amount", "Loads"), "zoom_amount is one of: Fewer, Standard, More"),
                 (("set", "title_looks", "Shadow, Sparkle"), "'Sparkle' is not allowed"),
                 (("set", "channel_name", "<script>"), "up to 24 letters"),
                 (("set", "show_channel_name", "maybe"), "yes or no")]
        for args, why in cases:
            code, said = self.cli(*args)
            self.assertEqual(code, 2, args)
            self.assertIn("Refused: ", said)
            self.assertIn(why, said, args)
        self.assertFalse(os.path.exists(style.path_in(shorts.STATE)))

    def test_set_show_undo_and_reset_with_who_did_it(self):
        self.assertEqual(self.cli("set", "zoom-amount", "more")[0], 0)
        code, said = self.cli("set", "language", "Spanish")
        self.assertIn("Saved as revision 2: Language you speak · For the captions: English → Spanish", said)
        self.assertIn("Shorts already made keep their look", said)
        self.assertEqual(self.cli("set", "title_looks", "slam,", "neon")[0], 0)
        shown = self.cli("show")[1]
        self.assertIn("zoom_amount = More   (built-in: Standard)", shown)
        self.assertIn("title_looks = Slam, Neon", shown)
        self.assertRegex(shown, r"3\. .* by an agent: Big text looks")
        self.assertRegex(shown, r"1\. .* by an agent: Zooms on your reactions")
        self.assertEqual(self.cli("undo")[0], 0)
        self.assertEqual(style.read(style.path_in(shorts.STATE))["values"]["title_looks"], list(style.TITLE_LOOKS))
        self.assertEqual(self.cli("reset")[0], 0)
        self.assertEqual(style.read(style.path_in(shorts.STATE))["values"], style.DEFAULTS)
        self.assertEqual(self.cli("reset"), (2, "Refused: That is already your style.\n"))

    def test_shorts_py_hands_style_to_the_command(self):
        with patch.object(sys, "argv", ["shorts.py", "style", "set", "caption_size", "Bigger"]), \
                patch.object(shorts, "lower_priority", lambda: None), \
                contextlib.redirect_stdout(io.StringIO()), self.assertRaises(SystemExit) as done:
            shorts.main()
        self.assertEqual(done.exception.code, 0)
        self.assertEqual(style.read(style.path_in(shorts.STATE))["values"]["caption_size"], "Bigger")


class StableRemakes(AppTest):
    """A short keeps its look when its big text or trim changes, whatever the style is now."""

    def made(self, name, snapshot=None, opening="auto"):
        self.short(name, "https://clips.twitch.tv/Abc-1")
        with open(os.path.join(self.out, name + ".txt"), "a", encoding="utf-8") as f:
            f.write(f"Caption font: Mochi\nLook: Slam, purple-gold\nOpening: {opening}\n"
                    + (f"My style: {snapshot}\n" if snapshot else ""))
        return name + ".mp4"

    def args_of(self, api_call):
        started = []
        with patch.object(app.Api, "_start", lambda s, label, args, after=None, key=None: started.append(args) or "j"):
            api_call()
        return started[-1]

    def test_a_new_title_or_trim_keeps_the_style_the_short_was_made_with(self):
        style.set_value("caption_size", "Bigger", path=style.path_in(shorts.STATE))
        then = style.snapshot(*mine(zoom_amount="More", caption_words=1))
        name = self.made("GTA", then)
        api = app.Api()
        for args in (self.args_of(lambda: api.retitle(name, "NEW WORDS")), self.args_of(lambda: api.untrim(name))):
            self.assertEqual(args[args.index("--my-style") + 1], then)
            self.assertEqual(args[args.index("--caption-font") + 1], "Mochi")
        self.assertEqual(style.of_short({"my_style": then}), mine(zoom_amount="More", caption_words=1))

    def test_a_short_from_before_my_style_keeps_the_built_in_style(self):
        style.set_value("caption_font", "Respawn", path=style.path_in(shorts.STATE))
        name = self.made("Old")
        args = self.args_of(lambda: app.Api().retitle(name, "NEW WORDS"))
        self.assertEqual(style.of_short({"my_style": args[args.index("--my-style") + 1]}), (0, style.DEFAULTS))

    def test_remake_with_my_style_is_a_separate_choice_and_uses_the_saved_style(self):
        style.set_value("caption_font", "Respawn", path=style.path_in(shorts.STATE))
        name = self.made("GTA", style.snapshot(0, style.DEFAULTS), opening="12.500")
        state = app.Api().state()["items"][0]
        self.assertFalse(state["inMyStyle"])
        args = self.args_of(lambda: app.Api().restyle(name))
        revision, values = style.of_short({"my_style": args[args.index("--my-style") + 1]})
        self.assertEqual((revision, values["caption_font"]), (1, "Respawn"))
        self.assertNotIn("--caption-font", args)
        self.assertNotIn("--look", args)
        self.assertEqual(args[args.index("--hook-at") + 1], "12.500")  # his own choice of opening stays

    def test_a_new_version_from_a_plan_keeps_the_shorts_style(self):
        made = []

        def fake_ass(words, duration, title, big=(), bodies=(), font="Classic", look=None, tune=None, **kw):
            made.append((font, look, tune))
            return ""

        self.stub(shorts, build_ass=fake_ass, join_pieces=lambda s, p: os.path.join(self.tmp.name, "j.mp4"),
                  render=lambda *a, **k: open(a[3], "w").close(), probe=lambda p: (1920, 1080, 30.0),
                  caption_words=lambda src, language="en": [], sound_track=lambda *a: None)
        self.stub(shorts.camfind, has_live_captions=lambda s: False, find_cam=lambda s: {"crop": None})
        info = {"my_style": style.snapshot(*mine(caption_font="Apex", caption_words=2, title_looks=["Fill"])),
                "url": "https://clips.twitch.tv/Abc-1", "caption_font": "Apex"}
        style.set_value("caption_words", 4, path=style.path_in(shorts.STATE))
        os.makedirs(shorts.WORK)
        out = shorts.make_version("src.mp4", {"keep": [[0, 20]]}, info, "GTA.mp4", 2, out_dir=self.out)
        font, look, tune = made[0]
        self.assertEqual((font, look[0], tune["caption_words"]), ("Apex", "Fill", 2))
        with open(os.path.splitext(out)[0] + ".txt", encoding="utf-8") as f:
            self.assertEqual(style.of_short(shorts.read_txt(f.name))[1]["caption_words"], 2)


class Window(AppTest):
    def test_the_panel_lists_every_setting_with_the_saved_values_and_history(self):
        style.set_value("caption_size", "Bigger", "an agent", path=style.path_in(shorts.STATE))
        st = app.Api().style_state()
        self.assertEqual([s["key"] for s in st["settings"]], list(style.DEFAULTS))
        self.assertEqual((st["values"]["caption_size"], st["revision"], st["canUndo"]), ("Bigger", 1, True))
        self.assertEqual(st["history"][0]["by"], "an agent")
        self.assertNotIn("before", st["history"][0])

    def test_style_set_is_the_one_call_for_a_make_this_my_default_button(self):
        self.assertEqual(app.Api().style_set("caption_font", "Mochi")["ok"], True)
        self.assertEqual(app.Api().style_set("caption_font", "Comic Sans")["ok"], False)
        self.assertEqual(style.read(style.path_in(shorts.STATE))["history"][-1]["by"], "you")

    def test_a_preview_makes_his_short_again_in_the_draft_style_beside_it_and_saves_nothing(self):
        self.short("GTA", "https://clips.twitch.tv/Abc-1", "NO WAY")
        started = []
        self.stub(app.Api, _job=lambda s, label, args, after=None, key=None, compare=False: started.append((args, after, key)) or "j")
        r = app.Api().style_preview("GTA.mp4", {"caption_size": "Bigger"})
        self.assertTrue(r["ok"])
        args, after, key = started[0]
        self.assertEqual(args[args.index("--out") + 1], os.path.join(self.out, "style preview"))
        self.assertEqual(style.of_short({"my_style": args[args.index("--my-style") + 1]})[1]["caption_size"], "Bigger")
        self.assertIn("--offline-only", args)
        self.assertEqual(args[args.index("--title") + 1], "NO WAY")
        self.assertFalse(os.path.exists(style.path_in(shorts.STATE)))
        self.assertFalse(app.Api().style_preview("GTA.mp4", {"caption_size": "Huge"})["ok"])
        made = os.path.join(self.out, "style preview", "GTA.mp4")
        open(made, "w").close()
        self.addCleanup(app._style_preview.clear)
        after(made)
        preview = app.Api().style_state()["preview"]
        self.assertEqual((preview["short"], preview["name"]), ("GTA.mp4", "GTA.mp4"))
        self.assertEqual([i["name"] for i in app.Api().state()["items"]], ["GTA.mp4"])  # never listed to judge

    def test_a_make_from_the_window_carries_the_saved_style(self):
        style.set_value("caption_font", "Mochi", path=style.path_in(shorts.STATE))
        started = []
        self.stub(app.Api, _start=lambda s, label, args, after=None, key=None: started.append(args) or "j")
        app.Api().make("https://clips.twitch.tv/Abc-1", "")
        self.assertEqual(style.of_short({"my_style": started[0][started[0].index("--my-style") + 1]}), (1, style.merged({"caption_font": "Mochi"})))

    def test_a_trial_window_keeps_its_style_in_the_trial_folder(self):
        saved = (app.STYLE, app.TRIAL, app.IDS, app.DROPS, app.REEDITS, app.SCORES, app.OLD_SCORES)
        try:
            app.use_folder(self.out)
            app.Api().style_set("caption_size", "Bigger")
            self.assertTrue(os.path.isfile(os.path.join(self.out, "style.json")))
            self.assertFalse(os.path.exists(style.path_in(shorts.STATE)))
        finally:
            app.STYLE, app.TRIAL, app.IDS, app.DROPS, app.REEDITS, app.SCORES, app.OLD_SCORES = saved


if __name__ == "__main__":
    unittest.main()
