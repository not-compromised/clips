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


class Videos(unittest.TestCase):
    """The Videos tab over a stand-in for Python: what is pressed is what is asked of it."""

    def setUp(self):
        pw = sync_playwright().start()
        self.addCleanup(pw.stop)
        browser = pw.chromium.launch(channel="msedge" if sys.platform == "win32" else None)
        self.addCleanup(browser.close)
        self.page = browser.new_page(viewport={"width": 1380, "height": 900})
        self.errors = []
        self.page.on("pageerror", lambda e: self.errors.append(str(e)))
        self.page.goto((Path(__file__).resolve().parents[1] / "clips/ui/index.html").as_uri())
        self.page.evaluate("""() => {
          window.asked = [];
          const moment = (start, on, clips) => ({start, stream: "0:10:00", seconds: 30, clips, in: on, at: on ? 0 : null, score: 2});
          window.answer = {rows: ["Moments", "Pacing", "Sound", "Overall"], aside: [], auto: true, making: null, trial: false, problem: "", folder: "", trouble: [],
            items: [{key: "123", name: "A.mp4", path: "", version: 1, file: "", thumb: null, seconds: 600, size: 1e9, made: "2026-12-25T10:00:00",
              info: {title: "A <b>stream</b>", game: "A game", date: "2026-12-25", stream: "4:00:00", sound: "Sound", fault: "", left_out: ""},
              moments: [moment(100, true, 1), moment(500, true, 0), moment(900, false, 0)], scores: {}, note: "", finished: false, posted: null, title: "A stream", text: "Words"}]};
          const say = (name, reply) => async (...args) => { asked.push([name, ...args]); return typeof reply === "function" ? reply(...args) : reply || {ok: true}; };
          const it = () => answer.items[0];
          window.pywebview = {api: {
            state: async () => S, videos: async () => structuredClone(answer),
            saved_streams: async () => ({ok: true, streams: [{video: "123", title: "A stream", date: "2026-12-25", game: "A game", live: false, length: "4:00:00", here: true, aside: false},
              {video: "456", title: "Another", date: "2026-12-24", game: "A game", live: false, length: "2:00:00", here: false, aside: false}]}),
            make_video: say("make"), remake_video: say("remake"), copy: say("copy"), video_auto: say("auto", on => { answer.auto = on; return {ok: true}; }),
            video_score: say("score", (k, n, row, v) => { if (v) it().scores[row] = v; else delete it().scores[row]; return {ok: true}; }),
            video_note: say("note", (k, n, text) => { if (window.refuse) return {ok: false, error: "Not saved."}; if (n === it().name) it().note = text; return {ok: true}; }),
            video_finish: say("finish", (k, n, on) => { it().finished = on; return {ok: true}; }),
            video_text: say("text"), video_posted: say("posted", (k, n, on) => { it().posted = on ? "2026-12-25" : null; return {ok: true}; })}};
          S = {categories: ["Moment"], jobs: [], items: [], drops: [], aside: [], log: [], asks: [], stats: {count: 0}, watcher: {on: true}, every: 15, last: "", videos: {todo: 1, newest: {key: "123", name: "A.mp4", title: "A"}}};
          restored = true; tab = "videos"; render(true);
        }""")
        self.page.wait_for_selector("#vJudge .score")

    def tearDown(self):
        self.assertEqual(self.errors, [])

    def asked(self, name):
        return [a[1:] for a in self.page.evaluate("asked") if a[0] == name]

    def test_it_is_scored_by_keys_finished_and_ticked_as_posted(self):
        self.assertEqual(self.page.locator("#vPost").inner_text(), "")
        for key in "8790":
            self.page.keyboard.press(key)
            self.page.wait_for_timeout(60)
        self.assertEqual(self.asked("score"), [["123", "A.mp4", "Moments", 8], ["123", "A.mp4", "Pacing", 7],
                                               ["123", "A.mp4", "Sound", 9], ["123", "A.mp4", "Overall", 10]])
        self.page.click('[data-v="finish"]')
        self.page.wait_for_selector("#vTitle")
        self.page.click('[data-v="copy"][data-box="text"]')
        self.page.click('[data-v="posted"]')
        self.page.wait_for_selector('[data-v="posted"].done')
        self.assertEqual((self.asked("copy"), self.asked("posted")), ([["Words"]], [["123", "A.mp4", True]]))

    def test_not_finished_before_every_row_has_a_score(self):
        self.page.keyboard.press("8")
        self.page.wait_for_timeout(100)
        self.page.click('[data-v="finish"]', force=True)  # it is marked as not ready, and a press can still land on it
        self.page.wait_for_timeout(100)
        self.assertEqual(self.asked("finish"), [])

    def test_moments_ticked_and_unticked_make_the_next_version(self):
        self.assertTrue(self.page.locator('[data-v="remake"]').is_disabled())
        self.page.click("#vMoments summary")
        self.page.check('[data-start="900"]')
        self.page.uncheck('[data-start="500"]')
        self.assertTrue(self.page.locator('[data-start="900"]').is_visible())  # what was unfolded stays unfolded
        self.page.click('[data-v="remake"]')
        self.page.wait_for_function("asked.some(a => a[0] === 'remake')")
        self.assertEqual(self.asked("remake"), [["123", "A.mp4", [100, 900]]])

    def test_a_note_survives_a_refresh_and_a_save_that_fails(self):
        self.page.evaluate("window.refuse = true")
        self.page.fill('[data-box="note"]', "Too much walking")
        self.page.wait_for_function("asked.some(a => a[0] === 'note')")
        self.page.evaluate("document.activeElement.blur()")
        self.page.evaluate("refresh(true)")
        self.page.wait_for_timeout(200)
        self.assertEqual(self.page.input_value('[data-box="note"]'), "Too much walking")
        self.assertIn("Not saved.", self.page.inner_text("#strip"))

    def test_a_stream_without_a_video_gets_one_with_a_press(self):
        self.page.click('[data-v="make"][data-video="456"]')
        self.page.wait_for_function("asked.some(a => a[0] === 'make')")
        self.assertEqual(self.asked("make"), [["456", "Another"]])

    def another(self):
        """A second video, not scored yet, as the first."""
        self.page.evaluate("answer.items.push({...structuredClone(answer.items[0]), key: '456', name: 'B.mp4'}); refresh(true)")
        self.page.wait_for_selector('#vList [data-key="456"]')

    def test_a_note_never_shows_or_saves_under_another_video(self):
        self.another()
        self.page.fill('[data-box="note"]', "Too much walking")
        self.page.click('#vList [data-key="456"]')
        self.page.wait_for_function("vSel === '456'")
        self.assertEqual(self.page.input_value('[data-box="note"]'), "")
        self.page.type('[data-box="note"]', "Good")
        self.page.wait_for_function("asked.filter(a => a[0] === 'note').length === 2")
        self.assertEqual(self.asked("note"), [["123", "A.mp4", "Too much walking"], ["456", "B.mp4", "Good"]])

    def test_a_note_typed_while_the_next_version_lands_is_saved_for_the_one_it_is_about(self):
        self.page.click('[data-box="note"]')
        self.page.keyboard.type("Too much ")
        self.page.evaluate("Object.assign(answer.items[0], {name: 'A v2.mp4', version: 2, note: ''}); refresh(true)")
        self.page.wait_for_function("V.items[0].version === 2")
        self.page.keyboard.type("walking")
        self.assertEqual(self.page.input_value('[data-box="note"]'), "Too much walking")  # not redrawn under the cursor
        self.page.wait_for_function("asked.some(a => a[0] === 'note' && a[3].endsWith('walking'))")
        self.assertEqual({a[1] for a in self.asked("note")}, {"A.mp4"})
        self.page.evaluate("document.activeElement.blur()")
        self.page.wait_for_function("document.querySelector('[data-box=note]').dataset.name === 'A v2.mp4'")
        self.assertEqual(self.page.input_value('[data-box="note"]'), "")

    def test_words_for_a_video_that_is_gone_are_offered_to_copy(self):
        self.page.evaluate("api().video_note = async () => ({ok: false, gone: true, error: 'gone'})")
        self.page.fill('[data-box="note"]', "Too much")
        self.page.wait_for_selector('[data-strip-act="copyorphans"]')
        self.page.fill('[data-box="note"]', "Too much walking")
        self.page.wait_for_function("orphans.some(o => o.text === 'Too much walking')")
        self.page.click('[data-strip-act="copyorphans"]')
        self.page.wait_for_function("asked.some(a => a[0] === 'copy')")
        self.assertEqual(self.asked("copy"), [["Too much walking"]])

    def test_digits_in_a_note_are_not_scores_and_a_held_key_scores_once(self):
        self.page.click('[data-box="note"]')
        self.page.keyboard.type("Cut 10 seconds at 4")
        self.page.evaluate("document.activeElement.blur()")
        self.assertEqual(self.asked("score"), [])
        self.page.keyboard.down("8")
        self.page.keyboard.down("8")
        self.page.keyboard.down("8")
        self.page.keyboard.up("8")
        self.page.wait_for_timeout(100)
        self.assertEqual(self.asked("score"), [["123", "A.mp4", "Moments", 8]])

    def test_an_answer_from_before_a_score_does_not_take_it_back(self):
        self.page.evaluate("""() => { const stale = structuredClone(answer), real = api().videos; let first = true;
          api().videos = async () => { if (!first) return real(); first = false; await new Promise(done => { window.letGo = done; }); return stale; };
          window.slow = renderVideos(); }""")
        self.page.keyboard.press("8")
        self.page.wait_for_function("asked.some(a => a[0] === 'score')")
        self.page.evaluate("async () => { letGo(); await slow; }")
        self.assertEqual(self.page.evaluate("V.items[0].scores.Moments"), 8)

    def test_a_refused_make_can_be_pressed_again(self):
        self.page.evaluate("api().make_video = async () => ({ok: false, error: 'Not now.'})")
        self.page.click('[data-v="make"][data-video="456"]')
        self.page.wait_for_function("document.getElementById('strip').innerText.includes('Not now.')")
        self.assertFalse(self.page.locator('[data-v="make"][data-video="456"]').is_disabled())

    def test_a_new_version_is_scored_from_its_first_row(self):
        for key in "8790":
            self.page.keyboard.press(key)
            self.page.wait_for_timeout(60)
        self.page.evaluate("Object.assign(answer.items[0], {name: 'A v2.mp4', version: 2, scores: {}}); refresh(true)")
        self.page.wait_for_function("V.items[0].version === 2")
        self.page.keyboard.press("6")
        self.page.wait_for_timeout(100)
        self.assertEqual(self.asked("score")[-1], ["123", "A v2.mp4", "Moments", 6])

    def test_words_from_twitch_are_shown_as_words(self):
        self.assertEqual(self.page.inner_text("#vHead h2"), "A <b>stream</b>")

    def test_leaving_the_tab_brings_the_shorts_back_and_nothing_scrolls_sideways(self):
        for width in (1380, 1100, 900):
            self.page.set_viewport_size({"width": width, "height": 640})
            self.assertEqual(self.page.evaluate("""() => [...document.querySelectorAll("#vids, #vMain, .vside, .tabs")]
              .filter(e => e.scrollWidth > e.clientWidth + 1).map(e => e.id || e.className)"""), [], width)
        self.page.click('.tab[data-tab="todo"]')
        self.assertFalse(self.page.locator("#vids").is_visible())
        self.assertTrue(self.page.locator("#blank").is_visible())


class WhatAShortTookFromItsStream(unittest.TestCase):
    def test_a_stream_that_is_gone_is_not_called_quiet(self):
        pw = sync_playwright().start()
        self.addCleanup(pw.stop)
        browser = pw.chromium.launch(channel="msedge" if sys.platform == "win32" else None)
        self.addCleanup(browser.close)
        page = browser.new_page()
        page.goto((Path(__file__).resolve().parents[1] / "clips/ui/index.html").as_uri())
        line = "this short keeps 68.000-98.000 s (0.0 s from before the clip, 0.0 s from after it)"
        said = lambda text: page.evaluate("text => footageNote({footage: text})", text)  # noqa: E731
        self.assertIn("Twitch no longer has the stream", said(line + ". This copy: the broadcast is gone from Twitch or muted now"))
        self.assertIn("Nothing in the stream around the clip", said(line))
        self.assertIn("9 s from before the clip", said(line.replace("(0.0", "(9.0")))


if __name__ == "__main__":
    unittest.main()
