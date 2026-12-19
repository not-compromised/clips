"use strict";
// What's working: the fourth tab. From the judging the app already keeps (clips/insights.py works out every
// number), whether the shorts are getting better and what to change next. Nothing here changes a short.
// Why it is built this way: decisions/2026-12-18-whats-working-page.md.

let W = null;              // the last numbers from Python
let wwRow = "Overall";     // the row the line chart shows
let wwGame = "";           // the game What wins shows; "" is all games
let wwAsked = 0;           // when the numbers were last asked for
let wwSig = "";            // what is drawn, so a refresh with nothing new leaves the page (and a readout) alone
const WW_EVERY = 15000;    // while the tab is open, ask again this often
const WW_ROWS = ["Overall", "Moment", "Hook", "Framing", "Captions", "Title"];

const f1 = v => v == null ? "–" : (+v).toFixed(1);
const plural = (n, one, many) => `${n} ${n === 1 ? one : (many || one + "s")}`;
const WORDS = ["no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"];
const inWords = n => WORDS[n] || String(n);
const listing = a => a.length < 2 ? a.join("") : a.slice(0, -1).join(", ") + " and " + a[a.length - 1];
const cssv = n => getComputedStyle($("ww")).getPropertyValue(n).trim();
const lower = r => shownAs(r).toLowerCase();
const span = weeks => !weeks || !weeks.length ? "" : weeks.length === 1 ? `the week of ${wkLabel(weeks[0])}` : `the weeks of ${wkLabel(weeks[0])} and ${wkLabel(weeks[weeks.length - 1])}`;
const wkLabel = w => { const d = new Date(w + "T12:00:00"); return d.toLocaleDateString("en-US", {month: "short", day: "numeric"}); };

async function renderWW(force) {
  document.body.classList.toggle("ww-on", tab === "ww");
  if (tab !== "ww") return;
  if (!W) put("ww", `<div class="page"><p class="loading">Working it out…</p></div>`);
  if (!force && W && Date.now() - wwAsked < WW_EVERY) return;
  wwAsked = Date.now();
  let next;
  try { next = await api().whats_working(); } catch (e) { put("ww", `<div class="page"><p class="empty">Couldn't work this out just now. It tries again in a moment.</p></div>`); wwAsked = 0; return; }
  if (tab !== "ww") return;
  const sig = JSON.stringify(next);
  if (sig === wwSig && !force) return;
  W = next; wwSig = sig;
  drawWW();
}

function drawWW() {
  const keep = $("ww").scrollTop;
  $("ww").innerHTML = `<div class="page">${wwAnswer()}${wwBetter()}${wwWork()}${wwWins()}${wwAsks()}${wwGames()}${wwWhereNow()}${wwLater()}${wwMethod()}</div>`;
  $("ww").dataset.html = "";
  wwLineChart(); wwWorkChart();
  $("ww").scrollTop = keep;
}

// ---------------------------------------------------------------- 1. the answer
function wwVerdict() {
  return {better: "Your first cuts are getting better", slipping: "Your first cuts are slipping", steady: "Your first cuts are holding steady"}[W.trend];
}
function wwAnswer() {
  const weak = W.weakest;
  const meta = W.judged ? `Since the week of ${W.since}: ${plural(W.judged, "first cut")} judged, ${W.made} made` : `${plural(W.made, "short")} made, none judged yet`;
  let h, more = "";
  if (!W.judged) {
    h = "Nothing to go on yet.";
    more = "Score a few first cuts in To judge, and this page shows whether the shorts are getting better and what to change next.";
  } else if (!W.trend) {
    h = `Too early to say whether your first cuts are getting better: ${plural(W.judged, "first cut")} judged so far${W.weeks > 1 ? `, over ${inWords(W.weeks)} weeks` : ""}.`;
    if (weak) h += ` ${shownAs(weak[0])} is the weakest row so far, at ${f1(weak[1])}.`;
    more = `It can tell once two different weeks each have ${W.minShorts} judged first cuts.`;
  } else {
    const t = W.then.first.Overall, n = W.now.first.Overall;
    const weeks = Math.round((new Date(W.now.weeks[W.now.weeks.length - 1]) - new Date(W.then.weeks[0])) / 6048e5) + 1;
    h = `${wwVerdict()}: Overall went from ${f1(t)} to ${f1(n)} in ${inWords(weeks)} weeks.`;
    if (weak) h += ` ${shownAs(weak[0])} is the weakest row now, at ${f1(weak[1])}.`;
  }
  const bits = [];
  if (W.now.gap != null) bits.push(`Re-edits now add <b>${f1(W.now.gap)}</b> points before you press Finished${W.then.gap != null && W.then.gap !== W.now.gap ? `, ${W.now.gap < W.then.gap ? "down" : "up"} from ${f1(W.then.gap)}` : ""}.`);
  if (W.work.now) bits.push(`<b>${W.work.now.zero} of the last ${W.work.now.done}</b> finished shorts needed no re-edit at all.`);
  else if (W.work.done) bits.push(`<b>${W.work.zero} of ${W.work.done}</b> finished ${W.work.done === 1 ? "short" : "shorts"} so far needed no re-edit at all.`);
  if (bits.length) more = (more ? more + " " : "") + bits.join(" ");
  const ask = weak && W.weakAsk && W.weakAsk.listed ? `<div class="row"><button class="btn" data-ww-go="ask-${esc(W.weakAsk.key)}">See what you asked for on ${lower(weak[0])}</button></div>` : "";
  return `<section class="answer" aria-labelledby="ww-ans"><div class="meta">${esc(meta)}</div><h2 id="ww-ans">${esc(h)}</h2>${more ? `<p class="more">${more}</p>` : ""}${ask}</section>`;
}

