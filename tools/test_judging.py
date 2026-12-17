"""Exercise the real Clips panel with two simulated playback clocks and an in-memory save."""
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


if __name__ == "__main__":
    unittest.main()
