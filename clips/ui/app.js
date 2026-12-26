"use strict";
// The window of the Clips app. One short is on screen at a time: its video, and everything that can be
// done with it (score, post, fix) beside it. The queue on the left picks which one.

let S = null;              // last state from Python
let tab = "todo";          // todo | judged | posted
let sel = null;            // key of the short on screen
let pinned = null;         // a short that just left this tab by a tick of "posted": stays until another is picked
let cur = 0;               // which score row the number keys fill
let order = "best";        // Judged and Posted: best | new
let filter = "all";        // Judged: all | none | youtube | tiktok  (which posting is still missing)
let ask = null;            // a clip link waiting for "remake it?"
let scoresOpen = null;     // key of a sent short whose score rows are opened up
let knownKeys = null;      // to say when a new short arrives
let panelError = null;     // {key, box, text}: shown inside the box it belongs to
let sure = null;           // key of a short whose "Remove title" was pressed once
let shownAsk = "";         // the file question whose short has been brought up
let fixOpen = null;        // key of a judged short whose "Fix it" is unfolded
let finishing = null;      // key of a short whose Finished scores are being given
let side = "A";            // which of an A/B pair the score rows, the note and the number keys change
let armed = null;          // {key, label, until}: Enter pressed once to keep this version; a second Enter keeps it
let whyDraft = {key: null, text: ""};  // the "Why?" of an A/B pick, kept while he switches between A and B
let errorAct = null;       // a button to go with the message under the header
let pairKeys = null;       // shorts that had A and B last time, to say when a new pair is back
// The newest text of each note, caption and title box until it is saved: slot -> {key, field, which, text, call, what, failed}.
// A newer save of the same box decides; Retry always saves the newest text; it stays in the box across redraws.
const drafts = new Map();
// Shorts he has had on screen, so "New" means not looked at yet.
let viewed = new Set();
try { viewed = new Set(JSON.parse(localStorage.getItem("viewed") || "[]")); } catch (e) { /* nothing kept */ }
function look(key) {
  if (!key || viewed.has(key)) return;
  viewed.add(key);
  try { localStorage.setItem("viewed", JSON.stringify([...viewed].slice(-500))); } catch (e) { /* fine without */ }
}
let shownSig = "", shownSrc = "", shownSrcB = "", listSig = "";
let errorText = "";
let writes = 0, writing = 0, queue = Promise.resolve();  // saves go one at a time, in order
const doneSeen = new Map(); // job id -> when it was first seen finished
const pending = new Map();  // field -> {timer, run} for things saved a moment after typing
const timers = {};

const $ = id => document.getElementById(id);
const api = () => window.pywebview.api;
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const PLATFORMS = [["youtube", "YouTube"], ["tiktok", "TikTok"]];
const shownAs = c => c === "Title" ? "Big text" : c;  // the score is kept as "Title"

// A short counts as judged only once Send is pressed; scoring alone never moves it.
const where = it => !it.sent ? "todo" : PLATFORMS.every(([p]) => it.posted[p]) ? "posted" : "judged";
// What the score rows, the note and the number keys change right now: one of an A/B pair, the
// Finished scores, or the short's own judging. Nothing while it is away being re-edited.
function target(it) {
  if (!it) return null;
  if (it.pair) {
    const p = it.pair.find(x => x.label === side) || it.pair[0];
    return {which: p.label, name: p.name, scores: p.scores, obj: p};
  }
  if (finishing === it.key || (it.sent && scoresOpen === it.key)) return {which: "final", name: it.name, scores: it.finalScores, obj: null};
  if (it.sent || it.changes) return null;
  return {which: "", name: it.name, scores: it.scores, obj: it};
}
const scoresOf = it => (target(it) || {scores: it.scores}).scores;
const scored = it => S.categories.filter(c => scoresOf(it)[c]).length;
const allScored = it => scored(it) === S.categories.length;
const full = sc => S.categories.every(c => sc[c]);
const rowsOpen = it => !!target(it);  // number keys only ever change rows he can see
const selected = () => S && S.items.find(i => i.key === sel);
const said = it => { const s = (it.info || {}).said || ""; return s.startsWith("(no speech") ? "" : s.replace(/ -(?=\w)/g, "-").replace(/\s+\S*\s*-+$/, "").trim(); };
const trimmed = it => { const t = (it.info || {}).trimmed || ""; return t && !t.startsWith("nothing") && !t.startsWith("off") ? t.split(" (")[0] : ""; };
const job = key => S.jobs.find(j => j.state === "running" && j.key === key);
const comparing = j => !!j.compare;  // a comparison works beside the short and never changes it
const reediting = it => it.reedit && ["waiting", "sent", "working"].includes(it.reedit.status);
const styleOf = p => (p.info || {}).style || "";
const day = iso => { if (!iso) return ""; const d = new Date(iso.length === 10 ? iso + "T12:00" : iso); return isNaN(d) ? iso : d.toLocaleDateString("en-US", {month: "short", day: "numeric"}); };
const secs = n => n ? `${Math.floor(n / 60)}:${String(Math.round(n % 60)).padStart(2, "0")}` : "";
// Shortened at a whole word.
const words = (s, n) => s.length <= n ? s : s.slice(0, n + 1).replace(/\s+\S*$/, "").replace(/[\s,.;:–-]+$/, "");
const cut = (s, n) => s.length <= n ? s : words(s, n) + "…";
const clock = iso => { const d = new Date(iso || ""); return isNaN(d) ? "" : `${d.getHours() % 12 || 12}:${String(d.getMinutes()).padStart(2, "0")} ${d.getHours() < 12 ? "AM" : "PM"}`; };
const age = iso => { const m = Math.max(0, Math.round((Date.now() - new Date(iso)) / 60000)); return isNaN(m) ? "" : m < 60 ? `${m} min` : m < 1440 ? `${Math.round(m / 60)} h` : `${Math.round(m / 1440)} d`; };
// "40 min ago", "3 h ago", "Nov 28"
const ago = iso => {
  const d = new Date(iso || ""); if (isNaN(d)) return "";
  const m = Math.max(0, Math.round((Date.now() - d) / 60000));
  return m < 1 ? "just now" : m < 60 ? `${m} min ago` : m < 24 * 60 ? `${Math.round(m / 60)} h ago` : day(iso);
};
const left = iso => Math.max(0, Math.ceil((new Date(iso) - Date.now()) / 1000));  // seconds until then
const mmss = n => `${Math.floor(n / 60)}:${String(n % 60).padStart(2, "0")}`;
const due = r => r && r.status === "waiting" && left(r.due) > 0;  // still in its Undo minute
// What a T3 "not sent" means, in one sentence with what to press.
const notSentWords = st => ({
  "not sent: trial run": "This is a trial run: nothing goes to T3.",
  "not sent: T3 link missing": "The link to T3 is missing on this PC. Ask an agent in T3 to put it back, then press Send again.",
  "not sent: you were live": "Not sent: you were live. Press Send again when you're off stream.",
  "not sent: you went live": "Not sent: you went live. Press Send again when you're off stream.",
  "not sent: couldn't tell whether you were live": "Not sent: T3 couldn't tell whether you were live. Press Send again when you're off stream.",
}[st] || "Couldn't reach T3. Press Send again in a moment.");
// A re-edit in one or two words for the list, and whether it went wrong (orange).
function reeditChip(it) {
  const r = it.reedit, st = r ? r.status : "";
  if (st === "waiting" && due(r)) return {text: `Undo · <span data-due="${esc(r.due)}">${mmss(left(r.due))}</span>`, warn: false};
  const ago = r ? ` · ${age(r.sent_at || r.added)}` : "";
  // The long words, and short ones for a narrow list.
  const say = (long, short) => `<span class="long">${long}</span><span class="short">${short}</span>${ago}`;
  if (st === "waiting") return {text: say("Going to T3", "To T3"), warn: false};
  if (r && r.stuck) return {text: say("No answer from T3", "No answer"), warn: true};
  if (st === "sent") return {text: say("Waiting for T3", "Waiting"), warn: false};
  if (st === "working") return {text: say("T3 making A and B", "T3 working"), warn: false};
  if (st === "failed") return {text: say("Re-edit failed", "Re-edit failed"), warn: true};
  if (st.startsWith("not sent")) return {text: say("Not sent", "Not sent"), warn: true};
  if (st === "skipped") return {text: say("Skipped by T3", "Skipped"), warn: false};  // the box heading says the same; not a fault
  return {text: say("No new versions", "No new ones"), warn: false};
}

