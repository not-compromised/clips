"""Exercise the real Clips panel with two simulated playback clocks and an in-memory save."""
import json
import sys
import unittest
from pathlib import Path

from playwright.sync_api import sync_playwright


class Judging(unittest.TestCase):
    def setUp(self):
        pw = sync_playwright().start()
        self.addCleanup(pw.stop)
        browser = pw.chromium.launch(channel="msedge" if sys.platform == "win32" else None)
        self.addCleanup(browser.close)
        self.page = browser.new_page(viewport={"width": 960, "height": 640})
        self.page.goto((Path(__file__).resolve().parents[1] / "clips/ui/index.html").as_uri())
        self.page.evaluate("""() => {
          window.saved = [];
          window.pywebview = {api: {note: async (...args) => { saved.push(args); return {ok:true}; }}};
          const clip = label => ({label, name: label + ".mp4", file: "", scores: {}, info: {}, note: "First thought"});
          sel = "trial";
          S = {categories: ["Moment","Hook","Framing","Captions","Title","Overall"], jobs: [],
               items: [{...clip("A"), key: sel, version: 2, rounds: [], finalScores: {}, pair: [clip("A"), clip("B")]}]};
          renderShort(true);
          for (const [id, time] of [["video", 2.25], ["videoB", 65.75]]) {
            const player = document.getElementById(id);
            Object.defineProperty(player, "currentTime", {value: time});
            Object.defineProperty(player, "paused", {value: true, writable: true});
            player.pause = () => { player.paused = true; };
            player.play = () => { player.paused = false; player.dispatchEvent(new Event("play")); };
          }
        }""")

    def test_release_notice_is_once_per_build_and_stays_in_activity(self):
        self.page.evaluate('Object.assign(S, {watcher:{on:false}, log:[], installedVersion:"1.0.3"}); renderStrip()')
        self.page.click('[data-strip-act="news"]')
        self.assertIn("1.0.3", self.page.inner_text(".news"))
        self.assertIn("Open from here", self.page.inner_text(".news"))
        self.page.click('[data-act="close"]')
        self.page.evaluate("renderStrip()")
        self.assertEqual(self.page.inner_text("#strip"), "")
        self.page.click("#activityBtn")
        self.assertTrue(self.page.is_visible(".news"))
        self.page.evaluate('showActivity(false); S.installedVersion="1.0.4"; renderStrip()')
        self.page.click('[data-strip-act="dismissNews"]')
        self.assertEqual(self.page.evaluate('localStorage.getItem("seenBuild")'), "1.0.4")

    def test_pending_update_takes_priority_and_waits_for_a_render(self):
        self.page.evaluate('renderStrip()')
        self.assertEqual(self.page.inner_text("#strip"), "")
        self.page.evaluate('Object.assign(S, {installedVersion:"1.0.3", update:"1.0.4", jobs:[{state:"running"}]}); renderStrip()')
        self.assertIn("1.0.3 → 1.0.4", self.page.inner_text("#strip"))
        self.assertTrue(self.page.is_disabled('[data-strip-act="update"]'))
        self.assertEqual(self.page.locator('[data-strip-act="news"]').count(), 0)
        self.page.evaluate("S.jobs=[]; renderStrip()")
        self.assertTrue(self.page.is_enabled('[data-strip-act="update"]'))

    def test_switching_stops_the_other_audio_and_does_not_autoplay(self):
        self.page.keyboard.press("Space")
        self.assertFalse(self.page.evaluate("video.paused"))
        self.page.keyboard.press("b")
        self.assertTrue(self.page.evaluate("video.paused && videoB.paused"))
        self.page.keyboard.press("Space")
        self.page.evaluate("video.play()")
        self.assertTrue(self.page.evaluate("videoB.paused && !video.paused && side === 'A'"))

    def test_mark_appends_to_only_the_selected_version_and_saves(self):
        self.page.click('[data-side="B"]')
        self.page.keyboard.press("Space")
        self.page.select_option(".moment", label="Keep this for context")
        self.assertTrue(self.page.evaluate("videoB.paused && inNote()"))
        self.page.keyboard.type(" please")
        self.page.evaluate("flush()")
        expected = "First thought\n[Short v2 B @ 1:05.7] Keep this for context please"
        self.assertEqual(self.page.evaluate("saved.at(-1)"), ["trial", "B.mp4", expected, "B"])
        self.page.click('[data-side="A"]')
        self.assertEqual(self.page.input_value(".note"), "First thought")

    def test_mark_shortcut_pauses_without_writing_until_a_choice(self):
        self.page.keyboard.press("Space")
        self.page.keyboard.press("m")
        self.assertTrue(self.page.evaluate("video.paused && document.activeElement.matches('.moment')"))
        self.assertEqual(self.page.input_value(".note"), "First thought")

    def test_no_captions_warning_names_the_affected_side(self):
        self.page.evaluate("selected().pair[1].info.said = '(no speech found)'; renderShort(true)")
        self.assertEqual(self.page.inner_text(".meta .warn"), "No captions on B")

    def test_first_cut_can_open_on_the_playhead_or_remove_the_teaser(self):
        self.assertEqual(self.page.locator('[data-act="teaser"]').count(), 0)
        self.page.evaluate("""() => {
          Object.assign(selected(), {version: 1, pair: null, info: {source: "trial", hook: "Opens with a teaser"}});
          window.pywebview.api.teaser = async (...args) => { saved.push(args); return {ok:true}; };
          refresh = async () => {};
          fixOpen = sel;
          renderShort(true);
          video.play();
        }""")
        self.page.click('[data-act="teaser"]')
        self.assertTrue(self.page.evaluate("video.paused"))
        self.page.click('[data-act="noTeaser"]')
        self.assertEqual(self.page.evaluate("saved"), [["A.mp4", 2.25], ["A.mp4", None]])

    def test_first_cut_font_choices_show_the_saved_selection_and_remake_once(self):
        self.assertEqual(self.page.locator("[data-font]").count(), 0)
        self.page.evaluate("""() => {
          Object.assign(selected(), {version: 1, pair: null, info: {source: "trial", caption_font: "Mochi"}});
          window.pywebview.api.set_caption_font = async (...args) => { saved.push(args); return {ok:true}; };
          refresh = async () => {};
          fixOpen = sel;
          renderShort(true);
          video.play();
        }""")
        self.assertEqual(self.page.locator("[data-font]").count(), 4)
        self.assertTrue(self.page.is_disabled('[data-font="Mochi"]'))
        self.page.click('[data-font="Respawn"]')
        self.assertEqual(self.page.evaluate("saved"), [["A.mp4", "Respawn"]])
        self.assertTrue(self.page.evaluate("video.paused"))

    def test_custom_mark_does_not_send_or_change_scores(self):
        self.page.evaluate("selected().pair = null; renderShort(true)")
        self.page.select_option(".moment", value="custom")
        self.page.keyboard.type("Start here")
        self.assertEqual(self.page.input_value(".note"), "First thought\n[Short v2 @ 0:02.2] Start here")
        self.assertEqual(self.page.evaluate("selected().scores"), {})
        self.page.keyboard.press("Escape")
        self.page.keyboard.press("f")
        self.assertEqual(self.page.locator(".moment").count(), 0)

    def open_comparison(self, ready=True):
        self.page.set_default_timeout(3500)
        self.page.evaluate(
            """ready => {
          Object.assign(selected(), {version:1, pair:null, info:{source:"file.mp4", title:"<demo>"}, posted:{}});
          const r = {ok:true, id:"123", tips:[], source:"", profiles:{Comedy:["Stack","pink-cyan","Mochi",5,true]},
            fonts:["Mochi"],looks:["Stack"],colours:["pink-cyan"],
            data:{camera:true,start:0, duration:8,seconds:15,warnings:[],omitted:0,suggestion:"Comedy",
              reason:"A setup",title:"Title",moments:[],beats:[],rows:[{start:2,end:2.5,raw:"test",issues:["Timing"]}],
              hooks:[{name:"Cold open",range:null},{name:"Question",range:[1,3],why:"What?"}]}};
          if (ready) r.preview={file:"",name:"abc.mp4",font:"Mochi",look:"Stack",seconds:12,changes:"Hook; Zoom",
            options:{profile:"Comedy",opening:"Cold open"}};
          window.pywebview.api.cut_preview = async (name,act,p) => {
            if (act === "open") return r;
            saved.push([act,p]); return {ok:act!=="render",error:"test stop"};
          };
          refresh = async () => {};
          renderShort(true);
          video.play();
        }""",
            ready,
        )
        self.page.click('[data-act="experiment"]')
        self.page.wait_for_selector("#cuts[open]")

    def test_preview_never_autoplays_or_changes_the_judging_underneath(self):
        self.open_comparison()
        self.assertTrue(self.page.evaluate("video.paused && cuA.paused && cuB.paused"))
        self.page.evaluate('cuA.pause=()=>window.pausedA=true; cuB.dispatchEvent(new Event("play"))')
        self.assertTrue(self.page.evaluate("window.pausedA"))
        self.page.keyboard.press("9")
        self.page.click('[data-cu="vote:B"]')
        self.assertIn("Score all six", self.page.inner_text("#cuMessage"))
        self.assertEqual(self.page.evaluate("saved"), [])
        self.page.keyboard.press("Escape")
        self.assertFalse(self.page.is_visible("#cuts"))
        self.assertEqual(self.page.evaluate("selected().scores"), {})

    def test_comparing_and_adopting_are_distinct_clicks(self):
        self.open_comparison()
        for field in self.page.locator("[data-rating]").all():
            field.select_option("8")
        self.page.fill("#cuReason", "I like the pause")
        self.page.click('[data-cu="vote:A"]')
        self.assertEqual(self.page.locator('[data-cu="use"]').count(), 0)
        self.page.click('[data-cu="vote:B"]')
        self.assertEqual(self.page.evaluate("saved.map(s=>s[0])"), ["vote", "vote"])
        self.assertEqual(self.page.evaluate("saved[1][1].why"), "I like the pause")
        self.page.click('[data-cu="use"]')
        self.assertEqual(self.page.evaluate("saved.at(-1)[0]"), "use")

    def test_preview_keeps_corrections_across_tabs_and_failed_render(self):
        self.open_comparison(False)
        self.page.click('[data-tabcut="Captions"]')
        self.page.fill('[data-word="raw"]', "Kiwi")
        self.page.select_option('[data-word="speaker"]', "Chat")
        self.page.check('[data-word="accent"]')
        self.page.click('[data-tabcut="Opening"]')
        self.page.check('[value="Question"]')
        self.page.click('[data-tabcut="Zooms"]')
        self.page.click('[data-cu="aim"]')
        self.page.click("#cuAim")
        self.page.click('[data-cu="render"]')
        options = self.page.evaluate("saved[0][1].options")
        self.assertEqual(options["opening"], "Question")
        self.assertEqual(len(options["manual"]), 1)
        self.assertEqual(options["rows"][0]["speaker"], "Chat")
        self.assertTrue(options["rows"][0]["accent"])
        self.page.click('[data-tabcut="Captions"]')
        self.assertEqual(self.page.input_value('[data-word="raw"]'), "Kiwi")

    def test_live_editing_is_only_saved_on_request(self):
        self.page.evaluate("""() => {
          Object.assign(S, {watcher:{on:false},log:[]});
          window.pywebview.api.stream_editing=async m=>{ if (m) saved.push(m); return {ok:true,mode:"Full quality"}; };
        }""")
        self.page.click("#activityBtn")
        self.page.click("[data-mode]")
        # A short dialog fits its content instead of filling the window with empty bands.
        self.assertLess(self.page.evaluate("document.getElementById('cuts').getBoundingClientRect().height"), 500)
        self.page.check('[value="Balanced"]')
        self.assertEqual(self.page.evaluate("saved"), [])
        self.page.click('[data-cu="mode"]')
        self.assertEqual(self.page.evaluate("saved"), ["Balanced"])

    def test_a_comparison_job_never_says_the_short_is_being_remade(self):
        self.page.evaluate("""() => {
          selected().posted = {};
          S.jobs = [{label:"Render comparison", compare:true, state:"running", key:sel, line:"Making the new cut"}];
          renderShort(true);
        }""")
        self.assertIn("This short stays as it is", self.page.evaluate('veil.textContent'))
        self.assertNotIn("remade", self.page.evaluate("document.body.innerHTML"))
        self.page.evaluate('S.jobs[0].compare = false; renderShort(true)')
        self.assertIn("Remaking this short", self.page.evaluate('veil.textContent'))


