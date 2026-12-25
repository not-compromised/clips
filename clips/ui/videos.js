"use strict";
// Videos: the tab for videos made of whole streams (clips/videotab.py). One video at a time on the right: watch it,
// score it, choose its moments, copy what goes on YouTube. On the left the videos and the streams Twitch still has.
// Why it is built this way: decisions/2026-12-25-videos-of-a-streams-best-moments.md.

let V = null;              // the last answer from Python
let vSel = null;           // broadcast of the video on screen
let vSrc = "";             // what the player has
let vCur = 0;              // which score row the number keys fill
let vShown = "";           // the version on screen: another one starts at its first row without a score
let vSaved = null;         // the streams Twitch still has: {ok, streams} once asked
let vAsked = 0;            // when Twitch was last asked for them
let vAsking = false;
let vNewest = null;        // the newest video last seen, to say when another arrives
let vOpen = false;         // the moments left out are unfolded
const vTicks = new Map();  // "broadcast|version" -> the moments ticked, once changed
const vDrafts = new Map(); // "broadcast|file|box" -> text not saved yet, so it outlives a redraw and a failed save
const V_STREAMS_EVERY = 5 * 60000;

const vItem = () => V && V.items.find(i => i.key === vSel);
const vSlot = (it, box) => `${it.key}|${it.name}|${box}`;
const vMine = (it, box) => `data-key="${esc(it.key)}" data-name="${esc(it.name)}" data-slot="${esc(vSlot(it, box))}"`;  // whose words a box holds
const vText = (it, box) => vDrafts.get(vSlot(it, box)) ?? it[box];
const vLength = n => { const s = Math.round(n || 0); return s >= 3600 ? `${Math.floor(s / 3600)}:${String(Math.floor(s % 3600 / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}` : mmss(s); };
const vScored = it => V.rows.every(r => it.scores[r]);
const vJob = key => S.jobs.find(j => j.state === "running" && j.key === "video:" + key);
const vTickKey = it => `${it.key}|${it.version}`;
const vIn = it => new Set(it.moments.filter(m => m.in).map(m => m.start));
const vTicked = it => vTicks.get(vTickKey(it)) || vIn(it);
const vChanged = it => { const a = vIn(it), b = vTicked(it); return a.size !== b.size || [...a].some(x => !b.has(x)); };
const vTyping = id => { const a = document.activeElement; return !!a && $(id).contains(a) && a.matches("input:not([type=checkbox]), textarea"); };
const vPut = (id, html) => { if (!vTyping(id)) put(id, html); };  // never a redraw under his cursor

function videoNews() {
  const n = S.videos && S.videos.newest;
  put("nVideos", S.videos && S.videos.todo ? String(S.videos.todo) : "");
  if (vNewest !== null && n && n.name !== vNewest && tab !== "videos")
    toast(`New video: ${cut(n.title || n.name, 40)}`, "Show it", () => { tab = "videos"; vSel = n.key; render(true); });
  vNewest = n ? n.name : "";
}

async function renderVideos(force) {
  videoNews();
  document.body.classList.toggle("vid-on", tab === "videos");
  if (tab !== "videos") { const v = $("vVideo"); if (!v.paused) v.pause(); return; }
  if (!V) put("vBlank", `<p class="hint">Looking for your videos…</p>`);
  const before = writes;
  let next;
  try { next = await api().videos(); } catch (e) { return; }  // the next refresh asks again
  if (writes !== before || tab !== "videos") return;
  V = next;
  if (!V.items.some(i => i.key === vSel)) vSel = V.items.length ? V.items[0].key : null;
  drawVideos();
  if (!vAsking && (!vSaved || Date.now() - vAsked > V_STREAMS_EVERY)) askStreams();
}

async function askStreams() {
  vAsking = true; vAsked = Date.now();
  try { vSaved = await api().saved_streams(); } catch (e) { vSaved = {ok: false, error: "Couldn't ask Twitch for your saved streams. Try again in a moment."}; }
  vAsking = false;
  if (tab === "videos" && V) drawVideos();
}