// ---------------------------------------------------------------- 2. getting better
function wwBetter() {
  const now = W.now, then = W.then, weak = W.weakest;
  let body;
  if (W.chartWeeks >= 2) {
    body = `<div class="wwpicks" role="group" aria-label="Which row">${WW_ROWS.map(r => `<button class="pick" data-ww-row="${r}" aria-pressed="${r === wwRow}">${shownAs(r)}</button>`).join("")}</div>
      <div class="legend" aria-hidden="true"><span><i style="background:var(--s-first)"></i>First cut</span><span><i style="background:var(--s-fin)"></i>Finished</span><span><i class="band" style="background:var(--s-fin)"></i>What re-edits add</span></div>
      <div class="chart" id="wwLine"></div>`;
  } else {
    const so = W.weekly.filter(w => w.nFirst).map(w => `the week of ${w.label}: ${w.nFirst}`);
    body = `<p class="empty"><b>No chart yet.</b> It starts once two weeks each have ${W.minShorts} judged first cuts, so one short can't look like a trend.${so.length ? ` Judged so far: ${esc(so.join("; "))}.` : ""}</p>`;
  }
  let table = "";
  if (now.first) {
    const both = !!then.first;
    const rows = WW_ROWS.map(row => {
      const d = both ? Math.round((now.first[row] - then.first[row]) * 10) / 10 : null;
      const why = row === "Moment" ? `<span class="why">The clip itself: edits barely move it</span>` : "";
      const mark = weak && row === weak[0] ? `<span class="mark">weakest</span>` : "";
      const add = now.gaps ? now.gaps[row] : null;
      return `<tr class="${W.chartWeeks >= 2 ? "choose" : ""}${row === wwRow && W.chartWeeks >= 2 ? " on" : ""}" ${W.chartWeeks >= 2 ? `data-ww-row="${row}" tabindex="0"` : ""}><td>${shownAs(row)}${mark}${why}</td>
        ${both ? `<td>${f1(then.first[row])}</td>` : ""}<td>${f1(now.first[row])}${both ? ` <span class="flat">(${d > 0 ? "+" : ""}${f1(d)})</span>` : ""}</td>
        <td class="hide-sm">${now.fin ? f1(now.fin[row]) : "–"}</td><td>${add == null ? "–" : (add > 0 ? "+" : "") + f1(add)}</td></tr>`;
    }).join("");
    table = `<table class="t" aria-label="Every row${both ? ", then against now" : ""}"><thead><tr><th>Row</th>${both ? "<th>First cut<br>then</th><th>First cut<br>now</th>" : "<th>First cut<br>so far</th>"}<th class="hide-sm">Finished<br>${both ? "now" : "so far"}</th><th>Re-edits<br>add</th></tr></thead><tbody>${rows}</tbody></table>
      <p class="sub">${both ? `Then is ${span(then.weeks)}, now ${span(now.weeks)}.` : `From ${span(now.weeks)}.`} Re-edits add: Finished against First cut on the same shorts, once ${W.minShorts} of them are finished.${W.chartWeeks >= 2 ? " Tap a row to see it in the chart." : ""}</p>`;
  }
  let todo = "";
  if (W.trend && weak && then.first) {
    const a = then.first[weak[0]], b = now.first[weak[0]], d = b - a;
    const moved = Math.abs(d) < .5 ? "barely moved" : d > 0 ? "climbed" : "dropped";
    const climbers = WW_ROWS.filter(r => !["Overall", "Moment", weak[0]].includes(r) && now.first[r] - then.first[r] >= 1).map(shownAs);
    const asked = W.weakAsk && W.weakAsk.of ? ` ${W.weakAsk.notes} of the ${plural(W.weakAsk.of, "re-edit")} you sent asked about ${lower(weak[0])}.` : "";
    todo = `<div class="todo"><p>${esc(shownAs(weak[0]))} ${moved}: ${f1(a)} to ${f1(b)}${climbers.length ? `, while ${esc(listing(climbers))} ${climbers.length === 1 ? "climbed" : "each climbed"} more than a point` : ""}.${asked}</p>${W.weakAsk && W.weakAsk.listed ? `<button class="btn" data-ww-go="ask-${esc(W.weakAsk.key)}">See those notes</button>` : ""}</div>`;
  }
  return `<section class="sect" aria-labelledby="ww-better"><h3 id="ww-better">Is the program getting better?</h3>
    <p class="tip">First cut is the score you gave what the program made by itself. Finished is the score you gave when you pressed Finished, after any re-edits. The space between them is the work re-edits still do.</p>
    ${body}${table}${todo}</section>`;
}