class MyStyle(unittest.TestCase):
    """The My style panel against the program's own list of settings, with the saves kept in memory."""

    def setUp(self):
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "clips"))
        import style
        settings = [{"key": x.key, "group": x.group, "label": x.label, "kind": x.kind, "allowed": x.allowed, "low": x.low,
                     "high": x.high, "step": x.step, "help": x.help, "default": style.DEFAULTS[x.key]} for x in style.SETTINGS]
        state = {"values": style.DEFAULTS, "revision": 3, "problem": None, "history": [], "canUndo": False,
                 "settings": settings, "languages": style.LANGUAGES, "preview": None, "names": "names.txt"}
        pw = sync_playwright().start()
        self.addCleanup(pw.stop)
        browser = pw.chromium.launch(channel="msedge" if sys.platform == "win32" else None)
        self.addCleanup(browser.close)
        self.page = browser.new_page(viewport={"width": 1280, "height": 800})
        self.page.goto((Path(__file__).resolve().parents[1] / "clips/ui/index.html").as_uri())
        self.page.evaluate("""state => {
          window.saved = [];
          window.answer = null;
          window.pywebview = {api: {
            style_state: async () => structuredClone(state),
            style_save: async (values, revision) => { saved.push([values, revision]);
              return answer || {...structuredClone(state), ok: true, revision: revision + 1, values: {...state.values, ...values}}; },
            state: async () => S,
          }};
          S = {categories: [], jobs: [], items: [{key: "k", name: "GTA.mp4", file: "", id: "C-4", info: {url: "u", title: "NO WAY"}}]};
          window.refresh = async () => {};
        }""", state)
        self.page.click("#styleBtn")
        self.page.wait_for_selector("#mystyle[open] .ms-group")

    def test_every_setting_shows_and_save_sends_only_what_changed_for_new_shorts(self):
        groups = self.page.eval_on_selector_all(".ms-group h3", "els => els.map(e => e.textContent.trim())")
        self.assertEqual(len(groups), 10)
        self.assertEqual(self.page.get_attribute('[data-ms="save"]', "aria-disabled"), "true")
        self.page.click('[data-key="zoom_amount"][data-value="More"]')
        self.page.select_option('[data-key="caption_letters"]', "16")
        self.page.uncheck('[data-key="show_channel_name"]')
        self.assertIn("3 settings changed, not saved yet", self.page.inner_text("#msMessage"))
        self.page.click('[data-ms="save"]')
        self.page.wait_for_function("saved.length === 1")
        self.assertEqual(self.page.evaluate("saved[0]"),
                         [{"zoom_amount": "More", "caption_letters": 16, "show_channel_name": False}, 3])
        self.assertIn("New shorts use it from now on", self.page.inner_text("#msMessage"))
        self.assertEqual(self.page.get_attribute('[data-ms="save"]', "aria-disabled"), "true")

    def test_a_refused_save_says_why_and_keeps_the_changes(self):
        self.page.evaluate('answer = {ok: false, error: "Your style was changed meanwhile (an agent). Look at it again, then make your change."}')
        self.page.click('[data-key="opening"][data-value="Never"]')
        self.page.evaluate('''() => { const now = pywebview.api.style_state; pywebview.api.style_state = async () => {
          const st = await now(); return {...st, revision: 4, values: {...st.values, caption_size: "Bigger"}}; }; }''')
        self.page.click('[data-ms="save"]')
        self.page.wait_for_function("saved.length === 1")
        self.assertIn("changed meanwhile (an agent)", self.page.inner_text("#msMessage"))
        self.assertEqual(self.page.get_attribute('[data-key="opening"][data-value="Never"]', "aria-checked"), "true")
        self.assertEqual(self.page.get_attribute('[data-key="caption_size"][data-value="Bigger"]', "aria-checked"), "true")
        self.page.evaluate("answer = null")
        self.page.click('[data-ms="save"]')
        self.page.wait_for_function("saved.length === 2")
        self.assertEqual(self.page.evaluate("saved[1]"), [{"opening": "Never"}, 4])

    def test_a_preview_that_failed_says_why_in_the_panel(self):
        self.page.evaluate("""() => { S.jobs = [{key: "style preview", state: "failed", line: "It didn't work: Try again when Twitch confirms you are offline."}];
          document.querySelector("#mystyle").close(); }""")
        self.page.click("#styleBtn")
        self.assertIn("Twitch confirms you are offline", self.page.inner_text(".ms-empty"))

    def test_at_least_one_look_stays_ticked(self):
        for look in ("Shadow", "Stack", "Outline", "Slam", "Fill"):
            self.page.uncheck(f'[data-key="title_looks"][data-item="{look}"]')
        self.page.click('[data-key="title_looks"][data-item="Neon"]')
        self.assertTrue(self.page.is_checked('[data-key="title_looks"][data-item="Neon"]'))
        self.assertIn("Keep at least one ticked", self.page.inner_text("#msMessage"))

    def test_a_style_file_that_cant_be_read_is_shown_and_not_saved_over(self):
        self.page.evaluate("""() => { const real = pywebview.api.style_state;
          pywebview.api.style_state = async () => ({...await real(), problem: "Your saved style can't be read, so the built-in style is used."}); }""")
        self.page.click('[data-ms="close"]')
        self.page.click("#styleBtn")
        self.page.wait_for_selector(".ms-banner")
        self.page.click('[data-key="zoom_amount"][data-value="More"]')
        self.assertEqual(self.page.get_attribute('[data-ms="save"]', "aria-disabled"), "true")


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "clips"))
import insights  # noqa: E402