function matches(it) {
  if (tab !== "judged" || filter === "all") return true;
  return filter === "none" ? !PLATFORMS.some(([p]) => it.posted[p]) : !it.posted[filter];
}
function list() {
  const items = S.items.filter(i => (where(i) === tab && matches(i)) || i.key === pinned);
  if (tab !== "todo" && order === "best") items.sort((a, b) => (b.finalScores.Overall || b.scores.Overall || 0) - (a.finalScores.Overall || a.scores.Overall || 0));
  return items;
}
const place = it => { const items = list(), i = items.findIndex(x => x.key === it.key); return i < 0 ? "" : `${i + 1} of ${items.length}`; };
const STEP = {todo: "To judge", judged: "Judged", posted: "Posted"};
const roomy = () => innerHeight >= 760;  // tall enough for the extras to stay unfolded
const hasNext = it => { const items = list(); return items.findIndex(x => x.key === it.key) < items.length - 1; };
// What to call a short: its title card, else what is said in it, else the game.
const nameOf = it => {
  const info = it.info || {};
  it = {...it, name: it.name || ""};
  if (info.title) return info.title;
  if (said(it)) return `“${cut(said(it), 60)}”`;
  return `${info.game || it.name.replace(/\.mp4$/, "")}, no talking`;
};
const gameShort = g => !g || g.length <= 14 ? g || "" : g.split(/\s+/).map(w => /^[IVX0-9]+$/.test(w) ? " " + w : w[0]).join("");
// Two shorts with the same name get a number, newest first.
const numbered = it => {
  const twins = S.items.filter(i => nameOf(i) === nameOf(it));
  return twins.length > 1 ? ` (${twins.findIndex(i => i.key === it.key) + 1})` : "";
};
// The title to paste when posting, until he types his own.
// Filled from the big text, else from what is said when it fits whole or has a sentence or comma to
// stop at. Otherwise it stays empty for him to write: never a half thought.
const spokenTitle = it => {
  const all = said(it);
  if (all.length <= 70) return all;
  const fit = words(all, 70), stop = Math.max(fit.lastIndexOf("."), fit.lastIndexOf("!"), fit.lastIndexOf("?"));
  if (stop > 20) return fit.slice(0, stop + 1);
  const comma = fit.lastIndexOf(",");
  return comma > 20 ? fit.slice(0, comma) : "";
};
const postTitle = it => it.postTitle ?? ((it.info || {}).title || spokenTitle(it));