function drawVideos() {
  const it = vItem();
  vAuto(); vJobs(); vList(); vStreams(); vFoot();
  $("vMain").hidden = !it;
  $("vBlank").hidden = !!it;
  const v = $("vVideo");
  if (!it) {
    if (vSrc) { v.removeAttribute("src"); v.load(); vSrc = ""; }
    put("vBlank", `<h2>No videos yet</h2><p>A video is one stream's best moments, up to 20 minutes long, with the quiet parts cut out and the sound evened. ${
      V.auto && !V.trial ? "The next one is made by itself after a stream." : ""} To make one now, pick a stream on the left.</p>`);
    return;
  }
  if (vTickKey(it) !== vShown) { vShown = vTickKey(it); vCur = Math.max(0, V.rows.findIndex(r => !it.scores[r])); }
  if (it.file !== vSrc) { v.src = it.file; vSrc = it.file; }
  if ((it.thumb || "") !== v.getAttribute("poster")) v.setAttribute("poster", it.thumb || "");  // it opens on black
  vHead(it); vMoments(it); vJudge(it); vPost(it);
}

function vAuto() {
  const off = !S.watcher.on;
  const line = V.trial ? "This is a trial folder, so nothing is made by itself here."
    : !V.auto ? "Off. Make one from a stream below when you want it."
    : off ? "The watcher is off, so no video is made by itself. Switch it on at the top."
    : "Half an hour after a stream of an hour or more. Never while you're live.";
  put("vAuto", `<div class="vauto"><button class="switch" data-v="auto" role="switch" aria-checked="${V.auto && !V.trial}" aria-label="Make a video after every stream" ${V.trial ? "disabled" : ""}></button>
    <div><b>Make one after every stream</b><span class="${V.auto && off && !V.trial ? "bad" : ""}">${esc(line)}</span></div></div>
    ${V.problem ? `<p class="bad">${esc(V.problem)}</p>` : ""}`);
}