class Voice(unittest.TestCase):
    """Talking instead of typing: the note's Talk button and the Settings panel, with a stand-in for
    the microphone that hears one sentence."""

    def setUp(self):
        pw = sync_playwright().start()
        self.addCleanup(pw.stop)
        browser = pw.chromium.launch(channel="msedge" if sys.platform == "win32" else None)
        self.addCleanup(browser.close)
        self.page = browser.new_page(viewport={"width": 1280, "height": 800})
        self.page.goto((Path(__file__).resolve().parents[1] / "clips/ui/index.html").as_uri())
        self.page.evaluate("""() => {
          window.saved = []; window.calls = [];
          window.mic = {id: "addr-2", name: "Headset mic"};
          window.hears = {ok: true, text: "Open on the crash."};
          const mics = [{id: "addr-1", name: "Wave Cast"}, {id: "addr-2", name: "Headset mic"}];
          window.pywebview = {api: {
            note: async (...args) => { saved.push(args); return {ok: true}; },
            settings: async () => ({ok: true, mics, mic, missing: false, problem: ""}),
            set_mic: async id => { calls.push("set_mic " + id); mic = mics.find(m => m.id === id); return {ok: true, mics, mic, missing: false, problem: ""}; },
            voice_start: async () => { calls.push("start"); return mic ? {ok: true, mic: mic.name} : {ok: false, choose: true, error: "Pick the microphone to talk into first."}; },
            voice_level: async () => ({on: true, level: 0.5, seconds: 7}),
            voice_stop: async keep => { calls.push(keep ? "stop" : "throw away"); return keep ? hears : {ok: true, text: ""}; },
            state: async () => S,
          }};
          window.refresh = async () => {};
          const short = (key, note) => ({key, name: key + ".mp4", file: "", scores: {}, info: {}, note, version: 1, rounds: [], finalScores: {}, posted: {}});
          sel = "one";
          S = {categories: ["Moment","Hook","Framing","Captions","Title","Overall"], jobs: [], items: [short("one", "Good clip."), short("two", "")]};
          renderShort(true);
        }""")

    def test_talk_adds_what_was_said_to_the_end_of_the_note_and_saves_it(self):
        self.page.keyboard.press("t")
        self.page.wait_for_selector(".speak.on")
        self.page.wait_for_function("document.querySelector('.speak .secs').textContent === '0:07'")
        self.assertIn("Stop", self.page.inner_text(".speak"))
        self.page.click(".speak")
        self.page.wait_for_function("document.querySelector('textarea.note').value === 'Good clip. Open on the crash.'")
        self.assertIn("Talk", self.page.inner_text(".speak"))
        self.page.evaluate("flush()")
        self.assertEqual(self.page.evaluate("saved.at(-1)"), ["one", "one.mp4", "Good clip. Open on the crash.", ""])
        self.assertEqual(self.page.evaluate("calls"), ["start", "stop"])
        # Found in review, 2026-12-26: the note took the keyboard, so T typed a "t" and 7 typed a "7".
        self.assertFalse(self.page.evaluate("inNote()"))
        self.page.evaluate("() => { pywebview.api.score = async (...args) => { saved.push(args); return {ok: true}; }; }")
        self.page.keyboard.press("7")
        self.page.keyboard.press("t")
        self.page.wait_for_selector(".speak.on")
        self.page.keyboard.press("t")
        self.page.wait_for_function("document.querySelector('textarea.note').value === 'Good clip. Open on the crash. Open on the crash.'")
        self.assertEqual(self.page.evaluate("S.items[0].scores.Moment"), 7)

    def test_escape_throws_the_words_away(self):
        self.page.click(".speak")
        self.page.wait_for_selector(".speak.on")
        self.page.keyboard.press("Escape")
        self.page.wait_for_selector(".speak:not(.on):not(.busy)")
        self.page.evaluate("flush()")
        self.assertEqual(self.page.input_value("textarea.note"), "Good clip.")
        self.assertEqual(self.page.evaluate("[saved.length, calls.at(-1)]"), [0, "throw away"])

    def test_words_said_for_one_short_never_land_on_another(self):
        self.page.evaluate("""() => { const stop = pywebview.api.voice_stop;
          pywebview.api.voice_stop = keep => new Promise(done => { window.release = () => done(stop(keep)); }); }""")
        self.page.click(".speak")
        self.page.wait_for_selector(".speak.on")
        self.page.click(".speak")
        self.page.wait_for_selector(".speak.busy")
        self.page.evaluate("sel = 'two'; renderShort(true)")
        self.assertTrue(self.page.is_disabled(".speak"))  # one recording at a time
        self.page.evaluate("release()")
        self.page.wait_for_function("saved.length === 1")
        self.assertEqual(self.page.evaluate("saved[0]"), ["one", "one.mp4", "Good clip. Open on the crash.", ""])
        self.assertEqual(self.page.input_value("textarea.note"), "")
        self.assertTrue(self.page.is_enabled(".speak"))
        self.page.evaluate("sel = 'one'; renderShort(true)")
        self.assertEqual(self.page.input_value("textarea.note"), "Good clip. Open on the crash.")

    def test_changing_short_while_listening_writes_the_words_where_they_were_said(self):
        self.page.click(".speak")
        self.page.wait_for_selector(".speak.on")
        self.page.evaluate("sel = 'two'; renderShort(true)")
        self.page.wait_for_function("saved.length === 1")
        self.assertEqual(self.page.evaluate("saved[0]"), ["one", "one.mp4", "Good clip. Open on the crash.", ""])
        self.assertEqual(self.page.input_value("textarea.note"), "")

    def test_no_microphone_chosen_opens_settings_and_trying_one_shows_the_words(self):
        self.page.evaluate("mic = null")
        self.page.click(".speak")
        self.page.wait_for_selector("#settings[open] #stMic")
        self.assertIn("Pick the microphone", self.page.inner_text(".st-banner"))
        self.assertTrue(self.page.is_disabled('[data-st="test"]'))
        self.page.select_option("#stMic", label="Headset mic")
        self.page.wait_for_selector('[data-st="test"]:enabled')
        self.assertEqual(self.page.locator(".st-banner").count(), 0)
        self.page.click('[data-st="test"]')
        self.page.wait_for_selector(".st-meter.live")
        self.page.click('[data-st="test"]')
        self.page.wait_for_selector(".st-heard")
        self.assertIn("Open on the crash.", self.page.inner_text(".st-heard"))
        self.page.click('[data-st="close"]')
        self.assertEqual(self.page.input_value("textarea.note"), "Good clip.")  # a try-out writes nothing on a short
        self.assertEqual(self.page.evaluate("calls"), ["start", "set_mic addr-2", "start", "stop"])

    def test_a_microphone_that_gave_no_sound_opens_settings_and_says_which(self):
        self.page.evaluate('hears = {ok: false, choose: true, error: "Headset mic gave no sound at all. Check it is on, or pick another microphone in Settings."}')
        self.page.click(".speak")
        self.page.wait_for_selector(".speak.on")
        self.page.click(".speak")
        self.page.wait_for_selector("#settings[open] .st-banner")
        self.assertIn("Headset mic gave no sound at all", self.page.inner_text(".st-banner"))
        self.assertEqual(self.page.input_value("textarea.note"), "Good clip.")

    def test_closing_settings_ends_a_try_out_and_the_gear_opens_it(self):
        self.page.click("#settingsBtn")
        self.page.wait_for_selector("#settings[open] #stMic")
        self.assertEqual(self.page.input_value("#stMic"), "addr-2")
        # The judging keys rest while Settings is open, wherever in it the person last clicked.
        self.page.evaluate("() => { pywebview.api.score = async (...args) => { saved.push(args); return {ok: true}; }; }")
        self.page.click("#settings h3")
        self.page.keyboard.press("7")
        self.page.keyboard.press("t")
        self.assertEqual(self.page.evaluate("[saved.length, calls.length, S.items[0].scores.Moment ?? null]"), [0, 0, None])
        self.page.click('[data-st="test"]')
        self.page.wait_for_selector(".st-meter.live")
        self.page.keyboard.press("Escape")
        self.page.wait_for_function("!document.getElementById('settings').open && calls.at(-1) === 'throw away'")
        self.assertTrue(self.page.is_enabled(".speak"))