// A readout for each week: by pointer, by tap (it stays until a tap elsewhere), and by the arrow keys.
function wwReadouts(host, count, text, at) {
  const svg = host.querySelector("svg"), tip = host.querySelector(".ctip"), xh = host.querySelector(".xh");
  let i = -1;
  const show = n => {
    i = Math.max(0, Math.min(count - 1, n));
    tip.innerHTML = text(i); tip.hidden = false;
    const px = at(i) * host.clientWidth / svg.viewBox.baseVal.width, tw = tip.offsetWidth;
    tip.style.left = Math.max(0, Math.min(host.clientWidth - tw, px + (px + 16 + tw > host.clientWidth ? -tw - 16 : 16))) + "px";
    tip.style.top = "6px";
    if (xh) { xh.setAttribute("x1", at(i)); xh.setAttribute("x2", at(i)); xh.setAttribute("visibility", "visible"); }
    svg.setAttribute("aria-description", tip.textContent.replace(/\s+/g, " ").trim());
  };
  const hide = () => { tip.hidden = true; i = -1; if (xh) xh.setAttribute("visibility", "hidden"); };
  svg.querySelectorAll("rect[data-i]").forEach(r => {
    r.addEventListener("pointerenter", e => { if (e.pointerType === "mouse") show(+r.dataset.i); });
    r.addEventListener("pointerdown", () => show(+r.dataset.i));
  });
  svg.addEventListener("pointerleave", e => { if (e.pointerType === "mouse") hide(); });
  svg.addEventListener("blur", hide);
  svg.addEventListener("focus", () => { if (i < 0) show(count - 1); });
  svg.addEventListener("keydown", e => {
    const step = {ArrowRight: 1, ArrowLeft: -1, Home: -count, End: count}[e.key];
    if (e.key === "Escape") { hide(); return; }
    if (step == null) return;
    e.preventDefault(); e.stopPropagation(); show((i < 0 ? count - 1 : i) + step);
  });
  wwHiders.set(host.id, e => { if (!svg.contains(e.target)) hide(); });
}
const wwHiders = new Map();  // one per chart: a tap anywhere else puts its readout away
document.addEventListener("pointerdown", e => wwHiders.forEach(f => f(e)), true);

