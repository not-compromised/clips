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
const watcherSentence = () => {
  const w = S.watcher;
  return w.on
    ? `Checks Twitch every ${S.every} minutes and makes shorts from new clips. While you're live it checks every minute and works slowly in the background, so your game keeps its speed.` + (w.next && w.next !== "N/A" ? ` Next check ${w.next}.` : "")
    : "Nothing checks Twitch. Switch on to make shorts from new clips by itself.";
};

function renderTop() {
  const w = S.watcher;
  $("sw").setAttribute("aria-checked", w.on ? "true" : "false");
  $("swWhat").textContent = w.on ? "Watcher on" : "Watcher off";
  $("swSub").textContent = w.on ? `every ${S.every} min; every minute when live` : "not checking Twitch";
  $("watch").title = watcherSentence();
  const counts = {todo: 0, judged: 0, posted: 0};
  S.items.forEach(i => counts[where(i)]++);
  $("nTodo").textContent = counts.todo; $("nJudged").textContent = counts.judged; $("nPosted").textContent = counts.posted;
  document.querySelectorAll(".tab").forEach(b => b.setAttribute("aria-selected", b.dataset.tab === tab));
  mkRed();
  const stuck = (S.drops || []).filter(d => d.status.startsWith("not sent")).length;
  put("activityCount", stuck ? ` · ${stuck} not sent` : "");
  $("activityBtn").classList.toggle("attention", !!stuck);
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

// Under the header, next to the boxes that caused them: questions and refusals.
function renderStrip() {
  if (!S) return;
  const rows = [];
  if (ask) rows.push(`<div class="note-row ask"><b>Replace it?</b><span>${esc(ask.text)}</span><button class="btn primary" data-confirm="yes">Remake it</button><button class="btn" data-confirm="no">Cancel</button></div>`);
  (S.asks || []).forEach((a, i) => rows.push(`<div class="note-row ask"><b>Replace it?</b><span>${esc(a.text)}</span><button class="btn ${i || ask ? "" : "primary"}" data-ask="${esc(a.id)}" data-yes="1">Remake it</button><button class="btn" data-ask="${esc(a.id)}">Cancel</button></div>`));
  const unsaved = [...drafts.values()].filter(d => d.failed);
  if (unsaved.length) rows.push(`<div class="note-row error"><b>Not saved</b><span>The ${[...new Set(unsaved.map(d => d.what))].join(" and ")} didn't save. Your words are still in the box.</span><button class="btn" data-strip-act="retrysave">Retry save</button></div>`);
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
    <p>${esc(watcherSentence())}</p>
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
    if (job(it.key)) chips.push(`<span class="chip busy">Remaking…</span>`);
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
      <span class="under"><span class="m">${esc(day(info.date) || day(it.made))}<span class="len">${secs(it.seconds) ? " · " + secs(it.seconds) : ""}</span><span class="game">${info.game ? " · " + esc(tight ? gameShort(info.game) : info.game) : ""}</span></span>${chips.join("")}</span></span></button></li>`;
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
  let foot = `<p title="${esc(watcherSentence())}">${state} ${esc(S.last)}</p>
    <div class="links"><button class="linkbtn" data-act="check">Check now</button><button class="linkbtn" data-act="folder">Open folder</button></div>`;
  if (S.aside.length) foot += `<details ${$("listfoot").querySelector("details[open]") ? "open" : ""}><summary>${S.aside.length} set aside: bring back</summary><div class="aside">${S.aside.map(a =>
    `<button class="linkbtn" data-restore="${esc(a.name)}" title="${esc(a.name)}">Bring back ${esc(nameOf(a))}${a.info.date ? ` (${esc(day(a.info.date))})` : ""}</button>`).join("")}</div></details>`;
  put("listfoot", foot);
}

// ---------------------------------------------------------------- the short on screen
function scoreRows(scores, keys = true) {
  return S.categories.map((c, i) => {
    const v = scores[c] || 0;
    const dots = Array.from({length: 10}, (_, k) => k + 1).map(n =>
      `<button type="button" tabindex="-1" class="${n === v ? "sel" : n < v ? "lit" : ""}" data-cat="${c}" data-v="${n}" aria-pressed="${n === v}" aria-label="${shownAs(c)} ${n}">${n}</button>`).join("");
    return `<div class="score ${c === "Overall" ? "overall" : ""} ${keys && i === cur ? "cur" : ""}" data-row="${i}"><span class="lab" ${c === "Title" ? `title="The big text on the video"` : ""}>${shownAs(c)}</span><div class="dots">${dots}</div></div>`;
  }).join("");
}
const summary = scores => `<div class="sum">${S.categories.map(c => `<span class="${c === "Overall" ? "overall" : ""}">${shownAs(c)} <b>${esc(scores[c] ?? "–")}</b></span>`).join("")}</div>`;

function sendLabel(it) {
  const left = S.categories.filter(c => !it.scores[c]);
  if (left.length) return left.length === S.categories.length ? "Send for changes · score all six first" : `Send for changes · still to score: ${left.map(shownAs).join(", ")}`;
  return (it.note || "").trim() ? `Send for changes  ${inNote() ? "Ctrl+⏎" : "⏎"}` : "Send for changes · write a note first (N)";
}

const inNote = () => !!document.activeElement && document.activeElement.matches("textarea.note");
const errorIn = (it, box) => panelError && panelError.key === it.key && panelError.box === box
  ? `<div class="err"><span>${esc(panelError.text)}</span>${panelError.act ? `<button type="button" class="btn" data-act="${panelError.act}">${esc(panelError.label)}</button>` : ""}<button type="button" class="btn quiet" data-act="clearError">Dismiss</button></div>` : "";
const noteBox = (note, hint) => `<textarea class="note" data-field="note" aria-label="Note" placeholder="${innerHeight < 640 ? "N: what to change" : hint || "N: what to change, what you liked"}">${esc(note)}</textarea>`;
const changesList = info => ((info || {}).changes || "").split("; ").filter(c => c && c !== "none listed");

// What the T3 task names a thread: "Clip: <big text, else the short's name>", for the file the request was for.
const threadName = (it, file) => {
  const v = [it, ...(it.pair || [])].find(x => x.name === file) || it;
  return `Clip: ${(v.info || {}).title || (file || v.name).replace(/\.mp4$/i, "")}`;
};
// The button that opens a T3 thread to work on this clip together with an agent, and how that went.
function talkRow(it) {
  const t = it.talk, st = t ? t.status : "";
  let line = `<span class="long">Want to change it yourself, with an agent?</span><span class="short">With an agent:</span>`;
  const named = esc(threadName(it, (t && t.name) || ((target(it) || {}).obj || it).name));
  if (st === "sent") line = `<span class="long">Sent to T3 at ${esc(clock(t.sent_at))}: a thread named “${named}” opens there in a few minutes.</span><span class="short">Sent to T3 at ${esc(clock(t.sent_at))}.</span>`;
  else if (st === "working") line = `<span class="long">A T3 thread for this clip is open in T3, named “${named}” (since ${esc(clock(t.sent_at))}).</span><span class="short">T3 thread open since ${esc(clock(t.sent_at))}.</span>`;
  else if (st.startsWith("not sent")) line = `The T3 thread didn't open. ${esc(notSentWords(st).replace("press Send again", "press Try again").replace("Press Send again", "Press Try again"))}`;
  const again = t && (st.startsWith("not sent") || t.stuck), going = (st === "sent" || st === "working") && !again;
  return `<span class="grp talk ${t ? "said" : ""} ${st.startsWith("not sent") ? "bad" : ""}"><span class="hint grow">${line}</span>${again
    ? `<button class="btn" data-act="resendTalk">Try again</button>` : going ? ""
    : `<button class="btn quiet" data-act="talk" title="Opens a new thread in T3 with this clip, its scores and notes, so you can tell an agent what to change">Work on it in T3</button>`}</span>`;
}

function judgeBox(it) {
  const v = it.version > 1 ? ` · version ${it.version}` : "";
  return `<div class="box judge">
    <h3>Judge it${v}<span class="keytip">keys 1–9, 0 = 10 · ↑ ↓ row</span></h3>
    <div class="scores">${scoreRows(it.scores)}</div>
    <div class="finish">${noteBox(it.note)}<button class="btn primary wide" data-act="changes" aria-disabled="${!allScored(it) || !(it.note || "").trim()}">${esc(sendLabel(it))}</button></div>
    <div class="row ends"><span class="grp"><span class="hint grow">Happy with it as it is?</span><button class="btn" data-act="finishing">Finished… (F)</button></span>${talkRow(it)}</div>
    ${errorIn(it, "judge")}</div>`;
}

// An A/B pair: both side by side on the left; score A, score B, then pick the better one.
function abBox(it) {
  const t = target(it), both = it.pair.every(p => full(p.scores));
  const tabs = it.pair.map(p => `<button type="button" class="side ${p.label === t.which ? "on" : ""}" data-side="${p.label}" aria-pressed="${p.label === t.which}">
      <b>${p.label}</b> <span>${esc(styleOf(p) || "")}</span> <i>${full(p.scores) ? `Overall ${p.scores.Overall}` : `${S.categories.filter(c => p.scores[c]).length} of 6`}</i></button>`).join("");
  const need = it.pair.filter(p => !full(p.scores)).map(p => `${p.label} needs ${S.categories.filter(c => !p.scores[c]).length} more`);
  return `<div class="box judge ab">
    <h3><span class="ttl">A or B? · scoring <b class="now">${t.which}</b></span><span class="keytip"><span class="long">keys A B switch · 1–9, 0 = 10 · ↑↓</span><span class="short">A B · 1–9, 0 = 10 · ↑↓</span></span></h3>
    <div class="sides">${tabs}</div>
    <div class="scores">${scoreRows(t.scores)}</div>
    ${noteBox(t.obj.note, `N: note on ${t.which}, what works, what still needs changing`)}
    <div class="row pick"><input class="grow" data-field="why" maxlength="200" placeholder="Why?" aria-label="Why that one, optional" value="${esc(whyDraft.key === it.key ? whyDraft.text : "")}">
      ${it.pair.map(p => { const keep = both && p.label === (armed && armed.key === it.key && Date.now() < armed.until ? armed.label : keepOf(it)); return `<button class="btn ${keep ? "primary" : ""} ${both && isArmed(it, p.label) ? "armed" : ""}" data-pick="${p.label}" aria-disabled="${!both}">${p.label} is better${keep ? "  ⏎ ⏎" : ""}</button>`; }).join("")}</div>
    <p class="need">${!both ? `Score both fully before picking: ${need.join(", ")}.` : armed && armed.key === it.key && Date.now() < armed.until ? `<span class="long">Press Enter again within </span><span class="short">Enter within </span><b data-due="${new Date(armed.until).toISOString()}">${mmss(Math.max(0, Math.ceil((armed.until - Date.now()) / 1000)))}</b> <span class="long">to keep</span><span class="short">keeps</span> ${armed.label}, or click ${it.pair.find(p => p.label !== armed.label).label}<span class="long"> is better</span>.` : `<span class="long">Both scored. Click the better one, or press Enter twice to keep ${keepOf(it)}, ${keepWhy(it)}. The why is optional.</span><span class="short">Click one, or Enter twice keeps ${keepOf(it)} (Overall ${it.pair.map(p => p.scores.Overall).join(" to ")}).</span>`}</p>
    <div class="row ends">${talkRow(it)}</div>
    ${errorIn(it, "judge")}</div>`;
}

// Finished: he scores the finished short once more, then it goes to step 2.
function finishBox(it) {
  return `<div class="box judge finishing">
    <h3>Finished: score it once more<span class="keytip">keys 1–9, 0 = 10 · ↑ ↓ row</span></h3>
    <div class="scores">${scoreRows(it.finalScores)}</div>
    <div class="row"><button class="btn primary" data-act="finish" aria-disabled="${!full(it.finalScores)}">${full(it.finalScores) ? "Done: ready to post  ⏎" : "Done: ready to post · score all six first"}</button>
      <button class="btn quiet" data-act="cancelFinish">Not yet (Esc)</button></div>
    ${errorIn(it, "judge")}</div>`;
}

// Sent for changes: where the re-edit is, when it went, and the one way forward.
function changesBox(it) {
  const r = it.reedit, st = r ? r.status : "", last = it.rounds[it.rounds.length - 1] || {};
  const when = r && r.sent_at ? `Sent to T3 at ${esc(clock(r.sent_at))}, ${esc(ago(r.sent_at))}.` : r ? `Sent for changes at ${esc(clock(r.added))}.` : "";
  let head = "Sent for changes", line, buttons = "", warn = false;
  const linkGone = st === "not sent: T3 link missing";  // Send again can't work until the link is back
  if (st === "waiting" && due(r)) { line = `Goes to T3 in <b data-due="${esc(r.due)}">${mmss(left(r.due))}</b>, to be re-edited into two new versions, A and B. Changed your mind? Undo.`; buttons = `<button class="btn" data-act="takeBack">Undo</button>`; }
  else if (st === "waiting") { head = "Going to T3"; line = `Sent for changes at ${esc(clock(r.added))}. The minute for Undo is over: it's on its way to be re-edited into A and B.`; }
  else if (r && r.stuck) { head = "No answer from T3"; warn = true; line = `${when} Nothing has come back. Send it again, or judge it again yourself.`; buttons = `<button class="btn ${linkGone ? "" : "primary"}" data-act="resendReedit">Send again</button>`; }
  else if (st === "sent") { head = "With T3: waiting its turn"; line = `${when} A and B come back here when they're made.`; }
  else if (st === "working") { head = "With T3: making A and B"; line = `${when} They come back here when they're done.`; }
  else if (st.startsWith("not sent")) { head = "Not sent to T3"; warn = true; line = `${esc(notSentWords(st))} <span class="when">Tried at ${esc(clock(r.sent_at || r.added))}.</span>`; buttons = `<button class="btn ${linkGone ? "" : "primary"}" data-act="resendReedit">Send again</button>`; }
  else if (st === "failed") { head = "Re-edit failed"; warn = true; line = `T3 couldn't make A and B.${r.why ? ` It says: ${esc(r.why)}.` : ""} ${when}`; buttons = `<button class="btn ${linkGone ? "" : "primary"}" data-act="resendReedit">Send again</button>`; }
  else if (st === "skipped") { head = "Skipped by T3"; line = `${r.why ? esc(r.why.charAt(0).toUpperCase() + r.why.slice(1)) + "." : ""} ${when} Send it again, or judge it again yourself.`; buttons = `<button class="btn ${linkGone ? "" : "primary"}" data-act="resendReedit">Send again</button>`; }
  else { head = "No new versions"; line = `${r && r.why ? `T3 says ${esc(r.why)}.` : "The re-edit ended without new versions."} ${when}`; }
  return `<div class="box judge changing ${warn ? "warn" : ""}">
    <h3>${head}<span class="keytip">version ${esc(last.version || it.version)}</span></h3>
    <div class="row"><span class="hint grow">${line}</span>${buttons}</div>
    ${summary(last.scores || {})}
    ${last.note ? `<p class="tip">Your note: “${esc(last.note)}”</p>` : ""}
    ${(!reediting(it) || (r && r.stuck)) && st !== "waiting" ? `<div class="row"><span class="hint grow">Judge it again instead? Your scores and note come back.</span><button class="btn ${buttons && !linkGone ? "quiet" : "primary"}" data-act="takeBack">Back to judging</button></div>` : ""}
    ${errorIn(it, "judge")}</div>`;
}

// Judged (step 2): the finished scores, and the rounds it went through.
function finishedBox(it) {
  const open = scoresOpen === it.key;
  const rounds = it.rounds.length ? `<details class="said"><summary>Earlier rounds (${it.rounds.length})</summary>${it.rounds.map(r =>
    `<p><b>Version ${esc(r.version)}</b> · Overall ${esc((r.scores || {}).Overall ?? "–")}${r.note ? ` · “${esc(r.note)}”` : ""}</p>`).join("")}</details>` : "";
  return `<div class="box judge">
    <h3>Finished scores<span class="saved">✓ Finished ${esc(day(it.sentAt))}</span></h3>
    ${open ? `<div class="scores">${scoreRows(it.finalScores, false)}</div><p class="need">Click a number to change it; it saves by itself. Number keys stay off for finished shorts.</p>` : summary(it.finalScores)}
    ${rounds}
    <div class="row">${open ? `<button class="btn primary" data-act="closeScores">Done changing</button>` : `<button class="btn" data-act="openScores">Change scores</button>`}
      <button class="btn quiet fin" data-act="unfinish"><span class="long">Not finished: back to judging</span><span class="short">Not finished</span></button>
      <button class="btn quiet" data-act="aside" ${job(it.key) ? "disabled" : ""} title="Moves it to the 'set aside' folder. Nothing is deleted.">Set aside</button></div>
    ${errorIn(it, "judge")}</div>`;
}

// The copy button to press next: the caption while YouTube is left to post, TikTok's once only TikTok is.
const copied = new Map();  // short -> {copy button: the words it copied}, this session, so the red can move on
// The words each copy button would copy now; a copy counts only while the words are still the same.
const shown = (it, field, fallback) => { const d = drafts.get(slotOf(field, it.key, "", it.name)); return d ? d.text : fallback; };  // what is in the box
const copyText = (it, act) => {
  const title = (shown(it, "postTitle", postTitle(it)) || "").trim(), caption = shown(it, "caption", it.caption) || "";
  return act === "copyTitle" ? title : act === "copyCaption" ? caption
    : !title || caption.trim().startsWith(title) ? caption.trim() : `${title} ${caption.trim()}`;
};
const didCopy = (it, act) => { const c = copied.get(it.key); return !!c && c.has(act) && c.get(act) === copyText(it, act); };
const redCopy = it => !it.posted.youtube
  ? (!didCopy(it, "copyCaption") ? "caption" : !copyText(it, "copyTitle") ? "typetitle" : !didCopy(it, "copyTitle") ? "title" : "markyoutube")
  : !it.posted.tiktok ? (!didCopy(it, "copyTikTok") ? "tiktok" : "marktiktok") : "";
function postBox(it) {
  const toggles = PLATFORMS.map(([p, label]) => {
    const at = it.posted[p];
    return `<button type="button" class="btn ${at ? "done" : redCopy(it) === "mark" + p ? "primary" : ""}" data-posted="${p}" aria-pressed="${!!at}" title="${at ? "Click to take the tick off" : "Tick it once you have posted it"}">${
      at ? `✓ <span class="long">Posted on</span><span class="short">On</span> ${label} · ${esc(day(at))}` : `Mark posted: ${label}`}</button>`;
  }).join("");
  const both = PLATFORMS.every(([p]) => !it.posted[p]) ? `<button type="button" class="btn quiet" data-act="both">Mark both posted</button>` : "";
  return `<div class="box post">
    <h3>${where(it) === "posted" ? "3 · Posted" : "2 · Post it"}<span class="tip">you post by hand; nothing is uploaded from here</span></h3>
    <div class="pf"><div class="flabel">YouTube title</div>
    <div class="row field"><textarea class="grow posttitle" data-field="postTitle" aria-label="YouTube title to paste" maxlength="100" placeholder="Type a YouTube title">${esc(postTitle(it))}</textarea>
      <button class="btn ${redCopy(it) === "title" ? "primary" : ""}" data-act="copyTitle" ${!(postTitle(it) || "").trim() && said(it) ? "hidden" : ""} aria-disabled="${!(postTitle(it) || "").trim()}">Copy title${didCopy(it, "copyTitle") ? " ✓" : ""}</button>${
      said(it) ? `<button type="button" class="btn" data-act="useWords" ${(postTitle(it) || "").trim() ? "hidden" : ""} title="Puts these words in the title: ${esc(words(said(it), 70))}">Use <span class="long">opening </span>words</button>` : ""}</div></div>
    <div class="pf"><div class="flabel">Caption</div>
    <textarea class="caption" data-field="caption" aria-label="Caption to paste">${esc(it.caption)}</textarea></div>
    <div class="row">
      <button class="btn ${redCopy(it) === "caption" ? "primary" : ""}" data-act="copyCaption">Copy caption${didCopy(it, "copyCaption") ? " ✓" : ""}</button>
      <button class="btn ${redCopy(it) === "tiktok" ? "primary" : ""}" data-act="copyTikTok" title="Title and caption together, for TikTok's one box">Copy for TikTok${didCopy(it, "copyTikTok") ? " ✓" : ""}</button>
      <button class="btn" data-act="copyPath" title="Paste this into the upload window's file box">Copy file location</button>
      <button class="btn" data-act="reveal">Show file</button>
    </div>
    <div class="row">${toggles}${both}</div>
    ${errorIn(it, "post")}</div>`;
}

function fixBox(it) {
  if (it.pair || it.changes || finishing === it.key) return "";
  const info = it.info || {}, can = (info.url || info.source) && it.version === 1, busy = job(it.key);
  const off = busy ? `disabled title="Being remade now"` : "";
  const whole = (info.trimmed || "").startsWith("off");
  const inside = `
    ${it.version > 1 ? `<span class="hint">This version was made by T3 from your notes, so its big text and cuts can't be changed here. Write what to change in the note and send it for changes.</span>` : can ? `<div class="flabel">Big text on the video <span><span class="long">first 3 seconds · a change remakes it</span><span class="short">a change remakes it</span></span></div>
    <form class="row field retitle"><input class="grow" data-field="newtitle" maxlength="60" value="${esc(info.title || "")}" placeholder="None yet: type some" aria-label="Big text on the video">
      <button class="btn" ${off || 'aria-disabled="true"'}>${info.title ? "Change it" : "Add it"}</button>${
        info.title ? `<button type="button" class="btn" data-act="untitle" ${off}>${sure === it.key ? "Yes, remove it" : "Remove"}</button>` : ""}</form>` : `<span class="hint">No Twitch link or source file to remake this one from.</span>`}
    ${trimmed(it) ? `<div class="row"><span class="hint grow">The program cut ${esc(trimmed(it))} where nothing happens.</span><button class="btn" data-act="untrim" ${off}>Put the cut back</button></div>` : ""}
    ${whole && can && !info.moment ? `<div class="row"><span class="hint grow">This one keeps the whole clip.</span><button class="btn" data-act="retrim" ${off}>Trim the dull start</button></div>` : ""}
    ${errorIn(it, "fix")}
    <div class="row foot">
      ${info.url ? `<button class="btn quiet" data-act="copyLink">Copy Twitch link</button>` : ""}
      ${it.sent ? "" : `<button class="btn quiet" data-act="reveal">Show file</button>
      <button class="btn quiet" data-act="aside" ${off || `title="Moves it to the 'set aside' folder. Nothing is deleted."`}>Set aside</button>`}
    </div>`;
  if (it.sent && it.version > 1) return "";
  const what = it.sent ? `Fix it: big text on the video${trimmed(it) ? ", trimmed part" : ""}` : `More: ${it.version > 1 ? "" : `big text${trimmed(it) ? ", trim" : ""}, `}show file, set aside`;
  const open = fixOpen === it.key || (!it.sent && roomy() && fixOpen !== "shut:" + it.key);
  return `<details class="box fix" ${open ? "open" : ""}><summary title="${esc(what)}"><span class="long">${what}</span><span class="short">${it.sent ? "Fix big text…" : "More…"}</span></summary>${inside}</details>`;
}

function nextLine(it) {
  const missing = sc => S.categories.filter(c => !sc[c]);
  if (it.sent) {
    if (scoresOpen === it.key) return "Click a number to change a Finished score, then press <b>Done changing</b>.";
    if (where(it) === "posted") return `Nothing to do: it's posted on YouTube and TikTok.${hasNext(it) ? " <b>J</b> for the next one." : ""}`;
    const not = PLATFORMS.filter(([p]) => !it.posted[p]);
    const red = redCopy(it);
    if (red === "typetitle") return `Caption copied. Now the title: ${said(it) ? `<b>Use <span class="long">opening </span>words</b> or type one` : "type one"}, then <b>Copy title</b>.`;
    if (red === "title") return "Caption copied. Now <b>Copy title</b>, post it on YouTube by hand, then press <b>Mark posted: YouTube</b>.";
    if (red === "markyoutube") return "Copied. Post it on YouTube by hand, then press <b>Mark posted: YouTube</b>.";
    if (red === "marktiktok") return "Copied. Post it on TikTok by hand, then press <b>Mark posted: TikTok</b>.";
    const first = (postTitle(it) || "").trim() ? "<b>Copy caption</b> and <b>Copy title</b>" : `<b>Copy caption</b>; for the title, ${said(it) ? `<b>Use <span class="long">opening </span>words</b> or type one` : "type one"} and <b>Copy title</b>`;
    if (not.length === 2) return `${first}, post it on YouTube by hand, then press <b>Mark posted: YouTube</b>. TikTok after that.`;
    return not[0][0] === "youtube" ? `${first}, post it on YouTube by hand, then press <b>Mark posted: YouTube</b>.`
      : "<b>Copy for TikTok</b>, post it on TikTok by hand, then press <b>Mark posted: TikTok</b>.";
  }
  if (finishing === it.key) {
    const m = missing(it.finalScores);
    return m.length ? `Give the finished short its own scores (${m.length} to go), then press <b>Done: ready to post</b>.` : "Press <b>Done: ready to post</b> (Enter). It moves to step 2, Judged.";
  }
  if (it.pair) {
    const open = it.pair.find(p => p.label === side) || it.pair[0], other = it.pair.find(p => p !== open);
    const live = armed && armed.key === it.key && Date.now() < armed.until;
    if (it.pair.every(p => full(p.scores)) && live) return `<span class="long">Press Enter again within </span><span class="short">Enter within </span><b data-due="${new Date(armed.until).toISOString()}">${mmss(Math.max(0, Math.ceil((armed.until - Date.now()) / 1000)))}</b> <span class="long">to keep</span><span class="short">keeps</span> ${armed.label}, or click <b>${it.pair.find(p => p.label !== armed.label).label}<span class="long"> is better</span></b>.`;
    if (it.pair.every(p => full(p.scores))) { const k = keepOf(it), o = it.pair.find(p => p.label !== k).label; return isArmed(it, k) ? `Press Enter again within 5 seconds to keep ${k}, or click <b>${o} is better</b>.`
      : `Click <b>${k} is better</b> or <b>${o} is better</b> <span class="long">(or Enter twice keeps ${k}, ${keepWhy(it)})</span><span class="short">(or Enter twice keeps ${k})</span>.`; }
    if (!full(open.scores)) return full(other.scores) ? `Score ${open.label}: ${missing(open.scores).length} to go. Then pick the better one.`
      : `Score ${open.label}: ${missing(open.scores).length} to go. Then score ${other.label} (key ${other.label}), then pick.`;
    return `${open.label} is scored. Press <b>${other.label}</b> (key ${other.label}) and score it: ${missing(other.scores).length} to go.`;
  }
  if (it.changes) {
    const r = it.reedit, st = r ? r.status : "";
    if (st === "waiting" && due(r)) return `Nothing to do: it goes to T3 in <span data-due="${esc(r.due)}">${mmss(left(r.due))}</span>. <b>Undo</b> if you changed your mind${hasNext(it) ? "; <b>J</b> for the next short" : ""}.`;
    if (st === "waiting") return `Nothing to do until A and B come back.${hasNext(it) ? " <b>J</b> for the next short." : ""}`;
    if (r && r.stuck) return "Press <b>Send again</b>, or <b>Back to judging</b> to judge it yourself.";
    if (st === "sent" || st === "working") return `Nothing to do until A and B come back.${hasNext(it) ? " <b>J</b> for the next short." : ""}`;
    if (st === "not sent: T3 link missing") return "Press <b>Back to judging</b> to judge it again meanwhile. <b>Send again</b> works once an agent in T3 has put the link back.";
    if (st.startsWith("not sent") || st === "skipped" || st === "failed") return "Press <b>Send again</b>, or <b>Back to judging</b>.";
    return "Press <b>Back to judging</b>.";
  }
  const m = missing(it.scores);
  if (m.length) return `Score ${m.length === S.categories.length ? "the six rows" : m.map(shownAs).join(", ")} (keys 1–9, 0 = 10), write a note (N), then <b>Send for changes</b>. Happy with it as it is? <b>Finished…</b> (F).`;
  if (!(it.note || "").trim()) return "Write what to change (N), then <b>Send for changes</b> (Ctrl+Enter from the note). Or <b>Finished…</b> (F) if it's ready to post.";
  return `Press <b>Send for changes</b> (${inNote() ? "Ctrl+Enter" : "Enter"}). Or <b>Finished…</b> (F) if it's ready to post.`;
}
function updateNext() {
  const it = selected(), el = $("panel").querySelector(".next");
  if (it && el) el.innerHTML = `<b class="lead">Next:</b> ${nextLine(it)}`;
}
// What T3 changed, under each player.
function renderChanges(it) {
  const lists = it && it.pair ? it.pair.map(p => [p.label, changesList(p.info)]) : [null, null];
  ["chgA", "chgB"].forEach((id, i) => {
    const l = lists[i];
    put(id, l && l[1].length ? `<li class="h">What T3 changed in ${l[0]}</li>${l[1].map(c => `<li>${esc(c)}</li>`).join("")}` : "");
  });
}

function renderShort(force) {
  const it = selected();
  $("stage").hidden = $("panel").hidden = !it;
  renderBlank(it);
  const v = $("video"), vb = $("videoB");
  if (!it) {
    if (shownSrc) { v.removeAttribute("src"); v.load(); shownSrc = ""; }
    if (shownSrcB) { vb.removeAttribute("src"); vb.load(); shownSrcB = ""; }
    shownSig = "";
    return;
  }
  const pair = it.pair;
  const srcA = pair ? pair[0].file : it.file;
  if (srcA !== shownSrc) { v.src = srcA; shownSrc = srcA; $("bigplay").hidden = false; }
  if (pair && pair[1].file !== shownSrcB) { vb.src = pair[1].file; shownSrcB = pair[1].file; }
  if (!pair && shownSrcB) { vb.pause(); vb.removeAttribute("src"); vb.load(); shownSrcB = ""; }
  $("colB").hidden = !pair;
  renderChanges(it);
  $("stage").classList.toggle("pair", !!pair);
  const now = (target(it) || {}).which;
  [["tagA", 0, "playerA"], ["tagB", 1, "playerB"]].forEach(([id, i, box]) => {
    $(id).textContent = pair ? `${pair[i].label}${styleOf(pair[i]) ? " · " + styleOf(pair[i]) : ""}` : "";
    $(box).classList.toggle("on", !!pair && now === pair[i].label);
  });
  const busy = job(it.key);
  $("veil").textContent = busy ? `Remaking this short: ${busy.line}. This is still the old one.` : "";
  const sig = JSON.stringify([it.key, it.name, it.file, it.sent, it.posted, it.info, it.reedit, it.talk, it.pair && it.pair.map(p => [p.name, full(p.scores)]),
    it.changes, it.rounds.length, finishing === it.key, side, !!busy, where(it), scoresOpen === it.key, it.seconds, panelError, sure, fixOpen === it.key,
    it.sent ? redCopy(it) : ""]);  // the red moves on when a copy is done, back when its words change
  if (!force && sig === shownSig) return;
  const typing = !force && $("panel").contains(document.activeElement) && document.activeElement.matches("input,textarea")
    && $("panel").dataset.key === it.key;
  if (typing) return; // redraw once he leaves the box
  const same = $("panel").dataset.key === it.key;
  const box = same ? $("panel").querySelector('[data-field="newtitle"]') : null;
  const kept = box && box.value !== box.defaultValue ? box.value : "";  // only what he typed himself
  const saidOpen = same && $("panel").querySelector("details.said[open]");
  shownSig = sig;
  const info = it.info || {};
  const meta = [innerHeight < 640 ? gameShort(info.game) : info.game, day(info.date), info.clipped_by && info.clipped_by !== "inviserlive" && `clipped by ${info.clipped_by}`, innerHeight >= 640 && secs(it.seconds)].filter(Boolean).join(" · ");
  const at = place(it);
  const more = said(it) && (info.title || said(it).length > 60);
  const head = `<div class="head">
    <h2>${esc(nameOf(it) + numbered(it))}</h2>
    <div class="meta"><span class="place">${STEP[where(it)]}${at ? ` · ${at}` : ""}</span><span>${esc(meta || it.name)}</span>${
      it.sent ? `<span class="chip ov">Overall ${esc((it.finalScores.Overall || it.scores.Overall) ?? "–")}</span>` : ""}${
      more ? `<details class="said" ${saidOpen ? "open" : ""}><summary><span class="long">All that is said</span><span class="short">What's said</span></summary><p>“${esc(said(it))}”</p></details>` : ""}${
      !it.pair && it.version > 1 && changesList(info).length ? `<details class="said" ${roomy() ? "open" : ""}><summary><span class="long">What T3 changed</span><span class="short">Changes</span> (${changesList(info).length})</summary><ul class="changes">${changesList(info).map(c => `<li>${esc(c)}</li>`).join("")}</ul></details>` : ""}</div>
    <p class="next"><b class="lead">Next:</b> ${nextLine(it)}</p></div>`;
  const main = it.sent || it.changes ? "" : it.pair ? " · <kbd>⏎</kbd><kbd>⏎</kbd> keep" : finishing === it.key ? " · <kbd>⏎</kbd> done" : ` · <kbd>Ctrl</kbd><kbd>⏎</kbd> send<span class="long"> from the note</span>`;
  const keys = `<span class="hint keys"><span class="kall"><kbd>Space</kbd> play · <kbd>←</kbd><kbd>→</kbd> 3 s · <kbd>J</kbd><kbd>K</kbd> next, back${it.sent ? "" : `<span class="long"> · <kbd>Esc</kbd> leaves a box</span>`}${main}</span><span class="escnote">${noteTip(it)}</span></span>`;
  const scroll = same ? $("panel").scrollTop : 0;
  const todo = it.pair ? abBox(it) : finishing === it.key ? finishBox(it) : it.changes ? changesBox(it) : judgeBox(it);
  $("panel").innerHTML = head + (it.sent ? (scoresOpen === it.key ? finishedBox(it) : postBox(it) + finishedBox(it)) : todo) + `<div class="tail">${keys}${fixBox(it)}</div>`;
  $("panel").dataset.key = it.key;
  $("panel").querySelectorAll("textarea[data-field]").forEach(box => {
    const note = box.dataset.field === "note", t = target(it) || {};
    const d = drafts.get(slotOf(box.dataset.field, it.key, note ? t.which : "", note ? t.name || it.name : it.name));
    if (d) box.value = d.text;
  });
  // Unfolded by itself only where it fits: the judging never needs a scroll.
  const fold = $("panel").querySelector("details.fix[open]");
  if (fold && fixOpen !== it.key && $("panel").scrollHeight > $("panel").clientHeight) fold.open = false;
  const told = $("panel").querySelector("details.said[open]:not(:has(p))");
  if (told && $("panel").scrollHeight > $("panel").clientHeight) told.open = false;
  $("panel").scrollTop = scroll;
  const again = $("panel").querySelector('[data-field="newtitle"]');
  if (kept && again) { again.value = kept; again.form.querySelector("button").setAttribute("aria-disabled", "false"); }
}

function renderBlank(it) {
  let html = "";
  if (!it) {
    const waiting = S.items.filter(i => where(i) === "judged").length;
    const hidden = tab === "judged" && filter !== "all" && S.items.some(i => where(i) === "judged");
    const msg = hidden ? ["Nothing matches that filter", `<button class="btn" data-showall="1">Show all judged</button>`]
      : tab === "todo" && waiting ? ["All judged", `${waiting} ${waiting === 1 ? "short is" : "shorts are"} ready to post.<br><br><button class="btn primary" data-go="judged">Go to step 2: post them</button>`]
      : tab === "todo" ? ["Nothing waiting to be judged", "New shorts land here: paste a clip link above, drop a video on the window, or switch the watcher on."]
      : tab === "judged" ? ["Nothing waiting to be posted", "Shorts you have sent show up here, best first, ready to copy and post."]
      : ["Nothing posted yet", "A short moves here once it is ticked as posted on YouTube and on TikTok."];
    html = `<div><b>${msg[0]}</b>${msg[1]}</div>`;
  }
  put("blank", html);
}

function render(force) {
  if (!S) return;
  const items = list();
  if (!items.some(i => i.key === sel)) { sel = items.length ? items[0].key : null; cur = firstUnscored(selected()); }
  look(sel);
  renderTop(); renderStrip(); renderJobs(); renderList(); renderShort(force); renderActivity();
  const asked = (S.asks || [])[0];
  if (asked && asked.id !== shownAsk) {
    shownAsk = asked.id;
    const old = S.items.find(i => i.key === asked.key);
    if (old) { tab = where(old); filter = "all"; pick(old.key); render(true); }
  }
}

// Everything that changes something on disk goes through here, so a refresh can never put an older
// picture back over a click that is still being saved.
function save(fn) {
  writes++; writing++;
  const run = queue.then(fn).finally(() => { writing--; writes++; });
  queue = run.catch(() => {});
  return run;
}

async function refresh(force) {
  if (force === true) { await flush(); await queue; } else if (writing || pending.size) return;
  const before = writes;
  let next;
  try { next = await api().state(); } catch (e) { errorText = "The app stopped answering. Close the window and open Clips again."; renderStrip(); return; }
  if (writes !== before) return force === true ? refresh(true) : undefined;
  S = next;
  if (errorText.startsWith("The app stopped answering")) errorText = "";
  const fresh = knownKeys ? S.items.filter(i => !knownKeys.has(i.key)) : [];
  const pairs = new Set(S.items.filter(i => i.pair).map(i => i.key));
  const back = pairKeys ? S.items.filter(i => i.pair && !pairKeys.has(i.key)) : [];
  pairKeys = pairs;
  if (back.length) toast(`A and B are back for ${short(back[0])}.`, "Show them", () => { tab = "todo"; filter = "all"; render(true); pick(back[0].key); });
  knownKeys = new Set([...(knownKeys || []), ...S.items.map(i => i.key)]);
  render(force === true);
  if (fresh.length && fresh[0].fresh) {
    toast(`New short: ${cut(nameOf(fresh[0]), 40)}`, "Show it", () => { tab = where(fresh[0]); filter = "all"; render(true); pick(fresh[0].key); });
  }
}

// ---------------------------------------------------------------- saving what he types
// One box: its field, the short, A or B, and the version's own file (a newer version is another box).
const slotOf = (field, key, which, name) => [field, key, field === "note" ? which || "" : "", name || ""].join("|");
// Saves the box's newest text; done (true) only once the newest text is the saved one.
async function saveSlot(slot) {
  for (;;) {
    const d = drafts.get(slot);
    if (!d) return true;
    const ok = await save(d.call).then(r => !!r && r.ok !== false, () => false);
    if (drafts.get(slot) !== d) continue;  // newer text came meanwhile: save that one too
    if (ok) drafts.delete(slot); else d.failed = true;
    renderStrip();
    return ok;
  }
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

async function sendChanges(it) {
  if (!allScored(it)) { showMissing(it.scores); return; }
  await flush();
  const noteSlot = slotOf("note", it.key, "", it.name);  // the note T3 gets is the one he sees
  if (drafts.has(noteSlot) && !(await saveSlot(noteSlot))) return;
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
  if (!it.pair.every(p => full(p.scores))) { const p = it.pair.find(x => !full(x.scores)); side = p.label; renderShort(true); showMissing(p.scores); return; }
  await flush();
  const win = it.pair.find(p => p.label === label), noteSlot = slotOf("note", it.key, label, win.name);
  if (drafts.has(noteSlot) && !(await saveSlot(noteSlot))) { boxError(it, "judge", `The note on ${label} didn't save yet. Press Retry save, then pick.`); return; }
  const why = ($("panel").querySelector('[data-field="why"]') || {}).value || "";
  [["video", "shownSrc"], ["videoB", "shownSrcB"]].forEach(([id]) => { const v = $(id); v.pause(); v.removeAttribute("src"); v.load(); });
  shownSrc = shownSrcB = "";  // the other one moves to "other versions": the players let go of the files first
  const r = await save(() => api().pick(it.key, label, why));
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
  setTimeout(() => { if (armed && Date.now() >= armed.until) { armed = null; renderShort(true); } }, 5100);
}
function mainAction(it) {
  if (it.pair) {
    const open = it.pair.find(p => p.label === side) || it.pair[0];
    if (it.pair.every(p => full(p.scores))) {
      if (armed && armed.key === it.key && Date.now() < armed.until) { const label = armed.label; armed = null; pickSide(it, label); return; }
      arm(it, keepOf(it)); return;
    }
    if (!full(open.scores)) showMissing(open.scores);
    else { side = it.pair.find(p => !full(p.scores)).label; cur = firstUnscored(it); renderShort(true); }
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

const ACTS = {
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
  useWords: async it => {  // take the suggested opening words as the title
    const text = words(said(it), 70), slot = slotOf("postTitle", it.key, "", it.name), key = it.key, name = it.name;
    it.postTitle = text;
    drafts.set(slot, {key, field: "postTitle", which: "", text, call: () => api().set_post_title(key, name, text), what: "title", failed: !!(drafts.get(slot) || {}).failed});
    renderShort(true);
    await saveSlot(slot);
  },
  reveal: async it => { const r = await api().reveal(it.name); if (!r.ok) showError(`${r.error} It may have been moved or renamed.`, {act: "folder", label: "Open shorts folder"}); },
  both: async it => { for (const [p] of PLATFORMS) await tick(it, p, true); },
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
  } else if (b.dataset.side) { side = b.dataset.side; armed = null; cur = firstUnscored(it); renderShort(true); }
  else if (b.dataset.pick) {
    const label = b.dataset.pick;
    if (e.detail) { armed = null; pickSide(it, label); }
    else if (it.pair.every(p => full(p.scores))) {  // Enter or Space on the button: once more to keep it
      arm(it, label);
      const again = $("panel").querySelector(`[data-pick="${label}"]`); if (again) again.focus();
    }
    else pickSide(it, label);  // shows what is missing
  }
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
  drafts.set(slot, {key, field, which, text, call, what, failed: !!(drafts.get(slot) || {}).failed});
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
    if (r && r.ok === false) showError(r.error); else toast("Checking Twitch now");
    refresh();
  } else if (act === "folder") api().open_folder();
}
const showActivity = on => { $("activity").hidden = !on; $("activityBtn").setAttribute("aria-expanded", on); if (on) renderActivity(); };
$("activityBtn").onclick = e => { e.stopPropagation(); showActivity($("activity").hidden); };
$("activity").addEventListener("click", async e => {
  e.stopPropagation();
  const d = e.target.dataset;
  if (d.act) { headerAct(d.act); showActivity(false); }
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
[["playerA", "A"], ["playerB", "B"]].forEach(([id, label]) => $(id).addEventListener("pointerdown", () => {
  const it = selected();
  if (it && it.pair && side !== label) { side = label; armed = null; cur = firstUnscored(it); renderShort(true); }
}));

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
  if (e.key === "Escape") {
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
    e.preventDefault(); (it.pair && side === "B" ? $("videoB") : video).currentTime += e.key === "ArrowRight" ? 3 : -3;
  } else if (e.key === " " && !e.target.matches("button, video, summary")) {
    e.preventDefault(); const v = it.pair && side === "B" ? $("videoB") : video; if (v.paused) v.play(); else v.pause();
  } else if ((e.key === "a" || e.key === "A" || e.key === "b" || e.key === "B") && it.pair) {
    side = e.key.toUpperCase(); armed = null; cur = firstUnscored(it); renderShort(true);
  } else if (e.key === "Enter" && !e.target.matches("button, summary") && !it.sent && !it.changes) {
    e.preventDefault(); if (!e.repeat) mainAction(it);  // a held Enter is one press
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
