// Screenshots and measurements of the Clips window, run through tools/council/bridge.py on synthetic
// shorts (tools/council/fixtures.py). Not part of a release (tools/).
//
//   NODE_PATH=<playwright node_modules> node tools/council/capture.js <out dir> [base url]
//
// Window sizes are the window's inside (what the page gets), from the outside sizes Windows 11 uses:
// a 900x600 window has about 884x561 inside (borders and the title bar), 1380x900 about 1364x861;
// maximized on 1920x1080 with the taskbar, 1920x1001; 2560x1440 at 150% is 1707x960 in page pixels,
// maximized 1707x898, drawn at 1.5 device pixels each.
"use strict";
const fs = require("fs");
const path = require("path");
const { chromium } = require("playwright");

const OUT = path.resolve(process.argv[2] || "evidence");
const BASE = process.argv[3] || "http://127.0.0.1:8765/";
const SIZES = {
  min: { width: 884, height: 561, scale: 1, says: "900x600 window (smallest allowed)" },
  default: { width: 1364, height: 861, scale: 1, says: "1380x900 window (the default)" },
  fhd: { width: 1920, height: 1001, scale: 1, says: "1920x1080 screen, maximized" },
  qhd150: { width: 1707, height: 898, scale: 1.5, says: "2560x1440 screen at 150% scaling, maximized" },
};
fs.mkdirSync(OUT, { recursive: true });
const results = [];

const ctl = (page, name, body) => page.evaluate(([n, b]) => fetch("/ctl/" + n, { method: "POST", body: JSON.stringify(b || {}) }).then(r => r.json()), [name, body]);
// Wait for the players to have a picture, so a still never catches the loading circle.
const settle = async page => {
  await page.waitForTimeout(350);
  await page.waitForFunction(() => [...document.querySelectorAll("video")].every(v => !v.currentSrc || v.readyState >= 2), null, { timeout: 8000 }).catch(() => {});
  await page.waitForTimeout(300);
};

async function open(browser, size) {
  const s = SIZES[size];
  const context = await browser.newContext({ viewport: { width: s.width, height: s.height }, deviceScaleFactor: s.scale, colorScheme: "dark" });
  const page = await context.newPage();
  page.on("pageerror", e => console.error("page error:", e.message));
  await page.request.post(BASE + "ctl/reset", { data: "{}", timeout: 180000 });
  await page.goto(BASE);
  await page.waitForSelector(".item");
  await page.evaluate(() => document.fonts.ready);
  await settle(page);
  return { context, page };
}

async function pick(page, key) {
  await page.click(`.item[data-key="${key}"]`);
  await page.mouse.move(2, page.viewportSize().height - 2);  // off the list, so no hover outline is left behind
  await settle(page);
}
async function tab(page, name) {
  await page.click(`.tab[data-tab="${name}"]`);
  await settle(page);
}