def six(overall, **rows):
    sc = {r: overall for r in insights.ROWS}
    sc.update(rows)
    return sc


def judged(day, overall, game="GTA VI", note=""):
    """One invented scores.json entry: a first cut sent once for changes, then finished."""
    return {"info": {"date": day, "game": game}, "rounds": [{"version": 1, "scores": six(overall, Captions=3),
            "note": note, "at": day + "T10:00:00"}], "final_scores": six(8), "sent": day + "T20:00:00"}


class WhatsWorking(unittest.TestCase):
    """The fourth tab in the real window's page, on numbers clips/insights.py worked out from invented judging."""

    def open(self, scores, items=(), size=(1364, 861), choices=None, mine=None, style_problem=None):
        pw = sync_playwright().start()
        self.addCleanup(pw.stop)
        browser = pw.chromium.launch(channel="msedge" if sys.platform == "win32" else None)
        self.addCleanup(browser.close)
        self.page = browser.new_page(viewport={"width": size[0], "height": size[1]})
        self.page.goto((Path(__file__).resolve().parents[1] / "clips/ui/index.html").as_uri())
        data = insights.build(scores, items, choices=choices, today=__import__("datetime").date(2026, 12, 17))
        if mine is not None or style_problem:
            data = insights.with_style(data, mine or __import__("style").merged(), style_problem)
            data["styleProblem"] = style_problem
        data.update(styles=["Teaser first", "Straight in", "Tight", "Full story"], cutStyles=["Chaos"])
        self.page.evaluate("""([data, items]) => {
          window.asked = 0;
          window.calls = [];
          window.pywebview = {api: {whats_working: async () => { asked++; return data; },
            style_set: async (...a) => { calls.push(["set", ...a]); return {ok: true, revision: 5, changes: ["Open on a teaser · Show a later moment first: Automatic → Never"]}; },
            style_undo: async (...a) => { calls.push(["undo", ...a]); return {ok: true}; }}};
          S = {categories: ["Moment","Hook","Framing","Captions","Title","Overall"], jobs: [], items, aside: [], drops: [],
               watcher: {on: false}, every: 15, log: [], last: "", stats: {styles: {}}, asks: []};
          refresh = async () => {};
        }""", [json.loads(json.dumps(data)), list(items)])
        self.page.click('.tab[data-tab="ww"]')
        self.page.wait_for_selector("#ww .answer")

    def plenty(self):
        scores = {}
        for w, (day, overall) in enumerate([("2026-11-23", 4), ("2026-11-30", 5), ("2026-12-07", 6), ("2026-12-14", 7)]):
            for n in range(3):
                scores[f"k{w}{n}"] = judged(day, overall, note="the captions are late")
        return scores

    def test_too_little_judging_says_so_and_draws_no_chart(self):
        self.open({"a": judged("2026-12-14", 5)})
        self.assertIn("Too early to say", self.page.inner_text("#ww .answer h2"))
        self.assertEqual(self.page.locator("#wwLine").count(), 0)
        self.assertIn("No chart yet", self.page.inner_text("#ww"))
        self.assertTrue(self.page.evaluate("document.body.classList.contains('ww-on')"))
        self.assertFalse(self.page.is_visible("#list"))

    def test_nothing_judged(self):
        self.open({})
        self.assertEqual(self.page.inner_text("#ww .answer h2"), "Nothing to go on yet.")
        self.assertIn("No notes yet", self.page.inner_text("#ww"))
        self.assertIn("No short is finished yet", self.page.inner_text("#ww"))

    def test_the_answer_and_readouts_by_keyboard_and_tap(self):
        self.open(self.plenty())
        self.assertEqual(self.page.inner_text("#ww .answer h2"),
                         "Your first cuts are getting better: Overall went from 4.5 to 6.5 in four weeks. "
                         "Captions is the weakest row now, at 3.0.")
        self.page.focus("#wwLine svg")
        self.assertIn("week of Dec 14", self.page.inner_text("#wwLine .ctip"))  # focus reads the latest week
        self.page.keyboard.press("ArrowLeft")
        tip = self.page.inner_text("#wwLine .ctip")
        self.assertIn("week of Dec 7", tip)
        self.assertIn("First cut 6.0 (3 shorts)", tip)
        self.page.keyboard.press("Escape")
        self.assertFalse(self.page.is_visible("#wwLine .ctip"))
        self.page.dispatch_event("#wwWork rect[data-i='0']", "pointerdown", {"pointerType": "touch"})
        self.assertIn("After one re-edit: 3", self.page.inner_text("#wwWork .ctip"))
        self.page.dispatch_event("#ww .answer h2", "pointerdown", {"pointerType": "touch"})
        self.assertFalse(self.page.is_visible("#wwWork .ctip"))  # a tap elsewhere puts it away

    def test_row_picker_redraws_the_chart_for_that_row(self):
        self.open(self.plenty())
        self.page.click('.pick[data-ww-row="Captions"]')
        self.assertIn("Captions", self.page.get_attribute("#wwLine svg", "aria-label"))
        self.assertEqual(self.page.get_attribute('#ww tr[data-ww-row="Captions"]', "class"), "choose on")

    def test_make_this_my_default_saves_to_my_style_with_its_undo(self):
        votes = {f"v{n}": {"pick": "B", "key": f"k0{n}", "pace": "Normal pace", "choices": {"Style": "Chaos", "Opening": "Cold open"}}
                 for n in range(3)}
        self.open(self.plenty(), choices=votes, mine=__import__("style").merged())
        buttons = self.page.locator('#ww [data-ww-style]')
        self.assertEqual(buttons.count(), 1)  # Cold open; Chaos has no setting, Normal pace is already My style
        self.assertIn("Clear winner · in My style", self.page.inner_text("#ww-wins-s"))
        buttons.first.click()
        self.page.wait_for_selector("#toasts .toast")
        self.assertIn("Saved to My style: Open on a teaser", self.page.inner_text("#toasts"))
        self.assertEqual(self.page.evaluate("calls"), [["set", "opening", "Never", "you"]])
        self.page.click('#toasts .toast button:text("Undo")')
        self.page.wait_for_function("calls.length === 2")
        self.assertEqual(self.page.evaluate("calls[1]"), ["undo", 5])  # the style's own Undo, for that revision
        self.assertIn("only under All games", self.page.inner_text("#ww-wins-s"))

    def test_a_refused_save_says_why_and_the_button_works_again(self):
        votes = {f"v{n}": {"pick": "B", "key": f"k0{n}", "pace": "Normal pace", "choices": {"Opening": "Cold open"}} for n in range(3)}
        self.open(self.plenty(), choices=votes, mine=__import__("style").merged())
        self.page.evaluate("pywebview.api.style_set = async () => ({ok: false, error: 'Your style file is busy. Try again in a moment.'})")
        self.page.click('#ww [data-ww-style="opening"]')
        self.page.wait_for_function("document.body.innerText.includes('Your style file is busy')")
        self.assertTrue(self.page.is_enabled('#ww [data-ww-style="opening"]'))

    def test_a_style_file_that_cant_be_read_is_said_under_what_wins(self):
        votes = {f"v{n}": {"pick": "B", "key": f"k0{n}", "pace": "Normal pace", "choices": {"Opening": "Cold open"}} for n in range(3)}
        self.open(self.plenty(), choices=votes, style_problem="Your saved style can't be read, so the built-in style is used.")
        self.assertIn("until My style can be read again", self.page.inner_text("#ww-wins-s"))
        self.assertEqual(self.page.locator("#ww [data-ww-style]").count(), 0)

    def test_buttons_take_you_to_the_shorts(self):
        items = [{"key": "k00", "id": "C-1", "sent": False, "posted": {}, "info": {}, "scores": {}, "finalScores": {},
                  "rounds": [], "name": "x.mp4", "file": "", "pair": None, "changes": False}]
        self.open(self.plenty(), items)
        self.page.click('[data-ww-to="todo"]')
        self.assertEqual(self.page.evaluate("[tab, sel, document.body.classList.contains('ww-on')]"), ["todo", "k00", False])

    def test_judge_them_opens_a_short_whose_reedit_ended(self):
        # A re-edit that came back without A and B waits in To judge for "Back to judging".
        items = [{"key": "k00", "id": "C-1", "sent": False, "posted": {}, "info": {}, "scores": {}, "finalScores": {},
                  "rounds": [], "name": "x.mp4", "file": "", "pair": None, "changes": True,
                  "reedit": {"status": "failed"}}]
        self.open(self.plenty(), items)
        self.page.click('[data-ww-to="todo"]')
        self.assertEqual(self.page.evaluate("[tab, sel]"), ["todo", "k00"])


if __name__ == "__main__":
    unittest.main()