function wwLineChart() {
  const host = $("wwLine");
  if (!host) return;
  const data = W.weekly, n = data.length, min = W.minShorts;
  const width = Math.max(260, host.clientWidth), H = 230, m = {l: 24, r: 36, t: 14, b: 30};
  const bw = (width - m.l - m.r) / n, x = i => m.l + bw * (i + .5), y = v => m.t + (10 - v) / 9 * (H - m.t - m.b);
  const c = {first: cssv("--s-first"), fin: cssv("--s-fin"), grid: cssv("--grid"), muted: cssv("--muted"), text: cssv("--text"), panel: cssv("--panel"), line: cssv("--line2")};
  const val = (d, k) => (k === "first" ? d.nFirst : d.nFin) >= min && d[k] ? d[k][wwRow] : null;
  let s = `<svg viewBox="0 0 ${width} ${H}" height="${H}" role="img" tabindex="0" aria-label="${esc(shownAs(wwRow))}: First cut and Finished by week. Use the arrow keys to read each week.">`;
  for (const v of [2, 4, 6, 8, 10]) s += `<line x1="${m.l}" x2="${width - m.r + 6}" y1="${y(v)}" y2="${y(v)}" stroke="${c.grid}"/><text x="${m.l - 8}" y="${y(v) + 4}" text-anchor="end" font-size="11" fill="${c.muted}">${v}</text>`;
  s += `<line x1="${m.l}" x2="${width - m.r + 6}" y1="${y(1)}" y2="${y(1)}" stroke="${c.line}"/>`;
  const every = Math.ceil(n / Math.max(1, Math.floor((width - m.l - m.r) / 56)));  // labels that fit
  data.forEach((d, i) => { if ((n - 1 - i) % every === 0) s += `<text x="${x(i)}" y="${H - 10}" text-anchor="middle" font-size="11" fill="${c.muted}">${d.label}${d.current ? "*" : ""}</text>`; });
  const both = data.map((d, i) => ({i, a: val(d, "first"), b: val(d, "fin")})).filter(p => p.a != null && p.b != null);
  // The band only across weeks next to each other, so a gap week is not drawn over.
  for (let k = 1; k < both.length; k++) {
    const p = both[k - 1], q = both[k];
    if (q.i !== p.i + 1) continue;
    s += `<polygon points="${x(p.i)},${y(p.b)} ${x(q.i)},${y(q.b)} ${x(q.i)},${y(q.a)} ${x(p.i)},${y(p.a)}" fill="${c.fin}" opacity=".14"/>`;
  }
  const line = (k, color) => {
    const pts = data.map((d, i) => ({i, v: val(d, k), current: d.current})).filter(p => p.v != null);
    let out = "";
    for (let j = 1; j < pts.length; j++) {
      const p = pts[j - 1], q = pts[j], dashed = q.current || q.i !== p.i + 1;
      const len = Math.ceil(Math.hypot(x(q.i) - x(p.i), y(q.v) - y(p.v)));
      out += `<path ${dashed ? "" : `class="draw" style="--len:${len}"`} d="M${x(p.i)},${y(p.v)}L${x(q.i)},${y(q.v)}" fill="none" stroke="${color}" stroke-width="2" stroke-linecap="round" ${dashed ? 'stroke-dasharray="3 4"' : ""}/>`;
    }
    pts.forEach(p => out += p.current
      ? `<circle cx="${x(p.i)}" cy="${y(p.v)}" r="4" fill="${c.panel}" stroke="${color}" stroke-width="2"/>`
      : `<circle cx="${x(p.i)}" cy="${y(p.v)}" r="4" fill="${color}" stroke="${c.panel}" stroke-width="2"/>`);
    return {out, last: pts[pts.length - 1]};
  };
  const lf = line("first", c.first), ln = line("fin", c.fin);
  s += lf.out + ln.out;
  // The latest values at the end of each line, pushed apart when they would touch.
  if (lf.last || ln.last) {
    let yf = ln.last ? y(ln.last.v) : null, yc = lf.last ? y(lf.last.v) : null;
    if (yf != null && yc != null && Math.abs(yf - yc) < 14) { const mid = (yf + yc) / 2, up = ln.last.v >= lf.last.v; yf = mid + (up ? -7 : 7); yc = mid + (up ? 7 : -7); }
    if (ln.last) s += `<text x="${x(ln.last.i) + 9}" y="${yf + 4}" font-size="12" font-weight="600" fill="${c.text}">${f1(ln.last.v)}</text>`;
    if (lf.last) s += `<text x="${x(lf.last.i) + 9}" y="${yc + 4}" font-size="12" font-weight="600" fill="${c.text}">${f1(lf.last.v)}</text>`;
  }
  s += `<line class="xh" x1="0" x2="0" y1="${m.t}" y2="${y(1)}" stroke="${c.line}" visibility="hidden"/>`;
  data.forEach((d, i) => s += `<rect data-i="${i}" x="${m.l + bw * i}" y="0" width="${bw}" height="${H}" fill="transparent"/>`);
  const cur = data[n - 1];
  const thin = data.some(d => d.nFirst && d.nFirst < min);
  s += `</svg><div class="ctip" hidden></div><p class="sub" style="margin-top:4px">${cur.current ? `* This week isn't over: ${plural(cur.nFirst, "first cut")} judged and ${cur.nFin} finished so far${cur.nFirst >= min ? ", shown dashed" : ""}. ` : ""}${thin ? `A week with fewer than ${min} shorts has no point of its own.` : ""}</p>`;
  host.innerHTML = s;
  const avg = (d, k, color, name) => {
    const count = k === "first" ? d.nFirst : d.nFin, v = val(d, k);
    return `<div><span class="k" style="background:${color}"></span>${name} ${v != null ? f1(v) : count ? "too few" : "–"} <span class="m">(${plural(count, "short")})</span></div>`;
  };
  wwReadouts(host, n, i => {
    const d = data[i], a = val(d, "first"), b = val(d, "fin");
    return `<b>Clips from the week of ${d.label}${d.current ? " (not over)" : ""}</b>${avg(d, "fin", c.fin, "Finished")}${avg(d, "first", c.first, "First cut")}${a != null && b != null ? `<div class="m">Re-edits added ${f1(b - a)}</div>` : ""}`;
  }, x);
}

// ---------------------------------------------------------------- 3. how much work
function wwWork() {
  const wk = W.work;
  let lead;
  if (!wk.done) lead = `<p class="empty"><b>No short is finished yet.</b> Once you press Finished on some, this shows how many needed no re-edit, one, or more.</p>`;
  else if (wk.now && wk.then) lead = `<p class="big"><b>${wk.now.zero} of ${wk.now.done}</b> finished shorts from ${span(W.now.weeks)} were finished on the first cut. From ${span(W.then.weeks)} it was <b>${wk.then.zero} of ${wk.then.done}</b>.</p>`;
  else lead = `<p class="big"><b>${wk.zero} of ${wk.done}</b> finished ${wk.done === 1 ? "short was" : "shorts were"} finished on the first cut, ${wk.one} after one re-edit and ${wk.more} after two or more.</p>`;
  const open = W.weekly.slice(-2).reduce((a, w) => a + w.open, 0);
  const chart = wk.done && W.weekly.length ? `<div class="legend" aria-hidden="true"><span><i class="sq" style="background:var(--o1)"></i>Finished on the first cut</span><span><i class="sq" style="background:var(--o2)"></i>After one re-edit</span><span><i class="sq" style="background:var(--o3)"></i>After two or more</span></div>
    <div class="chart" id="wwWork"></div><p class="sub">Finished shorts, by the week of the clip.${open ? ` The last two weeks still have ${plural(open, "short")} in progress, so they may fill in.` : ""}</p>` : "";
  const top = W.topAsk;
  const todo = top ? `<div class="todo"><p>When a short still needs a re-edit, it is most often for this: ${esc(top.name.toLowerCase())}, in ${top.notes} of the ${plural(top.of, "re-edit")} you sent. Fixing that in the program is the biggest saving left.</p><button class="btn" data-ww-go="ask-${esc(top.key)}">See those notes</button></div>` : "";
  return `<section class="sect" aria-labelledby="ww-work"><h3 id="ww-work">How much work does a short take?</h3>${lead}${chart}${todo}</section>`;
}