// What the anchors ask about, measured in the page.
async function measure(page) {
  return page.evaluate(() => {
    const vw = innerWidth, vh = innerHeight, de = document.documentElement;
    const r = el => el && el.getBoundingClientRect();
    const folded = el => { const d = el.closest("details:not([open])"); return !!d && !el.closest("summary"); };
    const shown = el => { if (!el || folded(el)) return false; const b = r(el), cs = getComputedStyle(el); return b.width > 0 && b.height > 0 && cs.visibility !== "hidden" && cs.display !== "none"; };
    const inView = (el, box) => { const b = r(el); const c = box ? r(box) : { top: 0, left: 0, bottom: vh, right: vw }; return b.top >= c.top - 0.5 && b.bottom <= Math.min(c.bottom, vh) + 0.5 && b.left >= c.left - 0.5 && b.right <= Math.min(c.right, vw) + 0.5; };
    const panel = document.getElementById("panel");
    const out = { window: `${vw}x${vh}`, page: { scrollWidth: de.scrollWidth, clientWidth: de.clientWidth, scrollHeight: de.scrollHeight, clientHeight: de.clientHeight, horizontalOverflow: de.scrollWidth > de.clientWidth || document.body.scrollWidth > document.body.clientWidth } };
    if (shown(panel)) {
      out.panel = { scrollHeight: panel.scrollHeight, clientHeight: panel.clientHeight, scrolls: panel.scrollHeight > panel.clientHeight + 1, horizontal: panel.scrollWidth > panel.clientWidth + 1 };
      const rows = [...panel.querySelectorAll(".score")];
      out.rows = { count: rows.length, allVisible: rows.length > 0 && rows.every(x => inView(x, panel)) };
      const note = panel.querySelector("textarea.note"), send = panel.querySelector('[data-act="changes"], [data-act="finish"], [data-pick]');
      out.note = note ? { visible: inView(note, panel) } : null;
      out.mainButton = send ? { text: send.textContent.trim(), visible: inView(send, panel) } : null;
    }
    const players = [...document.querySelectorAll(".player")].filter(shown);
    out.players = players.map(p => {
      const v = p.querySelector("video"), b = r(p);
      // object-fit: contain inside the player box: the frame shown is the 9:16 part.
      const fw = Math.min(b.width, b.height * 9 / 16), fh = fw * 16 / 9;
      return { id: p.id, box: `${Math.round(b.width)}x${Math.round(b.height)}`, frame: `${Math.round(fw)}x${Math.round(fh)}`, frameShareOfWindowHeight: +(fh / vh).toFixed(2), wholeFrameInView: inView(p), videoReady: v.readyState };
    });
    // Targets under 32 px tall that can be clicked.
    const clickable = [...document.querySelectorAll("button, input, select, textarea, summary, .item")].filter(shown).filter(el => !el.closest("[hidden]"));
    out.smallTargets = clickable.filter(el => r(el).height < 31.5).map(el => ({ what: (el.getAttribute("aria-label") || el.textContent || el.placeholder || el.tagName).trim().replace(/\s+/g, " ").slice(0, 40), h: +r(el).height.toFixed(1), w: +r(el).width.toFixed(1) }));
    out.smallestTarget = clickable.length ? Math.min(...clickable.map(el => +r(el).height.toFixed(1))) : null;
    // Header rows: how many lines its parts sit on, and whether any overlap.
    const parts = [...document.querySelectorAll("header > h1, header .make > *, header > .watch, header > #activityBtn")].filter(shown).map(r).sort((a, b) => a.top - b.top);
    const lines = [];
    for (const b of parts) { const last = lines[lines.length - 1]; if (last && b.top < last.bottom - 2) last.bottom = Math.max(last.bottom, b.bottom); else lines.push({ top: b.top, bottom: b.bottom }); }
    let overlap = false;
    const flat = [...document.querySelectorAll("header .make > *, header > .watch, header > #activityBtn, header > h1")].filter(shown);
    for (let i = 0; i < flat.length; i++) for (let j = i + 1; j < flat.length; j++) {
      const a = r(flat[i]), b = r(flat[j]);
      if (a.left < b.right - 1 && b.left < a.right - 1 && a.top < b.bottom - 1 && b.top < a.bottom - 1) overlap = true;
    }
    out.header = { height: Math.round(r(document.querySelector("header")).height), rows: lines.length, overlap };
    // Text cut off: a box whose words don't fit (line clamps, one-line boxes).
    out.clippedText = [...document.querySelectorAll("body *")].filter(shown).filter(el => {
      const cs = getComputedStyle(el);
      if (!el.childNodes.length || ![...el.childNodes].some(n => n.nodeType === 3 && n.textContent.trim())) return false;
      return (cs.overflow.includes("hidden") || cs.webkitLineClamp !== "none" || cs.textOverflow === "ellipsis") && (el.scrollWidth > el.clientWidth + 1 || el.scrollHeight > el.clientHeight + 1);
    }).map(el => el.textContent.trim().replace(/\s+/g, " ").slice(0, 60));
    // Also: a piece of text running past the box that clips it (a chip past its list card, say).
    for (const el of [...document.querySelectorAll(".chip, .item .t, .item .m, .job b, .job span, .btn")].filter(shown)) {
      let box = el.parentElement;
      while (box && box !== document.body && getComputedStyle(box).overflow === "visible" && !box.classList.contains("item")) box = box.parentElement;
      if (!box || box === document.body) continue;
      const a = r(el), b = r(box);
      if (a.right > b.right + 1 || a.left < b.left - 1) out.clippedText.push("past its box: " + el.textContent.trim().replace(/\s+/g, " ").slice(0, 50));
    }
    // Contrast of every piece of text on screen against what is behind it.
    const parse = c => { const m = c.match(/rgba?\(([^)]+)\)/); if (!m) return null; const p = m[1].split(/[ ,/]+/).filter(Boolean).map(Number); return { r: p[0], g: p[1], b: p[2], a: p.length > 3 ? p[3] : 1 }; };
    const lum = c => { const f = v => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); }; return 0.2126 * f(c.r) + 0.7152 * f(c.g) + 0.0722 * f(c.b); };
    const mix = (top, under) => ({ r: top.r * top.a + under.r * (1 - top.a), g: top.g * top.a + under.g * (1 - top.a), b: top.b * top.a + under.b * (1 - top.a), a: 1 });
    const behind = el => {
      const layers = [];
      for (let e = el; e; e = e.parentElement) { const c = parse(getComputedStyle(e).backgroundColor); if (c && c.a > 0) { layers.push(c); if (c.a >= 1) break; } }
      let base = { r: 17, g: 18, b: 20, a: 1 };
      for (let i = layers.length - 1; i >= 0; i--) base = mix(layers[i], base);
      return base;
    };
    const texts = [];
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    for (let n = walker.nextNode(); n; n = walker.nextNode()) {
      const el = n.parentElement; if (!n.textContent.trim() || !shown(el) || el.closest("[hidden]") || el.closest("video")) continue;
      const b = r(el); if (b.bottom < 0 || b.top > vh || b.right < 0 || b.left > vw) continue;
      const cs = getComputedStyle(el); const fg0 = parse(cs.color); if (!fg0) continue;
      const bg = behind(el); const fg = fg0.a < 1 ? mix(fg0, bg) : fg0;
      const L1 = lum(fg), L2 = lum(bg); const ratio = (Math.max(L1, L2) + 0.05) / (Math.min(L1, L2) + 0.05);
      const size = parseFloat(cs.fontSize), weight = +cs.fontWeight || 400;
      const large = size >= 24 || (size >= 18.66 && weight >= 700);
      texts.push({ text: n.textContent.trim().slice(0, 40), ratio: +ratio.toFixed(2), size, large, disabled: !!el.closest(":disabled,[aria-disabled=true]") });
    }
    const body = texts.filter(t => !t.large), big = texts.filter(t => t.large);
    out.contrast = { lowestBody: body.length ? Math.min(...body.map(t => t.ratio)) : null, lowestLarge: big.length ? Math.min(...big.map(t => t.ratio)) : null,
      under45: [...new Map(body.filter(t => t.ratio < 4.5).map(t => [t.text, t])).values()].slice(0, 20),
      largeUnder3: big.filter(t => t.ratio < 3).slice(0, 10) };
    out.text = { smallestFontPx: texts.length ? Math.min(...texts.map(t => t.size)) : null };
    return out;
  });
}