function vJobs() {
  const cards = S.jobs.filter(j => (j.key || "").startsWith("video:") && jobShown(j)).reverse().map(jobCard);
  if (V.making && !vJob(V.making.video)) cards.unshift(`<div class="job running"><div class="top"><b>Video: ${esc(V.making.title)}</b><span class="nowrap">${esc(age(V.making.since))}</span></div><span>Being made in the background. It stops if you go live.</span></div>`);
  V.trouble.forEach(t => cards.push(`<div class="job failed"><span>${t.waits ? `A stream's video is waiting: ${esc(t.why)}` : "A stream's video didn't work by itself. Make it from the list below."}</span></div>`));
  put("vJobs", cards.join(""));
}

const vChips = it => [it.posted ? `<span class="chip ok">✓ YouTube</span>` : it.finished ? `<span class="chip">Ready to post</span>` : `<span class="chip new">To judge</span>`,
  it.scores.Overall ? `<span class="chip ov">Overall ${it.scores.Overall}</span>` : "", it.version > 1 ? `<span class="chip">version ${it.version}</span>` : "",
  it.info.fault ? `<span class="chip warn">Sound</span>` : "", vJob(it.key) ? `<span class="chip busy">New version…</span>` : ""].join("");

function vList() {
  put("vList", V.items.map(it => `<li><button class="item" data-v="pick" data-key="${esc(it.key)}" aria-current="${it.key === vSel}" title="${esc(it.info.title)}">
    <span class="vthumb" ${it.thumb ? `style="background-image:url('${esc(it.thumb)}')"` : ""}></span>
    <span class="about"><span class="t">${esc(it.info.title || it.name)}</span>
    <span class="under"><span class="m">${esc([day(it.info.date), vLength(it.seconds), it.info.game].filter(Boolean).join(" · "))}</span>${vChips(it)}</span></span></button></li>`).join(""));
}

function vStreams() {
  let body = `<p class="hint">Asking Twitch…</p>`;
  if (vSaved && !vSaved.ok) body = `<p class="bad">${esc(vSaved.error)}</p><button class="btn" data-v="ask">Ask again</button>`;
  else if (vSaved) {
    const rows = vSaved.streams.map(s => {
      const busy = !!vJob(s.video) || (V.making && V.making.video === s.video), here = V.items.some(i => i.key === s.video);
      const act = s.live ? `<span class="chip">Live now</span>` : busy ? `<span class="chip busy">Being made</span>`
        : here ? `<button class="btn" data-v="pick" data-key="${esc(s.video)}">Show</button>`
        : s.aside ? `<span class="chip">Set aside</span>`
        : `<button class="btn" data-v="make" data-video="${esc(s.video)}" data-title="${esc(s.title)}">Make video</button>`;
      return `<li><span class="about"><span class="t" title="${esc(s.title)}">${esc(s.title)}</span><span class="m">${esc([day(s.date), s.length, s.game].filter(Boolean).join(" · "))}</span></span>${act}</li>`;
    });
    body = rows.length ? `<ul class="vstreams">${rows.join("")}</ul>` : `<p class="hint">Twitch has none of your streams saved.</p>`;
  }
  put("vStreams", `<h3>Your saved streams</h3><p class="hint">Twitch keeps a stream for about two weeks.</p>${body}`);
}

function vFoot() {
  put("vFoot", `<button class="linkbtn" data-v="folder">Open the videos folder</button>${V.aside.length ? `<details ${$("vFoot").querySelector("details[open]") ? "open" : ""}><summary>${V.aside.length} set aside: bring back</summary>${
    V.aside.map(a => `<button class="linkbtn" data-v="restore" data-name="${esc(a.name)}">Bring back ${esc(cut(a.title || a.name, 40))} (${esc(day(a.date))})</button>`).join("")}</details>` : ""}`);
}

function vHead(it) {
  const sound = it.info.fault ? `<p class="bad"><b>The sound needs a look:</b> ${esc(it.info.fault)}</p>`
    : it.info.sound ? `<p class="hint" title="${esc(it.info.sound)}">✓ Sound checked from start to end: no part too loud or too quiet.</p>` : "";
  put("vHead", `<div class="vhead"><h2>${esc(it.info.title || it.name)}</h2>
    <p class="hint">${esc([it.info.game, it.info.date && `streamed ${day(it.info.date)}`, `${vLength(it.seconds)} from a stream of ${it.info.stream}`, it.version > 1 && `version ${it.version}`, `${(it.size / 1e9).toFixed(1)} GB`].filter(Boolean).join(" · "))}</p>
    ${sound}${it.info.left_out ? `<p class="hint">Left out: ${esc(it.info.left_out)}</p>` : ""}
    <div class="row"><button class="btn" data-v="reveal">Show the file</button><button class="btn quiet" data-v="aside">Set aside</button></div></div>`);
}

function vMoments(it) {
  if (!it.moments.length) { put("vMoments", ""); return; }
  const ticks = vTicked(it), changed = vChanged(it), busy = !!vJob(it.key);
  const row = m => `<li class="${m.in ? "" : "out"}"><label><input type="checkbox" data-v="tick" data-start="${m.start}" ${ticks.has(m.start) ? "checked" : ""} ${busy ? "disabled" : ""} aria-label="Keep the moment at ${esc(m.stream)} of the stream"></label>
    ${m.at == null ? `<span class="at none">not in it</span>` : `<button class="btn at" data-v="seek" data-at="${m.at}" title="Play from here">▶ ${mmss(Math.floor(m.at))}</button>`}
    <span class="grow">${Math.round(m.seconds)} s · ${m.clips ? `${m.clips} clip${m.clips === 1 ? "" : "s"} made of it` : "raised voices, nobody clipped it"}</span>
    <a href="https://www.twitch.tv/videos/${encodeURIComponent(it.key)}?t=${Math.floor(m.start)}s" target="_blank" rel="noopener" title="See it in the stream on Twitch">${esc(m.stream)} on Twitch</a></li>`;
  const kept = it.moments.filter(m => m.in), out = it.moments.filter(m => !m.in);
  const total = it.moments.filter(m => ticks.has(m.start)).reduce((n, m) => n + m.seconds, 0);
  put("vMoments", `<div class="box"><h3>Its moments</h3><p class="hint">Untick one you don't want, or tick one that was left out. Then make the video again.</p>
    <ul class="vmoments">${kept.map(row).join("")}</ul>
    ${out.length ? `<details ${vOpen ? "open" : ""}><summary>${plural(out.length, "moment")} left out</summary><ul class="vmoments">${out.map(row).join("")}</ul></details>` : ""}
    <div class="row vremake"><span class="hint grow">${plural(ticks.size, "moment")}, about ${vLength(total)}</span>${changed ? `<button class="btn quiet" data-v="untick">Undo</button>` : ""}
    <button class="btn ${changed && ticks.size ? "primary" : ""}" data-v="remake" ${busy || !changed || !ticks.size ? "disabled" : ""}>${busy ? "Being made…" : `Make version ${it.version + 1}`}</button></div></div>`);
}

function vRows(it) {
  return V.rows.map((r, i) => {
    const v = it.scores[r] || 0;
    return `<div class="score ${r === "Overall" ? "overall" : ""} ${i === vCur && !it.finished ? "cur" : ""}"><span class="lab">${r}</span><div class="dots">${Array.from({length: 10}, (_, k) => k + 1).map(n =>
      `<button type="button" tabindex="-1" class="${n === v ? "sel" : n < v ? "lit" : ""}" data-v="score" data-row="${r}" data-n="${n}" aria-pressed="${n === v}" aria-label="${r} ${n}">${n}</button>`).join("")}</div></div>`;
  }).join("");
}

function vJudge(it) {
  if (it.finished) {
    vPut("vJudge", `<div class="box"><h3>Judged</h3><div class="sum">${V.rows.map(r => `<span class="${r === "Overall" ? "overall" : ""}">${r} <b>${it.scores[r] ?? "–"}</b></span>`).join("")}</div>
      ${it.note ? `<p class="vnote">${esc(it.note)}</p>` : ""}<div class="row"><button class="btn quiet" data-v="unfinish">Back to judging</button></div></div>`);
    return;
  }
  const left = V.rows.filter(r => !it.scores[r]);
  vPut("vJudge", `<div class="box"><h3>Judge it<span class="keytip">keys 1–9, 0 = 10</span></h3><div class="scores">${vRows(it)}</div>
    <textarea class="note" data-box="note" ${vMine(it, "note")} rows="3" placeholder="What works, what doesn't (optional)" aria-label="Note on this video">${esc(vText(it, "note"))}</textarea>
    <button class="btn wide ${left.length ? "" : "primary"}" data-v="finish" aria-disabled="${!!left.length}">${left.length ? `Finished · still to score: ${left.join(", ")}` : "Finished: ready to post"}</button></div>`);
}

function vPost(it) {
  if (!it.finished) { vPut("vPost", ""); return; }
  vPut("vPost", `<div class="box"><h3>For YouTube</h3>
    <label class="flabel" for="vTitle">Title <span id="vCount">${vText(it, "title").length} of 100</span></label>
    <div class="row field"><input class="grow" id="vTitle" data-box="title" ${vMine(it, "title")} maxlength="100" value="${esc(vText(it, "title"))}"><button class="btn" data-v="copy" data-box="title">Copy</button></div>
    <label class="flabel" for="vText">Description</label>
    <textarea id="vText" data-box="text" ${vMine(it, "text")} rows="6">${esc(vText(it, "text"))}</textarea>
    <div class="row"><button class="btn" data-v="copy" data-box="text">Copy description</button></div>
    <p class="hint">Nothing is uploaded from here. Put the file on YouTube yourself, then tick it.</p>
    <button class="btn wide ${it.posted ? "done" : ""}" data-v="posted" aria-pressed="${!!it.posted}">${it.posted ? `✓ On YouTube since ${esc(day(it.posted))}` : "I posted it on YouTube"}</button></div>`);
}

async function vSave(it, call, change) {
  change();
  drawVideos();
  const r = await save(call).catch(() => null);
  if (!r || !r.ok) showError((r && r.error) || "That didn't save. Try once more.");
  await refresh(true);
  return !!r && r.ok;
}
function vScore(it, row, n) {
  const now = it.scores[row] === n ? null : n;
  const next = V.rows.findIndex((r, i) => i > V.rows.indexOf(row) && !it.scores[r]);
  vCur = now && next >= 0 ? next : V.rows.indexOf(row);
  return vSave(it, () => api().video_score(it.key, it.name, row, now), () => { if (now) it.scores[row] = now; else delete it.scores[row]; });
}
function vStop() {  // the player lets go of the file, so it can be moved
  const v = $("vVideo"); v.pause(); v.removeAttribute("src"); v.load(); vSrc = "";
}

const V_ACTS = {
  auto: async () => { const r = await save(() => api().video_auto(!V.auto)); showError(r.ok ? "" : r.error); refresh(true); },
  ask: () => { vSaved = null; vAsked = 0; drawVideos(); askStreams(); },
  folder: async () => { const r = await api().video_reveal(null); if (!r.ok) showError(r.error); },
  pick: async d => { await flush(); vSel = d.key; vCur = 0; vOpen = false; document.activeElement.blur(); drawVideos(); $("vMain").scrollTop = 0; },
  make: async (d, b) => { b.disabled = true; const r = await api().make_video(d.video, d.title); b.disabled = r.ok; showError(r.ok ? "" : r.error); await refresh(true); },
  restore: async d => { const r = await save(() => api().video_restore(d.name)); showError(r.ok ? "" : r.error); refresh(true); },
  reveal: async (d, b, it) => { const r = await api().video_reveal(it.name); if (!r.ok) showError(r.error); },
  aside: async (d, b, it) => {
    await flush(); vStop();
    const r = await save(() => api().video_aside(it.key, it.name));
    showError(r.ok ? "" : r.error);
    if (r.ok) toast("Set aside. Nothing was deleted.", "Undo", async () => { const back = await save(() => api().video_restore(r.name)); if (!back.ok) showError(back.error); vSel = it.key; refresh(true); });
    refresh(true);
  },
  seek: d => { const v = $("vVideo"); v.currentTime = +d.at; v.play(); v.scrollIntoView({block: "nearest"}); },
  untick: (d, b, it) => { vTicks.delete(vTickKey(it)); drawVideos(); },
  remake: async (d, b, it) => {
    b.disabled = true;
    await flush();
    const r = await api().remake_video(it.key, it.name, [...vTicked(it)]);
    showError(r.ok ? "" : r.error);
    if (r.ok) toast(`Making version ${it.version + 1}. This one stays until it's done.`);
    refresh(true);
  },
  score: (d, b, it) => vScore(it, d.row, +d.n),
  finish: async (d, b, it) => {
    if (!vScored(it)) { vCur = V.rows.findIndex(r => !it.scores[r]); drawVideos(); return; }
    await flush();
    vSave(it, () => api().video_finish(it.key, it.name, true), () => { it.finished = true; });
  },
  unfinish: async (d, b, it) => { await flush(); vSave(it, () => api().video_finish(it.key, it.name, false), () => { it.finished = false; }); },
  posted: async (d, b, it) => { await flush(); const on = !it.posted; vSave(it, () => api().video_posted(it.key, it.name, on), () => { it.posted = on ? new Date().toISOString() : null; }); },
  copy: async (d, b, it) => {
    const text = vText(it, d.box);
    await flush();
    const r = await api().copy(text);
    if (r.ok) toast(d.box === "title" ? "Title copied." : "Description copied."); else showError(r.error);
  },
};

$("vids").addEventListener("click", e => {
  const b = e.target.closest("[data-v]");
  if (!b || b.disabled || b.dataset.v === "tick") return;
  if (e.detail && b.matches("button")) b.blur();
  V_ACTS[b.dataset.v](b.dataset, b, vItem());
});
$("vJobs").addEventListener("click", jobClick);
$("vids").addEventListener("change", e => {
  const it = vItem();
  if (!it || e.target.dataset.v !== "tick") return;
  const ticks = new Set(vTicked(it)), at = +e.target.dataset.start;
  if (e.target.checked) ticks.add(at); else ticks.delete(at);
  vTicks.set(vTickKey(it), ticks);
  drawVideos();
  const back = $("vMoments").querySelector(`[data-start="${at}"]`); if (back) back.focus();
});
$("vMoments").addEventListener("toggle", e => { if (e.target.matches("details")) vOpen = e.target.open; }, true);
$("vids").addEventListener("input", e => {
  // The box says whose words these are: a new version can land while he types about the one before it.
  const {box, slot, key, name} = e.target.dataset, text = e.target.value;
  if (!box) return;
  vDrafts.set(slot, text);
  if (box === "title") $("vCount").textContent = `${text.length} of 100`;
  later("video|" + slot, async () => {
    const r = await save(() => box === "note" ? api().video_note(key, name, text) : api().video_text(key, name, box, text)).catch(() => null);
    if (r && r.ok) {
      if (vDrafts.get(slot) === text) vDrafts.delete(slot);
      const now = V.items.find(i => i.key === key && i.name === name); if (now) now[box] = text;
    } else if (r && r.gone) {
      vDrafts.delete(slot);
      orphans = orphans.filter(o => o.slot !== slot);  // each pause while typing tries again: only the newest words
      orphans.push({slot, key, name, text, field: box, what: box === "note" ? "note" : box === "title" ? "title" : "description", orphan: true});
      keepDrafts(); renderStrip();
    } else showError((r && r.error) || "What you typed didn't save. It is still in the box: change a letter to try again.");
  });
});
$("vids").addEventListener("focusout", e => {  // done typing about a version that has a newer one: show that one
  const slot = e.target.dataset.slot, it = vItem();
  if (slot && it && slot !== vSlot(it, e.target.dataset.box)) setTimeout(drawVideos);
});
document.addEventListener("keydown", e => {
  const it = tab === "videos" && vItem();
  if (!it || it.finished || e.ctrlKey || e.altKey || e.metaKey || $("cuts")?.open || $("mystyle")?.open || $("maker")?.open || e.target.matches("input, textarea, select")) return;
  if (/^[0-9]$/.test(e.key)) { e.preventDefault(); if (!e.repeat) vScore(it, V.rows[vCur], e.key === "0" ? 10 : +e.key); }
  else if ((e.key === "ArrowUp" || e.key === "ArrowDown") && !e.target.matches("video")) { e.preventDefault(); vCur = (vCur + (e.key === "ArrowDown" ? 1 : V.rows.length - 1)) % V.rows.length; drawVideos(); }
});