function wwWorkChart() {
  const host = $("wwWork");
  if (!host) return;
  const data = W.weekly, n = data.length;
  const width = Math.max(260, host.clientWidth), H = 190, m = {l: 24, r: 36, t: 18, b: 30};
  const max = Math.max(1, ...data.map(d => d.done));
  const top = Math.max(4, Math.ceil((max + 1) / 4) * 4);
  const bw = (width - m.l - m.r) / n, barW = Math.min(30, bw * .5);
  const y = v => m.t + (top - v) / top * (H - m.t - m.b), cx = i => m.l + bw * (i + .5);
  const muted = cssv("--muted");
  const cols = [["zero", cssv("--o1"), "Finished on the first cut"], ["one", cssv("--o2"), "After one re-edit"], ["more", cssv("--o3"), "After two or more"]];
  let s = `<svg viewBox="0 0 ${width} ${H}" height="${H}" role="img" tabindex="0" aria-label="Finished shorts per week, by how many re-edits they took. Use the arrow keys to read each week.">`;
  for (let v = 0; v <= top; v += top / 4) s += `<line x1="${m.l}" x2="${width - m.r + 6}" y1="${y(v)}" y2="${y(v)}" stroke="${v ? cssv("--grid") : cssv("--line2")}"/><text x="${m.l - 8}" y="${y(v) + 4}" text-anchor="end" font-size="11" fill="${muted}">${v}</text>`;
  const every = Math.ceil(n / Math.max(1, Math.floor((width - m.l - m.r) / 56)));
  data.forEach((d, i) => {
    let base = 0;
    const segs = cols.filter(([k]) => d[k] > 0);
    segs.forEach(([k, color], j) => {
      const y0 = y(base), y1 = y(base + d[k]), h = Math.max(1, y0 - y1 - (j ? 2 : 0)), x0 = cx(i) - barW / 2;
      const r = j === segs.length - 1 ? Math.min(4, h) : 0;
      s += `<path d="M${x0},${y1 + h}V${y1 + r}Q${x0},${y1} ${x0 + r},${y1}H${x0 + barW - r}Q${x0 + barW},${y1} ${x0 + barW},${y1 + r}V${y1 + h}Z" fill="${color}"/>`;
      base += d[k];
    });
    if (d.open) s += `<text x="${cx(i)}" y="${y(d.done) - 6}" text-anchor="middle" font-size="11" fill="${muted}">+${d.open} open</text>`;
    if ((n - 1 - i) % every === 0) s += `<text x="${cx(i)}" y="${H - 10}" text-anchor="middle" font-size="11" fill="${muted}">${d.label}${d.current ? "*" : ""}</text>`;
  });
  data.forEach((d, i) => s += `<rect data-i="${i}" x="${m.l + bw * i}" y="0" width="${bw}" height="${H}" fill="transparent"/>`);
  host.innerHTML = s + `</svg><div class="ctip" hidden></div>`;
  wwReadouts(host, n, i => {
    const d = data[i];
    return `<b>Clips from the week of ${d.label}${d.current ? " (not over)" : ""}</b>${cols.map(([k, color, name]) => `<div><span class="k" style="background:${color};border-radius:2px"></span>${name}: ${d[k]}</div>`).join("")}<div class="m">${plural(d.done, "finished short")}${d.open ? `, ${d.open} still in progress` : ""}</div>`;
  }, cx);
}