async function shot(page, size, name, says) {
  const file = `${name}--${size}.png`;
  await page.screenshot({ path: path.join(OUT, file) });
  const m = await measure(page);
  results.push({ name, size, window: SIZES[size].says, says, file, ...m });
  console.log(file);
}

async function sizesPass(browser, size) {
  const { context, page } = await open(browser, size);
  await shot(page, size, "01-to-judge-fresh", "To judge, a fresh short (first in the list), nothing scored");
  await pick(page, "CeilingShot-b2");
  await shot(page, size, "02-half-scored-with-note", "Half scored (3 of 6) with a note");
  await pick(page, "Barrels-c3");
  await shot(page, size, "03-undo-minute", "Sent for changes a moment ago: the Undo minute");
  await pick(page, "Parachute-i9");
  await shot(page, size, "04-ab-pair", "A and B side by side: A fully scored, B 2 of 6");
  await page.keyboard.press("b"); await settle(page);
  await shot(page, size, "05-ab-pair-B-marked", "Same pair after pressing B: the rows now score B");
  await tab(page, "judged");
  await shot(page, size, "06-judged-post", "Judged: the best Finished Overall first, ready to post");
  await pick(page, "Backflip-l12");
  await shot(page, size, "07-judged-posted-one", "Judged: posted on YouTube only");
  // Activity with a long video sent, one not sent, and a make in progress and one failed.
  await ctl(page, "job", { label: "Short: HE DIDN'T SEE THE TRAIN", state: "running", line: "Writing captions", step: 2, seconds: 47, key: "x" });
  await ctl(page, "job", { label: "Short: COP CHASE 2", state: "failed", line: "It didn't work: couldn't reach the internet. Try again in a moment.", again: true });
  await tab(page, "todo");
  await page.waitForTimeout(2300);
  await page.click("#activityBtn"); await settle(page);
  await shot(page, size, "08-activity-and-jobs", "Activity open; a short being made and a failed one in the list column");
  await page.keyboard.press("Escape");
  await ctl(page, "clear_jobs");
  await context.close();
}