// ---------------------------------------------------------------- messages
function showError(msg, action) {
  if (msg && !action && /isn't in the folder any more/.test(msg)) action = {act: "folder", label: "Open shorts folder"};
  errorText = msg || ""; errorAct = msg ? action || null : null; renderStrip(); mkRed();
}

// Messages stack, newest at the bottom, so a later one never takes an earlier Undo away.
function toast(text, action, run, more, ms) {  // "more" is left out where there is little room
  const t = document.createElement("div");
  t.className = "toast"; t.setAttribute("role", "status");
  t.innerHTML = `<span>${esc(text)}${more ? `<span class="long"> ${esc(more)}</span>` : ""}</span>${action ? `<button class="btn" type="button">${esc(action)}</button>` : ""}`;
  if (action) t.querySelector("button").onclick = () => { t.remove(); run(); };
  t.dataset.undo = action === "Undo" ? "1" : "";
  const box = $("toasts");
  box.prepend(t);
  box.scrollTop = 0;
  [...box.children].filter(x => !x.querySelector("button")).slice(1).forEach(x => x.remove());
  setTimeout(() => t.remove(), ms || (action === "Undo" ? 30000 : action ? 15000 : 3500));
  return t;
}
const short = it => `“${cut(nameOf(it).replace(/^“|”$/g, ""), 26)}”${numbered(it)}`;

async function copy(text, what, act, message, it = selected()) {  // it: the short pressed on
  const r = await api().copy(text);
  if (!r.ok) { showError(r.error); return; }
  if (message) toast(message);  // otherwise the button itself says "Copied ✓"
  const button = act && it && selected() === it ? $("panel").querySelector(`[data-act="${act}"]`) : null;
  if (it && act) { if (!copied.has(it.key)) copied.set(it.key, new Map()); copied.get(it.key).set(act, text); }
  if (button && !button.dataset.was) {
    button.dataset.was = button.innerHTML; button.textContent = "Copied ✓";
    setTimeout(() => {  // then the red moves to the next step (not while he is typing in a box)
      const was = button.dataset.was; delete button.dataset.was;
      const typing = document.activeElement && document.activeElement.matches("input, textarea") && $("panel").contains(document.activeElement);
      const focused = document.activeElement && document.activeElement.dataset && document.activeElement.dataset.act;
      if (typing) button.innerHTML = was;
      else { renderShort(true); if (focused) { const back = $("panel").querySelector(`[data-act="${focused}"]`); if (back) back.focus(); } }
    }, 1500);
  }
}

// ---------------------------------------------------------------- header, strip, jobs, activity
const onServer = () => (S.maker || {}).where === "server";
const watcherSentence = () => {
  const w = S.watcher;
  if (onServer()) return w.on
    ? `Your server makes new shorts. This PC fetches them every ${S.every} minutes (every minute while you're live), and makes them itself if your server is away for 30 minutes.`
    : "Your server makes new shorts, but this PC's watcher is off, so nothing fetches them. Switch it on.";
  return w.on
    ? `Checks Twitch every ${S.every} minutes and makes shorts from new clips. While you're live it checks every minute and works slowly in the background, so your game keeps its speed.` + (w.next && w.next !== "N/A" ? ` Next check ${w.next}.` : "")
    : "Nothing checks Twitch. Switch on to make shorts from new clips by itself.";
};

function renderTop() {
  const w = S.watcher;
  $("sw").setAttribute("aria-checked", w.on ? "true" : "false");
  $("swWhat").textContent = w.on ? "Watcher on" : "Watcher off";
  $("swSub").textContent = !w.on ? "not checking Twitch" : onServer() ? "fetching from your server" : `every ${S.every} min; every minute when live`;
  $("watch").title = watcherSentence();
  const counts = {todo: 0, judged: 0, posted: 0};
  S.items.forEach(i => counts[where(i)]++);
  $("nTodo").textContent = counts.todo; $("nJudged").textContent = counts.judged; $("nPosted").textContent = counts.posted;
  document.querySelectorAll(".tab").forEach(b => b.setAttribute("aria-selected", b.dataset.tab === tab));
  mkRed();
  const stuck = (S.drops || []).filter(d => d.status.startsWith("not sent")).length;
  put("activityCount", stuck ? ` · ${stuck} not sent` : "");
  $("activityBtn").classList.toggle("attention", !!stuck);
  $("styleBtn").classList.toggle("attention", !!(S.style && S.style.problem));
  $("styleBtn").title = S.style && S.style.problem ? S.style.problem : "What every new short starts from: zooms, captions, big text, your name";
  $("activityBtn").title = stuck ? `${stuck} long video${stuck === 1 ? "" : "s"} not sent to T3` : "";
}

// Make short is the red button only while there is a link in the box to make it from.
function mkRed() {
  const on = !!$("mkLink").value.trim() && !ask && !errorText && $("makeForm").contains(document.activeElement);
  $("mkGo").classList.toggle("primary", on);
  document.body.classList.toggle("making", on || !!ask || !!(S && (S.asks || []).length));  // the panel's red button steps back meanwhile
}

function put(id, html) {
  const el = $(id);
  if (el.dataset.html !== html) { el.innerHTML = html; el.dataset.html = html; }
}

// The installed build carries its own notes, so they work offline after an automatic restart.
const highlights = [
  "Talk instead of typing: press Talk (T) beside a note and say what to change. Pick your microphone under the gear, top right.",
  "What's working, beside the three steps, shows whether your shorts are getting better and what you keep asking for.",
  "Try another cut compares a new edit with the original. Keep either one.",
  "In Activity, choose how much editing to do while live. Full quality stays on by default.",
  "On a first cut, pause and choose More → Open from here to start with a three-second teaser.",
  "Try Apex, Mochi or Respawn under Caption font. Press M to leave a timed note."
];
let seenBuild = "";
try { seenBuild = localStorage.getItem("seenBuild") || ""; } catch (e) { /* session only */ }

// Under the header, next to the boxes that caused them: questions and refusals.
function renderStrip() {
  if (!S) return;
  const rows = [];
  if (ask) rows.push(`<div class="note-row ask"><b>Replace it?</b><span>${esc(ask.text)}</span><button class="btn primary" data-confirm="yes">Remake it</button><button class="btn" data-confirm="no">Cancel</button></div>`);
  (S.asks || []).forEach((a, i) => rows.push(`<div class="note-row ask"><b>Replace it?</b><span>${esc(a.text)}</span><button class="btn ${i || ask ? "" : "primary"}" data-ask="${esc(a.id)}" data-yes="1">Remake it</button><button class="btn" data-ask="${esc(a.id)}">Cancel</button></div>`));
  if (orphans.length) rows.push(`<div class="note-row error"><b>From last time</b><span>${orphans.length === 1 ? `A ${orphans[0].what}` : "Some words"} you typed didn't save, and that short has changed since, so ${orphans.length === 1 ? "it wasn't" : "they weren't"} put back.</span><button class="btn" data-strip-act="copyorphans">Copy the words</button><button class="btn quiet" data-strip-act="droporphans">Dismiss</button></div>`);
  const unsaved = [...drafts.values()].filter(d => d.failed);
  if (unsaved.length) rows.push(`<div class="note-row error"><b>Not saved</b><span>The ${[...new Set(unsaved.map(d => d.what))].join(" and ")} didn't save. Your words are still in the box.</span><button class="btn" data-strip-act="retrysave">Retry save</button></div>`);
  const making = S.jobs.some(j => j.state === "running");
  if (S.update) {
    const from = S.installedVersion ? esc(S.installedVersion) + " → " : "";
    rows.push(`<div class="note-row release"><b>Update ready · ${from}${esc(S.update)}</b><span>${making ? "Finish the current short before restarting." : "Restart now or reopen Clips later to install."}</span><button class="btn" data-strip-act="update" ${making ? "disabled" : ""}>Restart now</button></div>`);
  } else if (S.installedVersion && seenBuild !== S.installedVersion) {
    rows.push(`<div class="note-row release"><b>Clips ${esc(S.installedVersion)} installed</b><span>${esc(highlights[0])}</span><button class="btn" data-strip-act="news">What’s new</button><button class="btn quiet" data-strip-act="dismissNews">Dismiss</button></div>`);
  }
  if (errorText) rows.push(`<div class="note-row error"><b>Didn't work</b><span>${esc(errorText)}</span>${errorAct ? `<button class="btn" data-strip-act="${errorAct.act}">${esc(errorAct.label)}</button>` : ""}<button class="btn quiet" data-clear="1">Dismiss</button></div>`);
  put("strip", rows.join(""));
  mkRed();
}

// In the sidebar, so the video never shrinks while something is being made.
function renderJobs() {
  const now = Date.now();
  put("jobs", S.jobs.filter(j => {
    if (j.state !== "done" || j.note) return true;  // running, failed, skipped, or a done one with something to read
    if (!doneSeen.has(j.id)) doneSeen.set(j.id, now);
    return now - doneSeen.get(j.id) < 12000;
  }).reverse().map(j => {
    const word = j.state === "done" ? "✓ " : j.state === "skipped" ? "Skipped: " : "";
    const running = j.state === "running";
    const line = running ? `${j.step ? `Step ${j.step} of 4: ` : ""}${esc(j.line)}`
      : j.state === "failed" ? `<b class="bad">Didn't work:</b> ${esc(j.line.replace(/^It didn't work: /, ""))}` : esc(j.line);
    const bar = running ? `<div class="bar"><i style="width:${Math.max(8, j.step * 25)}%"></i></div>` : "";
    const buttons = running ? "" : `<div class="row">${j.state === "failed" && !j.again && /^Not added/.test(j.line) ? `<button class="btn" data-addfile="1">Add file…</button>` : ""}${j.state === "failed" && j.again ? `<button class="btn" data-retry="${esc(j.id)}">Try again</button>` : ""}<button class="btn quiet" data-dismiss="${esc(j.id)}">Dismiss</button></div>`;
    return `<div class="job ${j.state}"><div class="top"><b>${word}${esc(j.label)}</b>${running ? `<span class="nowrap">${secs(j.seconds) || "0:00"}</span>` : ""}</div><span>${line}</span>${bar}${buttons}</div>`;
  }).join(""));
}

function renderActivity() {
  if ($("activity").hidden) return;
  const st = d => d.status === "sent" ? "waiting for T3" : d.status === "working" ? "T3 is picking moments"
    : d.status === "done" ? `done: ${d.made} short${d.made === 1 ? "" : "s"} made${d.moments > d.made ? `, ${d.moments - d.made} skipped or failed` : ""}`
    : d.status.startsWith("not sent") ? `not sent to T3: ${d.status.includes("missing") ? "the link to T3 is missing on this PC. Ask an agent in T3 to put it back, then press Send again" : "T3 couldn't be reached. Press Send again"}`
    : d.status === "not sending" ? "you chose not to send it" : d.status === "failed" ? "T3 couldn't pick moments from it. Press Send again" : d.status;
  // "Send again" for one that never got through, failed, or has sat for three hours (a long video
  // can keep T3 busy for over an hour). "Don't send" only for one that never got through.
  const again = d => d.status.startsWith("not sent") || d.status === "not sending" || d.status === "failed"
    || (["sent", "working"].includes(d.status) && Date.now() - new Date(d.sent_at || d.added) > 3 * 3600e3);
  const drops = (S.drops || []).map(d => `<div class="drow"><b>${esc(d.name)}</b><span class="${d.status.startsWith("not sent") || d.status === "failed" ? "bad" : ""}">${Math.round(d.seconds / 60)} min · ${esc(st(d))}</span>${
    again(d) ? `<span class="row"><button class="btn" data-resend="${esc(d.id)}">Send again</button>${
      d.status.startsWith("not sent") ? `<button class="btn" data-forget="${esc(d.id)}">Don't send</button>` : ""}</span>` : ""}</div>`).join("");
  put("activity", `
    <div class="row"><button class="btn" data-act="check">Check Twitch now</button><button class="btn" data-act="folder">Open shorts folder</button><span class="grow"></span><button class="btn quiet" data-act="close">Close (Esc)</button></div>
    ${S.installedVersion ? `<section class="news"><h3>What’s new in Clips ${esc(S.installedVersion)}</h3>
      <ul>${highlights.map(line => `<li>${esc(line)}</li>`).join("")}</ul></section>` : ""}
    <p>${esc(watcherSentence())}</p>
    ${onServer() ? `<p class="${S.maker.state === "ok" ? "" : "bad"}">${esc(S.maker.line)}</p>` : ""}
    <div class="row"><button class="btn" data-maker="open">Make new shorts on: ${onServer() ? "my server" : "this PC"}…</button>
    <button class="btn" data-mode="open">Editing while live…</button></div>
    ${drops && (S.drops || []).some(d => again(d)) ? `<h3>Long videos</h3>${drops}` : ""}
    <h3>What happened lately</h3>
    <ul>${S.log.length ? [...S.log].reverse().map(l => `<li>${esc(l)}</li>`).join("") : "<li>Nothing yet.</li>"}</ul>
    ${drops && !(S.drops || []).some(d => again(d)) ? `<h3>Long videos</h3>${drops}` : ""}`);
}

// ---------------------------------------------------------------- the queue
function renderList() {
  const items = list();
  const html = items.map(it => {
    const info = it.info || {};
    const chips = [];
    if (it.fresh && !viewed.has(it.key)) chips.push(`<span class="chip new">New</span>`);
    if (job(it.key)) chips.push(`<span class="chip busy">${comparing(job(it.key)) ? "Comparing…" : "Remaking…"}</span>`);
    if (it.pair) chips.push(`<span class="chip new">A or B?</span>`);
    else if (it.changes) { const c = reeditChip(it); chips.push(`<span class="chip ${c.warn ? "warn" : "busy"}">${c.text}</span>`); }
    if (it.version > 1 && !it.sent) chips.push(`<span class="chip">version ${it.version}</span>`);
    if (it.sent) chips.push(`<span class="chip ov">Overall ${esc((it.finalScores.Overall || it.scores.Overall) ?? "–")}</span>`);
    else if (!it.pair && !it.changes && scored(it)) chips.push(`<span class="chip">${scored(it)} of ${S.categories.length} scored</span>`);
    PLATFORMS.forEach(([p, label]) => { if (it.posted[p]) chips.push(`<span class="chip ok">✓ ${label}</span>`); });
    const meta = [day(info.date) || day(it.made), secs(it.seconds), info.game].filter(Boolean).join(" · ");
    const tight = items.length > 7;
    const label = (tight ? cut(nameOf(it).replace(/^“|”$/g, ""), 30) : nameOf(it));
    return `<li><button class="item" data-key="${esc(it.key)}" aria-current="${it.key === sel}" title="${esc(nameOf(it))}\n${esc(meta)}">
      <span class="thumb" ${it.thumb ? `style="background-image:url('${esc(it.thumb)}')"` : ""}></span>
      <span class="about"><span class="tline"><span class="t ${info.title ? "" : "said"}">${esc(label)}</span>${numbered(it) ? `<span class="no">${numbered(it).trim()}</span>` : ""}</span>
      <span class="under"><span class="m">${it.id ? `<span class="cid">${esc(it.id)}</span> · ` : ""}${esc(day(info.date) || day(it.made))}<span class="len">${secs(it.seconds) ? " · " + secs(it.seconds) : ""}</span><span class="game">${info.game ? " · " + esc(tight ? gameShort(info.game) : info.game) : ""}</span></span>${chips.join("")}</span></span></button></li>`;
  }).join("");
  if (html !== listSig) {
    const scroll = $("list").scrollTop;
    $("list").innerHTML = html; listSig = html;
    $("list").scrollTop = scroll;
  }
  renderListAround(items);
}

const option = (v, label, now) => `<option value="${v}" ${v === now ? "selected" : ""}>${label}</option>`;

function renderListAround(items) {
  let head = "";
  if (tab !== "todo") {
    if (S.stats.count) {
      const worst = S.stats.weakest ? ` · weakest ${shownAs(S.stats.weakest[0])} ${S.stats.weakest[1]}` : "";
      head += `<span title="Averages over the ${S.stats.count} shorts you have sent">Average ${S.stats.overall}${esc(worst)}</span>`;
    }
    head += `<div class="picks"><select id="order" aria-label="Order">${option("best", "Best Overall first", order)}${option("new", "Newest first", order)}</select>${
      tab === "judged" ? `<select id="filter" aria-label="Show">${option("all", "All", filter)}${option("none", "Not posted", filter)}${
        option("youtube", "Not on YouTube", filter)}${option("tiktok", "Not on TikTok", filter)}</select>` : ""}</div>`;
  }
  const styles = Object.entries(S.stats.styles || {}).sort((a, b) => b[1].won - a[1].won);
  if (tab === "todo" && styles.length) head += `<span>Your A/B picks: ${styles.map(([n, t]) => `<span class="nowrap">${esc(n)} ${t.won} of ${t.won + t.lost}</span>`).join(" · ")}</span>`;
  if (!$("listhead").contains(document.activeElement)) put("listhead", head);
  $("list").classList.toggle("compact", items.length > 7);
  const state = `Watcher ${S.watcher.on ? "on" : "off"}.`;
  const mk = S.maker || {};
  let foot = onServer()
    ? `${S.watcher.on ? "" : `<p class="bad">Watcher off: nothing fetches new shorts from your server.</p>`}<p title="${esc(watcherSentence())}" class="${mk.state === "ok" ? "" : "bad"}">${esc(mk.line)}</p>${(mk.warnings || []).slice(0, 1).map(w => `<p class="bad">${esc(w)}</p>`).join("")}`
    : `<p title="${esc(watcherSentence())}">${state} ${esc(S.last)}</p>`;
  foot += `
<div class="links"><button class="linkbtn" data-act="check">Check now</button><button class="linkbtn" data-act="folder">Open folder</button></div>`;
  if (S.aside.length) foot += `<details ${$("listfoot").querySelector("details[open]") ? "open" : ""}><summary>${S.aside.length} set aside: bring back</summary><div class="aside">${S.aside.map(a =>
    `<span class="arow">${a.id ? `<button class="linkbtn cid" data-copyid="${esc(a.id)}" title="Copy this short's ID">${esc(a.id)}</button> · ` : ""}<button class="linkbtn" data-restore="${esc(a.name)}" title="${esc(a.name)}">Bring back ${esc(nameOf(a))}${a.info.date ? ` (${esc(day(a.info.date))})` : ""}</button></span>`).join("")}</div></details>`;
  put("listfoot", foot);
}

// ---------------------------------------------------------------- saving what he types
// One box: its field, the short, A or B, and the version's own file (a newer version is another box).
const slotOf = (field, key, which, name) => [field, key, field === "note" ? which || "" : "", name || ""].join("|");
// Saves the box's newest text; done (true) only once the newest text is the saved one.
async function saveSlot(slot) {
  for (;;) {
    const d = drafts.get(slot);
    if (!d) return true;
    const r = await save(d.call).catch(() => null), ok = !!r && r.ok !== false;
    if (drafts.get(slot) !== d) continue;  // newer text came meanwhile: save that one too
    if (ok) drafts.delete(slot);
    else if (r && r.gone) { drafts.delete(slot); orphans.push({...d, slot, orphan: true}); }  // not the version on screen: offer to copy
    else d.failed = true;
    keepDrafts(); renderStrip();
    return ok;
  }
}
// Text that hasn't saved is kept in this PC's browser storage, so closing Clips doesn't lose it.
const saveCall = d => d.field === "note" ? () => api().note(d.key, d.name, d.text, d.which)
  : d.field === "caption" ? () => api().set_caption(d.key, d.name, d.text) : () => api().set_post_title(d.key, d.name, d.text);
function keepDrafts() {  // every draft not saved yet, from the moment it is typed
  const all = [...drafts.entries()].map(([slot, d]) => [slot, {key: d.key, field: d.field, which: d.which, name: d.name, text: d.text, what: d.what}]);
  try { localStorage.setItem("unsaved", JSON.stringify(all.concat(orphans.map(o => [o.slot, {...o, orphan: true}])))); } catch (e) { /* the box still has them */ }
}
// Words from last time whose short or version has changed since: never saved onto another version; offered to copy.
let orphans = [], restored = false;
let picking = null;        // the short whose A/B pick is on its way: its notes stay read-only, its side stays put
function draftsBack() {  // at start, once the shorts are known: what didn't save goes back in its box and is saved again
  let kept = [];
  try { kept = JSON.parse(localStorage.getItem("unsaved") || "[]"); } catch (e) { kept = []; }
  orphans = [];
  kept.forEach(([slot, d]) => {
    const it = S.items.find(i => i.key === d.key);
    const current = it && (d.field === "note" ? (it.pair ? it.pair.some(p => p.name === d.name && p.label === d.which) : !it.sent && !it.changes && it.name === d.name && !d.which)
      : it.sent && it.name === d.name);
    if (current && !d.orphan) { if (!drafts.has(slot)) drafts.set(slot, {...d, call: saveCall(d), failed: true}); }  // copy-only words stay copy-only
    else orphans.push({...d, slot});
  });
  keepDrafts(); renderStrip();
  return retrySaves();
}
const retrySaves = () => Promise.all([...drafts.entries()].filter(([, d]) => d.failed).map(([slot]) => saveSlot(slot)));

// ---------------------------------------------------------------- doing things
const firstUnscored = it => { if (!it || !S) return 0; const sc = scoresOf(it) || {}; const i = S.categories.findIndex(c => !sc[c]); return i < 0 ? 0 : i; };

function later(field, run) {
  const p = pending.get(field);
  if (p) clearTimeout(p.timer);
  pending.set(field, {run, timer: setTimeout(() => { pending.delete(field); run(); }, 600)});
}
async function flush() {
  const all = [...pending.values()]; pending.clear();
  for (const p of all) { clearTimeout(p.timer); await p.run(); }
}

async function pick(key) {
  if (key === sel) return;
  await flush();
  if (document.activeElement && document.activeElement !== document.body) document.activeElement.blur();
  sel = key; pinned = pinned === key ? pinned : null; scoresOpen = null; panelError = null; sure = null; fixOpen = null; finishing = null; side = "A"; armed = null; whyDraft = {key: null, text: ""};
  look(key);
  cur = firstUnscored(selected());
  render(true);
  const el = $("list").querySelector(`[data-key="${CSS.escape(key)}"]`);
  if (el) el.scrollIntoView({block: "nearest"});
}

function step(by) {
  const items = list(), i = items.findIndex(x => x.key === sel);
  const next = items[i + by];
  if (next) pick(next.key);
}

function markCur() {
  $("panel").querySelectorAll(".score").forEach(r => r.classList.toggle("cur", +r.dataset.row === cur));
}

async function setScore(it, category, value) {
  const t = target(it);
  const row = $("panel").querySelector(`.score[data-row="${S.categories.indexOf(category)}"]`);
  if (!row || !t) return;
  const was = t.scores[category];
  if (value) t.scores[category] = value; else delete t.scores[category];
  row.querySelectorAll("button").forEach(b => {
    const n = +b.dataset.v;
    b.className = n === value ? "sel" : (value && n < value) ? "lit" : "";
    b.setAttribute("aria-pressed", n === value);
  });
  if (value && !(it.sent && t.which === "final")) {  // on to the next empty row
    const next = S.categories.findIndex((c, i) => i > cur && !t.scores[c]);
    cur = next >= 0 ? next : full(t.scores) ? S.categories.indexOf(category) : firstUnscored(it);
  }
  markCur();
  const send = $("panel").querySelector('[data-act="changes"]');
  if (send) { send.setAttribute("aria-disabled", !allScored(it) || !(it.note || "").trim()); send.textContent = sendLabel(it); }
  const done = $("panel").querySelector('[data-act="finish"]');
  if (done) { done.setAttribute("aria-disabled", !full(t.scores)); done.textContent = full(t.scores) ? "Done: ready to post  ⏎" : "Done: ready to post · score all six first"; }
  renderList(); updateNext();
  const r = await save(() => api().score(it.key, t.name, category, value, t.which)).catch(() => null);
  if (!r || r.ok === false) {  // not saved: show what is saved on disk, and say so where he is looking
    if (was) t.scores[category] = was; else delete t.scores[category];
    await refresh(true);
    const now = selected();
    if (now && now.key === it.key) { cur = S.categories.indexOf(category); boxError(now, "judge", `${shownAs(category)} didn't save. ${now.sent ? "Click" : "Press or click"} the number again.`); }
    else showError(`A score on ${short(it)} didn't save. Open it and click the number again.`);
    return;
  }
  if (it.pair) renderShort(true);  // the A and B tabs show how far each is scored
}

function showMissing(scores) {  // shake the rows still empty
  cur = S.categories.findIndex(c => !scores[c]); if (cur < 0) cur = 0; markCur();
  $("panel").querySelectorAll(".score").forEach(r => {
    if (!scores[S.categories[+r.dataset.row]]) { r.classList.add("missing"); setTimeout(() => r.classList.remove("missing"), 1500); }
  });
}

// A note of this short refused while saving because its version changed: what is on screen isn't what
// he judged, so Send and Pick stop and he looks again (the words are offered to copy above).
const refusedSince = (it, n) => orphans.slice(n).some(o => o.key === it.key && o.field === "note");
const changedUnder = it => { boxError(it, "judge", "This short changed while you were typing: your note is offered to copy above. Look at it again first."); refresh(true); };

async function sendChanges(it) {
  if (!allScored(it)) { showMissing(it.scores); return; }
  const before = orphans.length;
  await flush();
  const noteSlot = slotOf("note", it.key, "", it.name);  // the note T3 gets is the one he sees
  if (drafts.has(noteSlot) && !(await saveSlot(noteSlot)) && !refusedSince(it, before)) return;
  if (refusedSince(it, before)) { changedUnder(it); return; }
  if (!(it.note || "").trim()) { const n = $("panel").querySelector(".note"); n.classList.add("ask"); n.placeholder = "Write what to change here, then Ctrl+Enter sends it"; n.focus(); return; }
  const items = list(), i = items.findIndex(x => x.key === it.key);
  const next = items[i + 1] || items[i - 1];
  const r = await save(() => api().send_changes(it.key, it.name));
  if (!r.ok) { boxError(it, "judge", r.error); return; }
  if (document.activeElement) document.activeElement.blur();
  sel = next ? next.key : it.key; cur = firstUnscored(selected());
  await refresh(true);
  const sent = S.items.find(x => x.key === it.key), until = sent && sent.reedit && sent.reedit.due;
  const t = toast(`Sent ${short(it)} for changes.`, "Undo", async () => { const b = await save(() => api().take_back(it.key)); if (!b.ok) showError(b.error); else toast("Not sent: your scores and note are back."); sel = it.key; cur = 0; await refresh(true); },
    "Two new versions, A and B, come back to To judge.", until ? left(until) * 1000 : 60000);
  if (until) t.querySelector("span").insertAdjacentHTML("beforeend", ` <span class="nowrap">Undo within <b data-due="${esc(until)}">${mmss(left(until))}</b>.</span>`);
}

async function finish(it) {
  if (!full(it.finalScores)) { showMissing(it.finalScores); return; }
  await flush();
  const items = list(), i = items.findIndex(x => x.key === it.key);
  const next = items[i + 1] || items[i - 1];
  const r = await save(() => api().finish(it.key, it.name));
  if (!r.ok) { boxError(it, "judge", r.error); return; }
  finishing = null;
  if (document.activeElement) document.activeElement.blur();
  sel = next ? next.key : null; cur = firstUnscored(selected());
  await refresh(true);
  toast(`${short(it)} is finished.`, "Undo", async () => { await save(() => api().unfinish(it.key)); tab = "todo"; sel = it.key; cur = 0; await refresh(true); }, "It's in step 2, ready to post.");
}

async function pickSide(it, label) {
  if (picking) return;  // one pick at a time
  if (!it.pair.every(p => full(p.scores))) { const p = it.pair.find(x => !full(x.scores)); selectSide(it, p.label); showMissing(p.scores); return; }
  // Both notes saved first (the other version's file moves to "other versions"), with the note boxes
  // frozen until the pick has gone through, so what is kept is what he sees.
  const before = orphans.length;
  const freeze = on => {
    picking = on ? it.key : null;
    $("panel").querySelectorAll("textarea.note").forEach(n => { n.readOnly = on; });
    $("panel").querySelectorAll(".moment").forEach(menu => { menu.disabled = on; });
  };
  freeze(true);
  let r;
  try {
    await flush();
    const slots = it.pair.map(p => slotOf("note", it.key, p.label, p.name));
    for (const [i, slot] of slots.entries()) {
      if (drafts.has(slot) && !(await saveSlot(slot)) && !refusedSince(it, before)) { boxError(it, "judge", `The note on ${it.pair[i].label} didn't save yet. Press Retry save, then pick.`); return; }
    }
    if (refusedSince(it, before)) { changedUnder(it); return; }
    if (slots.some(slot => drafts.has(slot))) { boxError(it, "judge", "A note changed while it was saving. Pick again."); return; }
    const why = ($("panel").querySelector('[data-field="why"]') || {}).value || "";
    [["video", "shownSrc"], ["videoB", "shownSrcB"]].forEach(([id]) => { const v = $(id); v.pause(); v.removeAttribute("src"); v.load(); });
    shownSrc = shownSrcB = "";  // the other one moves to "other versions": the players let go of the files first
    r = await save(() => api().pick(it.key, label, why));
  } finally {
    freeze(false);
  }
  if (!outcome(it, "judge", r)) { refresh(true); return; }
  side = "A"; cur = 0; whyDraft = {key: null, text: ""};
  await refresh(true);
  toast(`Kept ${label}.`, null, null, "Send it for more changes, or press Finished.");
}

// What Enter twice keeps: the version he scored higher Overall; on a tie, the one on screen.
const keepOf = it => { const [a, b] = it.pair, x = +a.scores.Overall || 0, y = +b.scores.Overall || 0; return x > y ? a.label : y > x ? b.label : side; };
const keepWhy = it => { const [a, b] = it.pair; return (+a.scores.Overall || 0) === (+b.scores.Overall || 0) ? "the one on screen, both Overall " + a.scores.Overall : `scored higher Overall (${a.label} ${a.scores.Overall}, ${b.label} ${b.scores.Overall})`; };
const isArmed = (it, label) => !!armed && armed.key === it.key && armed.label === (label || keepOf(it)) && Date.now() < armed.until;
function arm(it, label) {  // a pick can't be undone: it takes a second press
  armed = {key: it.key, label, until: Date.now() + 5000};
  renderShort(true);
  setTimeout(() => { if (armed && Date.now() >= armed.until) { armed = null; renderShort(false); } }, 5100);  // waits while he types
}
function mainAction(it) {
  if (it.pair) {
    const open = it.pair.find(p => p.label === side) || it.pair[0];
    if (it.pair.every(p => full(p.scores))) {
      if (armed && armed.key === it.key && Date.now() < armed.until) { const label = armed.label; armed = null; pickSide(it, label); return; }
      arm(it, keepOf(it)); return;
    }
    if (!full(open.scores)) showMissing(open.scores);
    else selectSide(it, it.pair.find(p => !full(p.scores)).label);
  } else if (finishing === it.key) finish(it);
  else sendChanges(it);
}

function boxError(it, box, text, action) {
  if (text && /isn't in the folder any more/.test(text)) { showError(`${text} It may have been moved or renamed.`, {act: "folder", label: "Open shorts folder"}); text = ""; }
  panelError = text ? {key: it.key, box, text, ...(action || {})} : null;
  renderShort(true);
}
function outcome(it, box, r) {
  boxError(it, box, r && !r.ok ? r.error : "");
  return r && r.ok;
}

async function tick(it, platform, on, date) {
  await flush();
  const had = it.posted[platform];
  pinned = it.key;
  outcome(it, "post", await save(() => api().set_posted(it.key, it.name, platform, on, date || null)));
  await refresh(true);
  if (on && selected() && where(selected()) === "posted") toast(`${short(it)} is on both: step 3 (Posted).`);
  if (!on && had) toast(`Took the ${PLATFORMS.find(x => x[0] === platform)[1]} tick off ${short(it)}.`, "Undo", () => tick(it, platform, true, had));
}

// Send again / Try again: if it fails, the T3 row or box already says why, so it isn't said twice.
async function resend(it, id, which) {
  const r = await save(() => api().resend_reedit(id));
  await refresh(true);
  const now = selected(), st = now && now[which] ? now[which].status : "";
  if (r.ok) toast("Sent to T3.");
  else if (!st.startsWith("not sent")) boxError(it, "judge", r.error);
}

async function changeFont(it, font) {
  video.pause();
  $("panel").querySelectorAll("[data-font]").forEach(b => { b.disabled = true; });
  await flush();
  outcome(it, "fix", await api().set_caption_font(it.name, font));
  await refresh(true);
}

const ACTS = {
  experiment: it => cuts.open(it),
  restyle: async it => {
    video.pause();
    await flush();
    outcome(it, "fix", await api().restyle(it.name));
    await refresh(true);
  },
  changes: it => sendChanges(it),
  finishing: it => { finishing = it.key; cur = firstUnscored(it); renderShort(true); },
  cancelFinish: it => { finishing = null; cur = firstUnscored(it); renderShort(true); },
  finish: it => finish(it),
  takeBack: async it => {
    await flush();
    const waiting = it.reedit && it.reedit.status === "waiting";
    if (outcome(it, "judge", await save(() => api().take_back(it.key)))) {
      cur = 0; await refresh(true);
      toast(waiting ? "Not sent: your scores and note are back." : "Back to judging: your scores and note are back.");
    }
  },
  unfinish: async it => { await flush(); if (outcome(it, "judge", await save(() => api().unfinish(it.key)))) { tab = "todo"; scoresOpen = null; cur = 0; await refresh(true); } },
  talk: async it => {
    const file = (target(it) || it).name || it.name;  // the version on screen at the press
    await flush();
    const r = await save(() => api().talk(it.key, file));
    await refresh(true);
    const now = selected();
    if (r.ok) toast("A T3 thread for this clip is opening.", null, null, `Find it in T3, named “${threadName(it, file)}”.`);
    else if (!(now && now.talk && now.talk.status.startsWith("not sent"))) boxError(it, "judge", r.error);  // else the T3 row says it
  },
  folder: () => api().open_folder(),
  resendTalk: async it => { await resend(it, it.talk.id, "talk"); },
  // The words and the short are taken at the press, before anything else runs.
  copyCaption: async it => { const text = copyText(it, "copyCaption"); await flush(); copy(text, "Caption", "copyCaption", "", it); },
  copyTitle: async it => {
    const text = copyText(it, "copyTitle");
    await flush();
    if (text) copy(text, "Title", "copyTitle", "", it); else boxError(it, "post", "Type a title first.");
  },
  copyTikTok: async it => {
    const text = copyText(it, "copyTikTok"), title = copyText(it, "copyTitle");
    await flush();
    copy(text, "Title and caption", "copyTikTok", title ? "" : "Caption copied. No title yet: type one to include it.", it);
  },
  copyLink: it => copy(it.info.url, "Twitch link", "copyLink"),
  copyPath: it => copy(it.path, "File location", "copyPath"),
  copyId: it => copy(it.id, "ID", "copyId"),
  useWords: async it => {  // take the suggested opening words as the title
    const text = words(said(it), 70), slot = slotOf("postTitle", it.key, "", it.name), key = it.key, name = it.name;
    it.postTitle = text;
    drafts.set(slot, {key, name, field: "postTitle", which: "", text, call: () => api().set_post_title(key, name, text), what: "title", failed: !!(drafts.get(slot) || {}).failed});
    renderShort(true);
    await saveSlot(slot);
  },
  reveal: async it => { const r = await api().reveal(it.name); if (!r.ok) showError(`${r.error} It may have been moved or renamed.`, {act: "folder", label: "Open shorts folder"}); },
  both: async it => { for (const [p] of PLATFORMS) await tick(it, p, true); },
  teaser: async it => {
    video.pause();
    outcome(it, "fix", await api().teaser(it.name, video.currentTime));
    refresh(true);
  },
  noTeaser: async it => { outcome(it, "fix", await api().teaser(it.name, null)); refresh(true); },
  retrim: async it => { outcome(it, "fix", await api().retrim(it.name)); refresh(true); },
  untrim: async it => { outcome(it, "fix", await api().untrim(it.name)); refresh(true); },
  untitle: async it => {
    if (sure !== it.key) {  // the first press only asks
      sure = it.key; renderShort(true);
      setTimeout(() => { if (sure === it.key) { sure = null; renderShort(false); } }, 5000);
      return;
    }
    sure = null;
    outcome(it, "fix", await api().untitle(it.name)); refresh(true);
  },
  resendReedit: async it => { await resend(it, it.reedit.id, "reedit"); },
  clearError: it => boxError(it, "", ""),
  openScores: it => { scoresOpen = it.key; cur = 0; renderShort(true); },
  closeScores: () => { scoresOpen = null; renderShort(true); },
  aside: async it => {
    await flush();
    const v = $("video"); v.pause(); v.removeAttribute("src"); v.load(); shownSrc = "";
    const vb = $("videoB"); vb.pause(); vb.removeAttribute("src"); vb.load(); shownSrcB = "";
    const items = list(), i = items.findIndex(x => x.key === it.key);
    const next = items[i + 1] || items[i - 1];
    const called = short(it);
    const moved = await save(() => api().set_aside(it.name));
    if (!outcome(it, "fix", moved)) { refresh(true); return; }
    sel = next ? next.key : null; pinned = null;
    await refresh(true);
    toast(`Set aside ${called}.`, "Undo", async () => { const r = await save(() => api().restore(moved.name)); if (!r.ok) showError(r.error); sel = it.key; refresh(true); }, "Nothing was deleted.");
  },
};

$("panel").addEventListener("click", e => {
  const it = selected(), b = e.target.closest("button");
  if (!it || !b) return;
  if (e.detail) b.blur();  // after a mouse click, Space goes back to play and pause
  if (b.dataset.cat) {
    const v = +b.dataset.v;
    cur = S.categories.indexOf(b.dataset.cat);
    setScore(it, b.dataset.cat, (scoresOf(it) || {})[b.dataset.cat] === v && !it.sent ? null : v);  // the rows on screen, A, B or Finished
  } else if (b.dataset.side) { selectSide(it, b.dataset.side); }
  else if (b.dataset.pick) {
    const label = b.dataset.pick;
    if (e.detail) { armed = null; pickSide(it, label); }
    else if (it.pair.every(p => full(p.scores))) {  // Enter or Space on the button: once more to keep it
      arm(it, label);
      const again = $("panel").querySelector(`[data-pick="${label}"]`); if (again) again.focus();
    }
    else pickSide(it, label);  // shows what is missing
  }
  else if (b.dataset.font) changeFont(it, b.dataset.font);
  else if (b.dataset.posted) tick(it, b.dataset.posted, !it.posted[b.dataset.posted]);
  else if (b.dataset.act) {
    if (["talk", "resendTalk", "resendReedit", "takeBack"].includes(b.dataset.act)) b.disabled = true;  // one press, one request
    ACTS[b.dataset.act](it);
  }
});
$("panel").addEventListener("submit", async e => {
  e.preventDefault();
  const it = selected(), input = e.target.querySelector("input");
  if (!it) return;
  const r = await api().retitle(it.name, input.value);
  if (r.ok) { input.value = ""; input.blur(); }
  outcome(it, "fix", r);
  refresh(true);
});
$("panel").addEventListener("input", e => {
  const it = selected(), field = e.target.dataset.field;
  if (field === "newtitle") {
    const text = e.target.value.trim();
    e.target.form.querySelector("button").setAttribute("aria-disabled", !text || text === e.target.defaultValue);
  }
  if (it && field === "why") { whyDraft = {key: it.key, text: e.target.value}; return; }
  if (!it || !field || field === "newtitle") return;
  const t = target(it) || {which: "", name: it.name, obj: it};
  const key = it.key, name = field === "note" ? t.name : it.name, which = t.which, text = e.target.value;
  if (field === "note") { (t.obj || it)[field] = text; const send = $("panel").querySelector('[data-act="changes"]'); if (send) { send.setAttribute("aria-disabled", !allScored(it) || !text.trim()); send.textContent = sendLabel(it); } }
  else it[field] = text;
  updateNext();
  if (field === "postTitle") {  // an empty title offers the opening words; a typed one offers to copy
    $("panel").querySelector('[data-act="copyTitle"]').setAttribute("aria-disabled", !e.target.value.trim());
    const use = $("panel").querySelector('[data-act="useWords"]');
    if (use) { use.hidden = !!text.trim(); $("panel").querySelector('[data-act="copyTitle"]').hidden = !text.trim(); }
  }
  const call = {note: () => api().note(key, name, text, which), caption: () => api().set_caption(key, name, text),
    postTitle: () => api().set_post_title(key, name, text)}[field];
  const what = field === "note" ? "note" : field === "caption" ? "caption" : "title";
  const slot = slotOf(field, key, which, name);
  drafts.set(slot, {key, name, field, which, text, call, what, failed: !!(drafts.get(slot) || {}).failed});
  keepDrafts();
  later(slot, () => saveSlot(slot));
});
$("panel").addEventListener("keydown", e => {
  const it = selected();
  if (it && it.pair && (e.key === "Enter" || e.key === " ") && e.target.matches("[data-pick]")) {
    e.preventDefault(); e.stopPropagation();  // not the button's own click: that one can't tell a held key
    if (e.repeat || !it.pair.every(p => full(p.scores))) { if (!e.repeat) pickSide(it, e.target.dataset.pick); return; }
    const label = e.target.dataset.pick;
    if (armed && armed.key === it.key && armed.label === label && Date.now() < armed.until) { armed = null; pickSide(it, label); return; }  // the second press on the same button keeps it
    arm(it, label);
    const again = $("panel").querySelector(`[data-pick="${label}"]`); if (again) again.focus();
    return;
  }
  if (it && !it.sent && !it.changes && e.key === "Enter" && e.ctrlKey && e.target.matches(".note")) {
    e.preventDefault(); e.target.blur();
    if (!it.pair) mainAction(it);  // in A or B it only leaves the note: a pick takes its own presses
  }
});
$("panel").addEventListener("focusout", () => setTimeout(() => { renderShort(false); noteKeys(); }, 0));
$("panel").addEventListener("focusin", e => {
  noteKeys();
  const b = e.target.closest && e.target.closest("[data-pick]"), it = selected();
  if (b && it && armed && armed.key === it.key && armed.label !== b.dataset.pick) {
    armed = null; renderShort(true);
    const back = $("panel").querySelector(`[data-pick="${b.dataset.pick}"]`); if (back) back.focus();
  }
});
// What the keys line says while he is in the note: only what works from there, and what's next.
const noteTip = it => it.pair || finishing === it.key ? "<kbd>Esc</kbd> leaves the note"
  : allScored(it) ? "<kbd>Ctrl</kbd><kbd>⏎</kbd> send · <kbd>Esc</kbd> leaves the note"
  : `<kbd>Esc</kbd> leaves the note, then score the rest (${S.categories.length - scored(it)} to go)`;
function noteKeys() {
  const it = selected(), send = $("panel").querySelector('[data-act="changes"]');
  const tip = $("panel").querySelector(".keys .escnote");
  if (it && tip) tip.innerHTML = noteTip(it);
  if (it && send && !it.pair) send.textContent = sendLabel(it);
  updateNext();
}
$("makeForm").addEventListener("focusin", () => mkRed());
$("makeForm").addEventListener("focusout", () => setTimeout(mkRed, 0));
$("panel").addEventListener("click", e => {  // remember an unfolded "Fix it" across refreshes
  const fold = e.target.closest("summary");
  if (fold && fold.parentElement.matches(".fix")) setTimeout(() => {
    fixOpen = fold.parentElement.open ? sel : "shut:" + sel;
    if (fixOpen) $("panel").querySelector("details.fix").scrollIntoView({block: "nearest"});
  }, 0);
});

$("list").addEventListener("click", e => { const b = e.target.closest(".item"); if (b) { pick(b.dataset.key); if (e.detail) b.blur(); } });
$("listhead").addEventListener("change", e => {
  if (e.target.id === "order") order = e.target.value; else if (e.target.id === "filter") filter = e.target.value; else return;
  e.target.blur(); pinned = null; render(true);
});
$("listfoot").addEventListener("click", async e => {
  const d = e.target.dataset;
  if (d.restore) { const r = await save(() => api().restore(d.restore)); showError(r.ok ? "" : r.error); refresh(true); }
  else if (d.copyid) { const r = await api().copy(d.copyid); if (r.ok) toast(`Copied ${d.copyid}.`); else showError(r.error); }
  else if (d.act) headerAct(d.act);
});
$("blank").addEventListener("click", e => {
  if (e.target.dataset.showall) { filter = "all"; render(true); }
  else if (e.target.dataset.go) document.querySelector(`.tab[data-tab="${e.target.dataset.go}"]`).click();
});
document.querySelectorAll(".tab").forEach(b => b.onclick = async () => {
  await flush(); tab = b.dataset.tab; sel = null; pinned = null; scoresOpen = null; fixOpen = null; finishing = null; side = "A"; armed = null; whyDraft = {key: null, text: ""}; filter = "all"; panelError = null; b.blur(); render(true);
});

$("jobs").addEventListener("click", async e => {
  if (e.target.dataset.dismiss) { await api().dismiss_job(e.target.dataset.dismiss); refresh(); }
  else if (e.target.dataset.addfile) { $("choose").click(); }
  else if (e.target.dataset.retry) { e.target.disabled = true; const r = await api().retry_job(e.target.dataset.retry); showError(r.ok ? "" : r.error); refresh(); }
});
$("strip").addEventListener("click", async e => {
  const d = e.target.dataset;
  if (d.confirm) {
    const a = ask; ask = null; renderStrip();
    if (a && d.confirm === "yes") made(await api().make(a.link, a.title, true));
    refresh(true);
  } else if (d.ask) {
    e.target.disabled = true;
    const r = await api().answer_ask(d.ask, !!d.yes);
    if (!r.ok) showError(r.error, pastIt(r.error)); else if (d.yes) $("mkTitle").value = "";
    refresh(true);
  }
  else if (d.clear) showError("");
  else if (d.stripAct === "folder") api().open_folder();
  else if (d.stripAct === "retrysave") retrySaves();
  else if (d.stripAct === "news" || d.stripAct === "dismissNews") {
    seenBuild = S.installedVersion;
    try { localStorage.setItem("seenBuild", seenBuild); } catch (err) { /* session only */ }
    if (d.stripAct === "news") { e.stopPropagation(); showActivity(true); $("activity").scrollTop = 0; }
    renderStrip();
  }
  else if (d.stripAct === "update") { e.target.disabled = true; const r = await api().restart_to_update(); if (!r.ok) { showError(r.error); e.target.disabled = false; } }
  else if (d.stripAct === "copyorphans") { const r = await api().copy(orphans.map(o => o.text).join("\n\n")); if (r.ok) toast("Copied: paste them where they belong."); else showError(r.error); }
  else if (d.stripAct === "droporphans") { orphans = []; keepDrafts(); renderStrip(); }
  else if (d.stripAct === "link") { showError(""); $("mkLink").focus(); $("mkLink").select(); }
  else if (d.stripAct === "addfile") { showError(""); $("choose").click(); }
});

$("sw").onclick = async () => {
  $("sw").disabled = true;
  const r = await api().set_watcher(!S.watcher.on);
  showError(r.ok ? "" : r.error);
  $("sw").disabled = false;
  refresh();
};

async function headerAct(act) {
  if (act === "check") {
    const r = await api().check_now();
    if (r && r.ok === false) showError(r.error); else toast(onServer() ? "Asking your server for new shorts" : "Checking Twitch now");
    refresh();
  } else if (act === "folder") api().open_folder();
}
const showActivity = on => { $("activity").hidden = !on; $("activityBtn").setAttribute("aria-expanded", on); if (on) renderActivity(); };
$("activityBtn").onclick = e => { e.stopPropagation(); showActivity($("activity").hidden); };
$("styleBtn").onclick = e => { e.stopPropagation(); showActivity(false); myStyle.open(); };
$("activity").addEventListener("click", async e => {
  e.stopPropagation();
  const d = e.target.dataset;
  if (d.mode) { showActivity(false); cuts.mode(); }
  else if (d.maker) { showActivity(false); maker.open(); }
  else if (d.act) { headerAct(d.act); showActivity(false); }
  else if (d.resend) {
    e.target.disabled = true;
    const said = await api().resend_drop(d.resend);
    if (!said.startsWith("not sent")) toast(said);  // else its row says why, with Send again
    $("activity").dataset.html = ""; e.target.disabled = false;
    await refresh(); renderActivity();
  }
  else if (d.forget) {
    await api().forget_drop(d.forget); refresh();
    toast("Won't remind you about that video.", "Undo", async () => { await api().forget_drop(d.forget, true); refresh(); });
  }
});
document.addEventListener("click", () => showActivity(false));

// The button that gets past a refusal from the header: another link, or the video file again.
const pastIt = msg => /isn't a link to one Twitch clip|clip link/.test(msg) ? {act: "link", label: "Paste another link"}
  : /video isn't there any more|no Twitch link or source file/.test(msg) ? {act: "addfile", label: "Add file…"} : null;
function made(r) {
  if (r.ok === false) { showError(r.error, pastIt(r.error)); return; }
  showError("");
  $("mkLink").value = ""; $("mkTitle").value = ""; mkRed();
  if (document.activeElement) document.activeElement.blur();
}
$("makeForm").onsubmit = async e => {
  e.preventDefault();
  if ($("mkGo").disabled) return;
  $("mkGo").disabled = true;   // one press, one short
  ask = null;
  const link = $("mkLink").value, title = $("mkTitle").value;
  const r = await api().make(link, title);
  if (r.confirm) {
    ask = {text: r.confirm, link, title}; errorText = "";
    const old = S.items.find(i => i.key === r.key);  // show the one that would be replaced
    if (old) { tab = where(old); filter = "all"; await pick(old.key); render(true); }
  } else made(r);
  $("mkGo").disabled = false;
  refresh();
};
$("mkLink").addEventListener("input", () => { ask = null; showError(""); mkRed(); });

// The player: one big button until it is playing.
const video = $("video");
$("bigplay").onclick = () => { video.play(); };
video.addEventListener("play", () => { $("bigplay").hidden = true; });
video.addEventListener("click", () => { $("bigplay").hidden = true; });
const videoB = $("videoB");
const activeVideo = it => it.pair && side === "B" ? videoB : video;

function selectSide(it, label) {
  if (picking === it.key) return;
  if (side !== label) activeVideo(it).pause();
  side = label;
  armed = null;
  cur = firstUnscored(it);
  renderShort(true);
}

for (const [id, label, player] of [["playerA", "A", video], ["playerB", "B", videoB]]) {
  const choose = () => {
    const it = selected();
    if (it && it.pair && side !== label) selectSide(it, label);
  };
  $(id).addEventListener("pointerdown", choose);
  // Playback from the native controls can start without a pointer press.
  player.addEventListener("play", () => { if (!player.paused) choose(); });
}

// Times refer to the rendered short. A teaser or a cut can put the source at a different time.
$("panel").addEventListener("pointerdown", e => {
  if (e.target.matches(".moment")) activeVideo(selected()).pause();
});
$("panel").addEventListener("change", e => {
  const it = selected(), menu = e.target;
  if (!it || !menu.matches(".moment") || !menu.value || picking === it.key) return;
  const note = $("panel").querySelector("textarea.note"), player = activeVideo(it);
  player.pause();
  const tenths = Math.floor(player.currentTime * 10);
  const time = mmss(Math.floor(tenths / 10)) + "." + tenths % 10;
  const label = it.pair ? " " + side : "";
  const change = menu.value === "custom" ? "" : menu.value;
  menu.selectedIndex = 0;
  note.value += (note.value && !note.value.endsWith("\n") ? "\n" : "") +
    `[Short v${it.version}${label} @ ${time}] ${change}`;
  note.dispatchEvent(new Event("input", {bubbles: true}));
  note.focus();
  note.setSelectionRange(note.value.length, note.value.length);
  note.scrollTop = note.scrollHeight;
});

// Drop area. The drop itself is handled in Python (it gets the files' full paths); this only shows it.
let dragDepth = 0;
const hasFiles = e => [...(e.dataTransfer?.types || [])].includes("Files");
document.addEventListener("dragenter", e => { e.preventDefault(); if (hasFiles(e)) { dragDepth++; $("dropveil").hidden = false; } });
document.addEventListener("dragleave", () => { if (--dragDepth <= 0) { dragDepth = 0; $("dropveil").hidden = true; } });
document.addEventListener("dragover", e => e.preventDefault());
document.addEventListener("drop", e => { e.preventDefault(); dragDepth = 0; $("dropveil").hidden = true; });
// What could not be added shows up with the jobs and stays; only the good news passes by.
window.dropped = lines => {
  if ((lines || []).some(l => /: making a short/.test(l))) $("mkTitle").value = "";
  const good = (lines || []).filter(l => /: (making a short|sent to T3)/.test(l));
  if (good.length) toast(good.join(" · "));
  refresh(true);
};
$("choose").onclick = async () => window.dropped(await api().choose_files($("mkTitle").value));

// Keys, for judging without the mouse. Never while typing in a box.
document.addEventListener("keydown", e => {
  if ($("cuts")?.open || $("mystyle")?.open || $("settings")?.open) return;
  if (e.key === "Escape") {
    if (speak.cancel()) return;  // Esc while Clips is listening throws those words away
    if (armed) { armed = null; renderShort(false); }  // Esc lets go of a pick waiting for its second press
    const inBox = document.activeElement && document.activeElement !== document.body;
    showActivity(false); if (inBox) document.activeElement.blur();
    else if (finishing && finishing === sel) ACTS.cancelFinish(selected());
    return;
  }
  if (!S || e.ctrlKey || e.altKey || e.metaKey || e.target.matches("input, textarea, select")) return;
  const it = selected(); if (!it) return;
  if (/^[0-9]$/.test(e.key)) {
    if (!rowsOpen(it) || it.sent) return;  // a finished short's scores change only by a click
    e.preventDefault();
    setScore(it, S.categories[cur], e.key === "0" ? 10 : +e.key);
  } else if (e.key === "ArrowUp" || e.key === "ArrowDown") {
    if (!rowsOpen(it) || it.sent) return;
    e.preventDefault();
    cur = (cur + (e.key === "ArrowDown" ? 1 : S.categories.length - 1)) % S.categories.length;
    markCur();
  } else if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
    e.preventDefault(); activeVideo(it).currentTime += e.key === "ArrowRight" ? 3 : -3;
  } else if (e.key === " " && !e.target.matches("button, video, summary")) {
    e.preventDefault(); const v = activeVideo(it); if (v.paused) v.play(); else v.pause();
  } else if ((e.key === "a" || e.key === "A" || e.key === "b" || e.key === "B") && it.pair && picking !== it.key) {
    selectSide(it, e.key.toUpperCase());
  } else if (e.key === "Enter" && !e.target.matches("button, summary") && !it.sent && !it.changes) {
    e.preventDefault(); if (!e.repeat) mainAction(it);  // a held Enter is one press
  } else if (e.key.toLowerCase() === "m" && !e.repeat) {
    const menu = $("panel").querySelector(".moment:enabled");
    if (menu) {
      e.preventDefault();
      activeVideo(it).pause();
      menu.focus();
      menu.showPicker?.();
    }
  } else if ((e.key === "t" || e.key === "T") && !e.repeat && $("panel").querySelector(".speak")) {
    e.preventDefault(); speak.toggle();
  } else if ((e.key === "n" || e.key === "N") && rowsOpen(it) && !it.sent) {
    const note = $("panel").querySelector("textarea.note");
    if (note) { e.preventDefault(); note.focus(); note.setSelectionRange(note.value.length, note.value.length); }  // carry on at the end
  } else if ((e.key === "f" || e.key === "F") && !it.sent && !it.pair && !it.changes && finishing !== it.key) {
    e.preventDefault(); ACTS.finishing(it);
  } else if (e.key === "j" || e.key === "J") step(1);
  else if (e.key === "k" || e.key === "K") step(-1);
});

// The header's second box has room for less in a small window.
const narrow = matchMedia("(max-width: 860px)");
const fit = () => { $("mkTitle").placeholder = narrow.matches ? "Big text" : "Big text (optional)"; };
narrow.addEventListener("change", fit); fit();
matchMedia("(max-height: 640px)").addEventListener("change", () => render(true));

setInterval(() => {
  let ended = false;
  document.querySelectorAll("[data-due]").forEach(el => { const n = left(el.dataset.due); el.textContent = mmss(n); ended = ended || !n; });
  if (ended) { listSig = ""; render(); }  // its minute is up: say it is going (the box he types in waits)
}, 1000);
window.addEventListener("pywebviewready", () => { refresh(true); setInterval(refresh, 2000); });