// ---------------------------------------------------------------- 4. what wins
function wwWinRows(list, verb) {
  return list.map(x => {
    const units = Array.from({length: Math.min(x.total, 60)}, (_, i) => `<span class="u${i < x.won ? " w" : ""}"></span>`).join("");
    const act = x.total < 3 ? `<span class="act">Not enough yet</span>` : !x.clear ? `<span class="act">No clear winner</span>`
      : x.style && x.style.mine ? `<span class="act win">Clear winner · in My style</span>`
      : x.style ? `<span class="act">${wwStyleButton(x.style, "Make this my default")}</span>` : `<span class="act win">Clear winner</span>`;
    return `<div class="wrow${x.total < 3 ? " thin" : ""}"><span class="nm">${esc(x.value)}</span><span class="ct">${verb} <b>${x.won} of ${x.total}</b></span>
      <span class="units" role="img" aria-label="${verb} ${x.won} of ${x.total}">${units}</span>${act}</div>`;
  }).join("");
}
function wwWins() {
  const g = W.gameNames.includes(wwGame) ? wwGame : "";
  const w = W.wins[g], ab = w.ab, cuts = w.cuts, scope = g ? ` for ${esc(g)}` : "";
  const notAb = (W.styles || []).filter(s => !ab.some(x => x.value === s));
  const notCut = (W.cutStyles || []).filter(s => !cuts.Style.some(x => x.value === s));
  const block = (title, list) => list.length ? `<h4 style="margin-top:6px">${title}</h4><div>${wwWinRows(list, "beat it")}</div>` : "";
  const older = [];
  if (g && w.noGame) older.push(`${plural(w.noGame, "older vote")} ${w.noGame === 1 ? "doesn't" : "don't"} say which game, so ${w.noGame === 1 ? "it counts" : "they count"} only under All games.`);
  if (w.votes && w.noPace) older.push(`${plural(w.noPace, "older vote")} ${w.noPace === 1 ? "doesn't" : "don't"} say the pace.`);
  const picks = W.gameNames.length > 1 ? `<div class="wwpicks" role="group" aria-label="Which game">${["", ...W.gameNames].map(x => `<button class="pick" data-ww-game="${esc(x)}" aria-pressed="${x === g}">${esc(x || "All games")}</button>`).join("")}</div>` : "";
  return `<section class="sect" aria-labelledby="ww-wins" id="ww-wins-s"><h3 id="ww-wins">What wins?</h3>${picks}
    <div class="wins">
      <div class="wgroup"><h4>Re-edit styles <span>your A or B picks</span></h4>
        ${ab.length ? `<div>${wwWinRows(ab, "won")}</div>` : `<p class="sub">No A or B picks yet${scope}.</p>`}
        ${ab.length && notAb.length ? `<p class="sub">Not tried yet: ${esc(notAb.join(", "))}.</p>` : ""}</div>
      <div class="wgroup"><h4>Compare cuts <span>did the other cut beat your first cut? ${plural(w.votes, "vote")}</span></h4>
        ${w.votes ? block("Style", cuts.Style) + block("Opening", cuts.Opening) + block("Pace", cuts.Pace) : `<p class="sub">No Compare cuts votes yet${scope}.</p>`}
        ${w.votes && notCut.length ? `<p class="sub">Styles not tried yet: ${esc(notCut.join(", "))}.</p>` : ""}
        ${older.length ? `<p class="sub">${esc(older.join(" "))}</p>` : ""}</div>
    </div>
    <p class="caveat">Something is a clear winner once it has been tried ${W.minShorts} times and won at least 2 of every 3, the same rule Compare cuts uses for its suggestions. In Compare cuts the style, opening and pace are chosen together, so a win can't say which of them made the difference.
    Make this my default changes My style, which every new short starts from, so it shows only under All games, and only for a winner My style has a setting for.</p>
    ${W.styleProblem ? `<p class="caveat">${esc(W.styleProblem)} So nothing here can be made your default until My style can be read again.</p>` : ""}</section>`;
}

// ---------------------------------------------------------------- 5. what you keep asking for
function wwSpark(perWeek) {
  const max = Math.max(1, ...perWeek), w = 7, gap = 3, h = 20, c = cssv("--o2"), none = cssv("--line");
  return `<svg width="${perWeek.length * (w + gap) - gap}" height="${h}" role="img" aria-label="Notes per week, oldest first: ${perWeek.join(", ")}">${perWeek.map((v, i) => {
    const bh = v ? Math.max(2, v / max * h) : 1;
    return `<rect x="${i * (w + gap)}" y="${h - bh}" width="${w}" height="${bh}" rx="${v ? 1.5 : 0}" fill="${v ? c : none}"/>`;
  }).join("")}</svg>`;
}
function wwAsks() {
  let body;
  if (!W.asks.length) body = `<p class="empty"><b>No notes yet.</b> The notes you send with Send for changes, and the ones you leave when you press Finished, show up here sorted into the requests that keep coming back.</p>`;
  else body = W.asks.map(a => {
    const shown = a.ids.slice(0, 6), rest = a.ids.length - shown.length;
    return `<div class="ask" id="ask-${esc(a.key)}">
      <div><h4>${esc(a.name)}</h4><div class="say">${esc(a.say)}</div></div>
      <div class="cnt"><b>${a.notes}</b>${a.notes === 1 ? "note" : "notes"} on ${plural(a.shorts, "short")}</div>
      <div class="q">Latest: <i>“${esc(a.latest)}”</i></div>
      <div class="ids">${W.weekly.length > 1 ? `<span title="Notes per week">${wwSpark(a.perWeek)}</span>` : ""}${a.trend ? `<span class="trend">${a.trend}</span>` : ""}
        ${shown.map(id => `<button class="chip idc" data-ww-id="${esc(id)}" title="Show ${esc(id)}">${esc(id)}</button>`).join("")}
        ${rest > 0 ? `<button class="linkbtn" data-ww-more="${esc(a.key)}">${rest} more</button>` : ""}</div>${wwAskAct(a)}</div>`;
  }).join("");
  return `<section class="sect" aria-labelledby="ww-ask"><h3 id="ww-ask">What do you keep asking for?</h3>
    <p class="tip">Your notes from every Send for changes and every Finished, sorted by their words into the requests that keep coming back. Most asked first; notes that fit none are under Other.</p><div>${body}</div></section>`;
}