async function defaultOnly(browser, size) {
  const { context, page } = await open(browser, size);
  for (const [key, name, says] of [
    ["BoxFight-d4", "10-reedit-working", "Re-edit: T3 is making A and B now"],
    ["CopChase-e5", "11-reedit-stuck", "Re-edit: with T3 over three hours"],
    ["Creeper-f6", "12-reedit-failed", "Re-edit failed"],
    ["Sniped-g7", "13-reedit-not-sent", "Re-edit not sent: T3 link missing"],
    ["Ace-h8", "14-reedit-skipped", "Re-edit skipped (you were live), no new versions"],
    ["Gap-j10", "15-picked-version-talk-open", "A picked version 2, with a 'Work on it in T3' thread open"],
    ["ThirdParty-w1", "26-reedit-waiting-for-t3", "Re-edit: with T3, waiting its turn"],
    ["OneTap-w2", "27-reedit-going-to-t3", "Re-edit: its Undo minute just ended, going to T3"],
    ["Pinch-w3", "28-reedit-no-new-versions", "Re-edit: T3 finished with no new versions"],
  ]) { await pick(page, key); await shot(page, size, name, says); }
  // The making-a-short panel, with the cursor in the link box.
  await page.click("#mkLink"); await settle(page);
  await shot(page, size, "29-make-hint", "The cursor in the clip link box: what making a short does");
  await page.keyboard.press("Escape");
  // Typing a note: the box grows over the row under it.
  await pick(page, "CeilingShot-b2");
  await page.keyboard.press("n"); await page.keyboard.type(" and keep the reaction at the end, it's the best part");
  await settle(page);
  await shot(page, size, "31-typing-a-note", "N pressed on a half-scored short, typing a two-line note");
  await page.keyboard.press("Escape"); await settle(page);
  // A note that doesn't save, then saves.
  await ctl(page, "fail", { method: "note", on: true });
  await pick(page, "FreshTrainClip-a1");
  await page.keyboard.press("n"); await page.keyboard.type("start on the train"); await page.waitForTimeout(1200);
  await shot(page, size, "39-note-not-saved", "A note typed while saving fails: the message, Retry save, and the words still in the box");
  await ctl(page, "fail", { method: "note", on: false });
  await page.click('[data-strip-act="retrysave"]'); await page.waitForTimeout(800);
  await page.keyboard.press("Escape"); await settle(page);
  await shot(page, size, "40-note-saved-on-retry", "Retry save pressed once saving works again: the message is gone, the note kept");
  // A/B: B scored to the end, then Enter once.
  await pick(page, "Parachute-i9");
  await page.keyboard.press("b"); await settle(page);
  for (const k of ["7", "7", "6", "7"]) await page.keyboard.press(k);
  await settle(page);
  await shot(page, size, "32-ab-both-scored", "A/B with both versions fully scored, B on screen");
  await page.keyboard.press("Enter"); await settle(page);
  await shot(page, size, "33-ab-enter-once", "Same, after pressing Enter once");
  await page.keyboard.press("Escape");
  // Judged: Change scores open.
  await tab(page, "judged");
  await page.click('[data-act="openScores"]'); await settle(page);
  await shot(page, size, "34-change-finished-scores", "Judged: Change scores opened on a finished short");
  await page.click('[data-act="closeScores"]'); await settle(page);
  // Its video gone from the folder, then Show file.
  await ctl(page, "remove", { name: "TOP 1 WITH A PISTOL.mp4" });
  await page.click('.post [data-act="reveal"]'); await page.waitForTimeout(400);
  await shot(page, size, "36-file-gone", "Show file pressed after the short's video was taken out of the folder");
  await page.click('[data-clear="1"]').catch(() => {});
  await tab(page, "todo");
  // T3 finishes A and B for a short being re-edited.
  await ctl(page, "pairback", { key: "BoxFight-d4", name: "Fortnite 2026-11-29 BoxFight.mp4" });
  await page.waitForTimeout(2600);
  await shot(page, size, "37-a-and-b-back", "A and B arrive for a short that was being re-edited");
  // Finished: the six fresh scores, half given by keys.
  await page.click('[data-act="finishing"]'); await settle(page);
  for (const k of ["9", "8", "8"]) await page.keyboard.press(k);
  await settle(page);
  await shot(page, size, "16-finished-scoring", "Finished…: the finished short's own six scores, 3 given by keys");
  await page.click('[data-act="cancelFinish"]'); await settle(page);
  // Copy confirmation in Judged.
  await tab(page, "judged");
  await page.click('[data-act="copyTitle"]'); await page.waitForTimeout(250);
  await shot(page, size, "17-copied-title", "Judged: right after pressing Copy title");
  await pick(page, "Demo-m13");  // nothing posted yet
  await page.click('[data-act="copyCaption"]'); await page.waitForTimeout(1900);
  await shot(page, size, "38-after-copy-caption", "Judged: Copy caption pressed; a moment later the red has moved to Copy title");
  await tab(page, "posted");
  await shot(page, size, "18-posted", "Posted: ticked on both");
  await tab(page, "todo");
  await page.click(".listfoot summary"); await settle(page);
  await shot(page, size, "19-set-aside-open", "The set-aside list opened at the bottom of the list column");
  // Watcher on, and live.
  await ctl(page, "watcher", { on: true, next: "2:45:00 AM" });
  await ctl(page, "log", { line: "live on Twitch" });
  await page.waitForTimeout(2300);
  await shot(page, size, "20-watcher-on-live", "Watcher on, while live (log says live)");
  await ctl(page, "watcher", { on: false });
  // The drop veil.
  await page.evaluate(() => { const dt = new DataTransfer(); dt.items.add(new File(["x"], "clip.mp4", { type: "video/mp4" })); document.dispatchEvent(new DragEvent("dragenter", { dataTransfer: dt, bubbles: true })); });
  await settle(page);
  await shot(page, size, "21-drop-veil", "A video dragged over the window");
  await page.evaluate(() => document.dispatchEvent(new DragEvent("drop", { bubbles: true, dataTransfer: new DataTransfer() })));
  // Remake it?
  await page.fill("#mkLink", "https://clips.twitch.tv/FreshTrainClip-a1");
  await page.click("#mkGo"); await settle(page);
  await shot(page, size, "22-remake-ask", "A clip link that already has a short: the 'remake it?' ask");
  await page.click('[data-confirm="no"]'); await settle(page);
  // A link that isn't a clip.
  await page.fill("#mkLink", "https://twitch.tv/inviserlive");
  await page.click("#mkGo"); await settle(page);
  await shot(page, size, "23-not-a-clip-link", "A channel link in the clip box");
  await page.fill("#mkLink", ""); await settle(page);
  // Making a short: progress.
  await page.fill("#mkLink", "https://clips.twitch.tv/BrandNewClip-z99");
  await page.fill("#mkTitle", "NEW ONE");
  await page.click("#mkGo");
  await page.waitForTimeout(12500);
  await shot(page, size, "24-making-progress", "Make short pressed: progress about 12 s in");
  await ctl(page, "clear_jobs");
  // Work on it in T3, in a trial run (T3 is off): what an error looks like in the judge box.
  await pick(page, "FreshTrainClip-a1");
  await page.click('[data-act="talk"]'); await settle(page);
  await shot(page, size, "25-talk-error", "Work on it in T3 pressed in a trial run: T3 is off, so it isn't sent");
  // Add file… with a short video and a long one.
  await ctl(page, "choose", { paths: [] });
  await context.close();
}