// What an ask's button does: a My style setting, or the names list for misheard names.
const WW_ASK_ACT = {
  slow: ["Shorten still stretches by default", "My style already shortens still, quiet stretches."],
};
function wwAskAct(a) {
  if (a.key === "captions") return `<div class="act"><button class="btn small" data-ww-names="1">Add names it mishears</button><span>The names list helps the captions spell them.</span></div>`;
  const words = WW_ASK_ACT[a.key];
  if (!a.style || !words) return "";
  return `<div class="act">${a.style.mine ? `<span>${words[1]}</span>` : wwStyleButton(a.style, words[0])}</div>`;
}
function wwStyleButton(s, words) {
  return `<button class="btn small" data-ww-style="${esc(s.setting)}" data-ww-value="${esc(JSON.stringify(s.to))}">${esc(words)}</button>`;
}
// Saves one setting of My style as a change made in the window, with the style's own Undo.
async function wwSetStyle(setting, value) {
  const r = await api().style_set(setting, value, "you");
  if (!r.ok) { showError(r.error); renderWW(true); return; }
  toast(`Saved to My style: ${r.changes.join("; ")}.`, "Undo", async () => {
    const u = await api().style_undo(r.revision);
    if (!u.ok) showError(u.error); else toast("My style is back as it was.");
    renderWW(true);
  }, "New shorts start with it; shorts already made keep their look.");
  renderWW(true);
}

// ---------------------------------------------------------------- 6. by game
function wwGames() {
  if (!W.games.length) return "";
  const rows = W.games.map(g => `<tr><td>${esc(g.game)}</td><td>${g.finished} <span class="flat">of ${g.made}</span></td>
    ${g.first == null ? `<td colspan="3" class="flat" style="text-align:right">Not enough yet: ${plural(g.judged, "first cut")} judged</td>` :
      `<td>${f1(g.first)}</td><td class="hide-sm">${f1(g.fin)}</td><td>${g.weak ? `${shownAs(g.weak[0])} ${f1(g.weak[1])}` : "–"}</td>`}</tr>`).join("");
  const own = W.ownWinner;
  const todo = own ? `<div class="todo"><p>${esc(own.game)} has its own winner: ${esc(own.value)} won ${own.won} of ${own.total} A or B picks there, against ${own.allWon} of ${own.allTotal} across all games.</p><button class="btn" data-ww-game-go="${esc(own.game)}">See what wins for ${esc(own.game)}</button></div>` : "";
  return `<section class="sect" aria-labelledby="ww-game"><h3 id="ww-game">Which game does best?</h3>
    <table class="t" aria-label="Each game"><thead><tr><th>Game</th><th>Finished</th><th>Overall<br>first cut</th><th class="hide-sm">Overall<br>Finished</th><th>Weakest row<br>on first cuts</th></tr></thead><tbody>${rows}</tbody></table>
    <p class="sub">A game's averages show once it has ${W.minShorts} judged first cuts (Finished: ${W.minShorts} finished).</p>${todo}</section>`;
}

// ---------------------------------------------------------------- 7. where the shorts are
function wwWhereNow() {
  const w = W.where, max = Math.max(1, w.found, w.made);
  const notMade = [w.skipped ? `${w.skipped} skipped for Twitch's subtitles` : "", w.failed ? `${w.failed} couldn't be made` : ""].filter(Boolean).join(", ");
  const rows = [
    ["Found on Twitch", w.found, notMade, "", ""],
    ["Made into shorts", w.made, "", "", ""],
    ["To judge", w.todo, "first cuts and versions waiting for scores", "todo", "Judge them"],
    ["A or B to pick", w.pick, "", "pick", "Pick them"],
    ["Being re-edited", w.reedit, "sent for changes", "reedit", "See them"],
    ["Finished, not posted", w.finished, w.oneSide ? `${w.oneSide} on one of the two only` : "", "judged", "Post them", "ok"],
    ["Posted on both", w.posted, "", "posted", "See them", "ok"],
    ["Set aside", w.aside, "nothing deleted", "aside", "See them"],
  ];
  return `<section class="sect" aria-labelledby="ww-where"><h3 id="ww-where">Where are your shorts?</h3><div>${rows.map(([lab, n, sub, go, words, ok]) => `<div class="fl">
      <div class="lab">${lab}${sub ? `<span>${esc(sub)}</span>` : ""}</div>
      <div class="bar">${n ? `<i class="${ok || ""}" style="width:${n / max * 100}%"></i>` : ""}</div>
      <div class="n">${n}</div>
      <div class="go">${go && n ? `<button class="btn small" data-ww-to="${go}">${words}</button>` : ""}</div></div>`).join("")}</div></section>`;
}