// One short judged end to end with keys: how many presses, and how many Tabs to reach the note.
async function judgingRound(browser, size) {
  const { context, page } = await open(browser, size);
  await pick(page, "FreshTrainClip-a1");
  const log = ["click the short in the list (1 click)"];
  for (const k of ["7", "5", "8", "7", "6", "7"]) await page.keyboard.press(k);
  log.push("6 number keys: rows fill top to bottom");
  // Reaching the note without the mouse: the N key, as the window says.
  await page.keyboard.press("n");
  const inNote = await page.evaluate(() => document.activeElement && document.activeElement.matches("textarea.note"));
  const tabs = 1;
  log.push(inNote ? "N puts the cursor in the note (1 key)" : "N did NOT reach the note");
  await page.keyboard.type("start on the train");
  log.push("type the note");
  await shot(page, size, "35-ready-to-send-in-note", "All six scored, a note typed, the cursor still in the note");
  await page.keyboard.press("Control+Enter"); await settle(page);
  const after = await page.evaluate(() => ({ sel: document.querySelector('.item[aria-current="true"]')?.dataset.key, toast: [...document.querySelectorAll(".toast")].map(t => t.textContent.trim()) }));
  log.push(`Ctrl+Enter sends; then on screen: ${after.sel} (${after.toast.join(" | ")})`);
  await shot(page, size, "30-after-send", "Right after sending a short for changes with Ctrl+Enter");
  const keys = 6 + tabs + 1;  // six scores, N, Ctrl+Enter
  results.push({ name: "judging-round", size, window: SIZES[size].says, keystrokes: keys, clicks: 1, steps: log, after });
  await context.close();
}

(async () => {
  const browser = await chromium.launch();
  for (const size of Object.keys(SIZES)) await sizesPass(browser, size);
  await defaultOnly(browser, "default");
  await defaultOnly(browser, "min");
  await judgingRound(browser, "default");
  await browser.close();
  fs.writeFileSync(path.join(OUT, "measurements.json"), JSON.stringify(results, null, 1));
})().catch(e => { console.error(e); process.exit(1); });