function wwLater() {
  return `<section class="later" aria-labelledby="ww-later"><h3 id="ww-later">How do they do once posted?</h3>
    <p>Later: views and watch time from YouTube and TikTok beside your own scores, to see whether a short you gave Hook 8 really gets watched longer. Not built yet. It needs Clips to sign in to your YouTube and TikTok accounts.</p>
    <div class="ghost" aria-hidden="true"></div>
    <div class="row"><button class="btn" disabled>Connect YouTube</button><button class="btn" disabled>Connect TikTok</button></div></section>`;
}

function wwMethod() {
  return `<details class="method"><summary>How these numbers are worked out</summary><ul>
    <li>Weeks go by the clip's date on Twitch, Monday to Sunday, so a short judged late still counts in the week it was clipped.</li>
    <li>First cut: the six scores you gave version 1. Finished: the six scores you gave when you pressed Finished. A short set aside counts in First cut only.</li>
    <li>An average shows only with ${W.minShorts} shorts or more behind it. Then and now: the first two weeks with judging against the last two (the first week against the last while there are fewer than four).</li>
    <li>Notes count in the week of their clip, like everything else here. Re-edits: each Send for changes. Re-edits add: Finished against First cut on the same finished shorts.</li>
    <li>A or B wins: every time you pressed "A is better" or "B is better", for the style each version was made in.</li>
    <li>Compare cuts wins: every vote where the other cut (B) beat your first cut (A). Votes from before this page don't say their game or pace.</li>
    <li>Nothing here changes a short.</li></ul></details>`;
}

// ---------------------------------------------------------------- what the buttons do
// With T3 now, as clips/insights.py counts "Being re-edited"; one that ended waits in To judge.
const wwAway = it => !!it.changes && ["waiting", "sent", "working"].includes((it.reedit || {}).status);
async function wwShow(where, key) {  // to a tab, and to a short on it
  await flush();
  tab = where; filter = "all"; sel = null; pinned = null;
  document.body.classList.remove("ww-on");
  render(true);
  if (key) await pick(key);
}
async function wwAside() {  // the set-aside list at the foot of To judge, unfolded
  await wwShow("todo");
  const f = $("listfoot").querySelector("details");
  if (f) { f.open = true; f.querySelector("summary").focus(); }
}
$("ww").addEventListener("click", async e => {
  const b = e.target.closest("button, tr[data-ww-row]");
  if (!b || b.disabled) return;
  const d = b.dataset;
  if (d.wwRow) {
    wwRow = d.wwRow;
    $("ww").querySelectorAll("[data-ww-row]").forEach(x => x.tagName === "BUTTON" ? x.setAttribute("aria-pressed", x.dataset.wwRow === wwRow) : x.classList.toggle("on", x.dataset.wwRow === wwRow));
    wwLineChart();
  } else if (d.wwGame !== undefined || d.wwGameGo) {
    wwGame = d.wwGameGo || d.wwGame;
    const s = $("ww-wins-s");
    s.outerHTML = wwWins();
    if (d.wwGameGo) $("ww-wins-s").scrollIntoView({block: "start"});
    else { const again = $("ww").querySelector(`[data-ww-game="${CSS.escape(wwGame)}"]`); if (again) again.focus(); }
  } else if (d.wwGo) {
    const t = document.getElementById(d.wwGo);
    if (t) { t.scrollIntoView({block: "start"}); t.setAttribute("tabindex", "-1"); t.focus({preventScroll: true}); }
  } else if (d.wwMore) {
    const a = W.asks.find(x => x.key === d.wwMore);
    b.outerHTML = a.ids.slice(6).map(id => `<button class="chip idc" data-ww-id="${esc(id)}" title="Show ${esc(id)}">${esc(id)}</button>`).join("");
  } else if (d.wwId) {
    const it = S.items.find(i => i.id === d.wwId);
    if (it) wwShow(where(it), it.key);
    else if ((S.aside || []).some(a => a.id === d.wwId)) wwAside();
    else copy(d.wwId, null, null, `Copied ${d.wwId}. That short isn't in the window any more.`, null);
  } else if (d.wwStyle) {
    b.disabled = true;
    try { await wwSetStyle(d.wwStyle, JSON.parse(d.wwValue)); } finally { if (b.isConnected) b.disabled = false; }
  } else if (d.wwNames) {
    const r = await api().open_names();
    if (!r.ok) showError(r.error);
  } else if (d.wwTo) {
    const to = d.wwTo;
    if (to === "pick") { const it = S.items.find(i => i.pair); wwShow("todo", it && it.key); }
    else if (to === "reedit") { const it = S.items.find(i => !i.sent && !i.pair && wwAway(i)); wwShow("todo", it && it.key); }
    else if (to === "todo") { const it = S.items.find(i => !i.sent && !i.pair && !wwAway(i)); wwShow("todo", it && it.key); }
    else if (to === "aside") wwAside();
    else wwShow(to);
  }
});
$("ww").addEventListener("keydown", e => {
  const tr = e.target.closest("tr[data-ww-row]");
  if (tr && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); tr.click(); }
});
let wwWidth = 0;
new ResizeObserver(() => { const w = $("ww").clientWidth; if (W && tab === "ww" && w !== wwWidth) { wwWidth = w; wwLineChart(); wwWorkChart(); } }).observe($("ww"));
