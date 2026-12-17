"use strict";
// The source player uses source seconds. The two finished players each have their own clock.
const cuts = (() => {
  const box = $("cuts");
  let item, result, options, ratings, reason, tab, timer, generation = 0, stopAt;
  const button = (action, label, cls = "") => `<button class="btn ${cls}" data-cu="${esc(action)}">${esc(label)}</button>`;
  const select = (list, value) => list.map(k => `<option ${k === value ? "selected" : ""}>${esc(k)}</option>`).join("");
  const field = (name, label, list) => `<label>${label}<select data-option="${name}">${select(list, options[name])}</select></label>`;
  const sec = t => Math.floor(t/60) + ":" + (t%60).toFixed(1).padStart(4,"0");
  const message = (s, error = false) => {
    $("cuMessage").textContent = s;
    $("cuMessage").className = error ? "cu-alert" : "cu-note";
  };
  function screen(title, body, actions = "", note = "", compact = false) {
    box.querySelectorAll("video").forEach(v => v.pause());
    box.classList.toggle("compact", compact);
    box.innerHTML = `<div class="cu-top"><h2 id="cutTitle">${esc(title)}</h2>
      <span class="cu-title">${esc(item?.info.title || item?.name || "")}</span>${button("close","Close","quiet")}</div>
      ${body}<footer><span role="status" class="cu-note" id="cuMessage">${esc(note)}</span>${actions}</footer>`;
    if (!box.open) box.showModal();
    box.querySelectorAll("video").forEach(v => v.onplay = () => {
      box.querySelectorAll("video").forEach(other => { if (v !== other) other.pause(); });
    });
  }
  function player(id, file, label, tag) {
    return `<figure><figcaption>${tag ? `<b>${tag}</b>` : ""}${esc(label)}</figcaption>
      <div class="cu-frame"><video controls playsinline preload="metadata" id="${id}" src="${esc(file)}"></video>
      ${id === "cuSource" ? '<div hidden class="cu-aim" id="cuAim"><i hidden></i></div>' : ""}</div></figure>`;
  }
  function busy(line) {
    screen("Preparing your comparison", `<div class="cu-pane"><h3>${esc(line)}</h3>
      <p>You can close this window. Come back through Try another cut when the job finishes.</p></div>`,
      "", "The original and its judging stay in place.", true);
  }
  async function call(action, args = {}) {
    const g = generation;
    const r = await api().cut_preview(item.name, action, {id: result?.id, ...args});
    if (generation !== g) return null;
    if (!r.ok) { message(r.error, true); return null; }
    return r;
  }
  function defaults(profile) {
    const [look, colour, font,, level] = result.profiles[profile];
    const own = (item.info.look || "").split(", ");
    return {profile, look:look || own[0] || "Shadow", colours:colour || own[1] || "red-yellow",
      font:font || item.info.caption_font || "Classic", level, density:"Style", tighten:profile==="Chaos"};
  }
  function init() {
    const {preview, vote, data} = result;
    const match = vote && vote.preview === preview?.name;
    ratings = match ? vote.ratings : {A:{}, B:{}};
    reason = match ? vote.why : "";
    if (!data) return;
    const teaser = data.hooks.find(h => ["Question","Stakes"].includes(h.name)) || data.hooks[1];
    const opening = ["Storytime","Cinematic"].includes(data.suggestion) ? "Cold open" : teaser?.name || "Cold open";
    options = preview?.options.rows ? structuredClone(preview.options) :
      {...defaults(data.suggestion), opening, manual:[], rows:structuredClone(data.rows)};
  }
  async function load(job, preparing = false) {
    if (job) {
      const g = generation;
      const state = await api().state();
      if (g !== generation) return;
      const j = state.jobs.find(v => v.id === job);
      if (j?.state === "running") {
        message(j.line + " · " + j.seconds + "s");
        timer = setTimeout(() => load(job, preparing).catch(fail), 1400);
        return;
      }
      if (j && j.state !== "done") {
        if (options) edit();
        else prepare();
        message(j.line, true);
        return;
      }
    }
    const r = await call("open");
    if (!r) return;
    result = r;
    if (r.running) { busy(r.running.label); return load(r.running.id); }
    init();
    if (preparing && r.data) {
      options = {...defaults(r.data.suggestion), opening:"Cold open", manual:[], rows:structuredClone(r.data.rows)};
      edit();
    } else if (r.preview && !(job && !r.preview.options.rows && r.data)) compare();
    else if (r.data) edit();
    else prepare();
  }
  function prepare() {
    screen("Try another cut", `<div class="cu-pane"><h3>Start with the same footage</h3>
      <p>Check both listens, try openings and choose where to zoom. You’ll get a separate video to compare with the original.</p>
      <p>Analysis runs on this PC. It may take a few minutes. Your scores, notes and posting choices stay as they are.</p></div>`,
      button("prepare","Check this clip","primary"), "Available offline", true);
  }
  async function run(action) {
    const r = await call(action, {options});
    if (r) {
      busy(action === "prepare" ? "Checking speech and reactions…" : "Making the new cut…");
      await load(r.job, action==="prepare" && !!options);
    }
  }
  function edit() {
    stopAt = null;
    screen("Try another cut", `<div class="cu-board edit"><div class="cu-film">
      ${player("cuSource",result.source,"Source · before edits")}</div><div class="cu-pane" id="cuPane"></div></div>`,
      (result.preview ? button("compare","Last comparison") : "") + button("analyze","Recheck source","quiet") + button("render","Make comparison","primary"),
      "Only the new cut gets these edits.");
    $("cuSource").ontimeupdate = e => {
      if (stopAt !== null && e.target.currentTime >= stopAt) { e.target.pause(); stopAt = null; }
    };
    $("cuAim").onclick = e => {
      const r = $("cuAim").getBoundingClientRect();
      const time = $("cuSource").currentTime;
      if (time < result.data.start || time > result.data.duration - .5) return message("Choose a point inside the kept part.", true);
      const x = (e.clientX-r.left)/r.width, y = (e.clientY-r.top)/r.height;
      options.manual.push([time,x,y]);
      if (options.density === "Off") options.density = "Style";
      pane();
      const aim = $("cuAim");
      aim.hidden = false;
      aim.firstChild.hidden = false;
      Object.assign(aim.firstChild.style,{left:x*100+"%",top:y*100+"%"});
      aim.style.pointerEvents = "none";
      setTimeout(() => { aim.hidden = true; aim.style.pointerEvents = ""; }, 650);
    };
    pane();
  }
  function pane() {
    const d = result.data;
    $("cuAim").hidden = true;
    const flagged = options.rows.filter(r => r.issues.length).length;
    const buttons = ["Style", "Opening", "Captions", "Zooms"].map(t =>
      `<button class="btn" data-tabcut="${t}" aria-pressed="${t === tab}">${t}${t === "Captions" && flagged ? " · "+flagged : ""}</button>`).join("");
    $("cuPane").innerHTML = `<div class="cu-tab">${buttons}</div>${d.warnings.map(w => `<p class="cu-alert">${esc(w)}</p>`).join("")}` +
      ({Style:styles, Opening:openings, Captions:captions, Zooms:zooms})[tab]();
    $("cuPane").scrollTop = 0;
  }
  function styles() {
    const d = result.data;
    const descriptions = {Chaos:"Fast punch-ins and emphatic type", Comedy:"Keep the pause, then punch in on the reaction",
      Gameplay:"More room for game action", Storytime:"Gentle zooms and clear dialogue", Cinematic:"Spaced-out zooms and original sound",
      Classic:"Keep the original lettering and detected reactions"};
    return `<h3>Suggested · ${esc(d.suggestion)}</h3><p>${esc(d.reason)}</p>
      <div class="cu-fields">${field("profile","Editing style",Object.keys(result.profiles))}
      ${field("font","Caption font",result.fonts)}${field("look","Title and name",result.looks)}${field("colours","Colours",result.colours)}</div>
      <p>${descriptions[options.profile]}.${d.title.length>22 ? " Long titles use solid letters." : ""}</p>
      ${d.pauses?.length ? `<label class="cu-row"><input type="checkbox" data-option="tighten" ${options.tighten?"checked":""}> Shorten still, quiet stretches</label>
      <div class="cu-row">${d.pauses.map(([a,b])=>button("play:"+a,"▶ "+sec(a)+"–"+sec(b))).join("")}</div>` : ""}
      <label class="cu-row"><input type="checkbox" data-option="level" ${options.level?"checked":""}> Balance voices</label>
      ${d.beats.slice(0,3).map(b=>`<div class="cu-row">${button("play:"+b.at, "▶ "+sec(b.at))}${esc(b.why)}</div>`).join("")}
      ${result.tips.length ? "<h3>From your judging</h3>" + (result.tips.some(t=>t.kind!=="T3 cut") ? button("apply","Try previous winners") : "") + result.tips.map(t=>`<p>${esc(t.kind)} · ${esc(t.value)} won ${t.wins} of ${t.total} comparisons.</p>`).join("") : ""}
      ${result.record?.total ? `<p>Across ${result.record.total} comparisons, you chose the new cut ${result.record.wins} times. Average Overall scores were ${result.record.A} for A and ${result.record.B} for B.</p>` : ""}
      <p>${d.omitted} game words left out. ${d.rows.filter(w=>w.issues.length).length} caption items to check.</p>`;
  }
  function openings() {
    const d = result.data;
    return `<h3>Try the first few seconds</h3><p>Play each opening from the source. The whole ending stays in.</p><div class="cu-list">` +
      d.hooks.map((h,i) => `<div class="cu-choice"><input type="radio" id="open${i}" name="opening" value="${esc(h.name)}" ${h.name === options.opening?"checked":""}>
        <label for="open${i}"><b>${esc(h.name)}</b><small>${esc(h.why)}</small></label>
        ${button("hook:"+i,"▶ "+sec(h.range?.[0] ?? d.start))}</div>`).join("") + "</div>";
  }
  function captions() {
    return `<h3>Check the words against the source</h3><p>Correct a word or clear it to leave it out. Times are in source seconds. Names you remember help future listens on this PC.</p>
      <div class="cu-row"><label class="cu-row"><input type="checkbox" id="cuFilter"> Only flagged words</label>${button("add","Add at playhead")}</div>
      <div class="cu-words">${options.rows.map((r,i) => `<div class="cu-word" data-row="${i}">
        ${r.issues.length ? `<small class="cu-alert">${esc(r.issues.join(" · "))}</small>` : ""}
        <div class="cu-row">${button("word:"+i, "▶ "+sec(r.start))}<input type="text" aria-label="Word ${i+1}" data-word="raw" maxlength="100" value="${esc(r.raw)}">
        <select aria-label="Speaker ${i+1}" data-word="speaker">${select(["Auto","Me","Chat"],r.speaker||"Auto")}</select>
        <label class="cu-row"><input type="checkbox" data-word="accent" ${r.accent?"checked":""}>Pop</label></div>
        <details><summary>Timing and name</summary><div class="cu-row">
        ${["start","end"].map(k=>`<label>${k} <input type="number" min="0" step=".01" value="${r[k]}" data-word="${k}"></label>`).join("")}
        ${button("remember:"+i,"Remember name")}</div></details></div>`).join("")}</div>`;
  }
  function zooms() {
    if (!result.data.camera) return "<p>The original framing stays in place on this clip.</p>";
    return `<h3>Follow the action</h3>${field("density","Automatic zooms",["Style","Fewer","More","Off"])}
      <p>Pause on a moment, choose Zoom here, then click a point in the game. Manual points take priority.</p>
      <div class="cu-row">${button("aim","Zoom here")}${button("undo","Undo last point","quiet")}</div>
      ${options.manual.map(([t,x,y])=>`<div class="cu-row">${button("play:"+t, "▶ "+sec(t))}Manual · ${Math.round(x*100)}% across, ${Math.round(y*100)}% down</div>`).join("")}
      <h3>Detected moments</h3>${result.data.moments.map(m=>`<div class="cu-row">${button("play:"+m.start,"▶ "+sec(m.start))}${esc(m.kind)}${m.at?" · motion located":""}</div>`).join("")}`;
  }
  function compare() {
    const p = result.preview, vote = result.vote;
    const picked = vote?.preview === p.name ? vote.pick : "";
    const score = (side,c) => `<select aria-label="${side} ${c}" data-rating="${side}" data-category="${c}">
      ${select(["–",1,2,3,4,5,6,7,8,9,10], ratings[side][c] || "–")}</select>`;
    screen("Compare cuts", `<div class="cu-board"><div class="cu-film">
      ${player("cuA",item.file,"Original","A")}${player("cuB",p.file,p.options.profile,"B")}</div>
      <div class="cu-pane"><h3>What changed in B</h3>
      <ul class="cu-summary">${(p.changes || "").split("; ").map(s=>`<li>${esc(s)}</li>`).join("")}
        <li>${esc(p.look)} · ${esc(p.font)} captions</li></ul>
      ${p.options.rows && !p.options.rows.some(w=>w.raw.trim()) ? '<p class="cu-alert">No captions in B. Check that the clip has no speech.</p>' : ""}
      <small>Rendered in ${p.seconds}s${result.data?.seconds ? " · "+result.data.seconds+"s to analyze" : ""}</small>
      ${result.data?.warnings.map(w=>`<p class="cu-alert">${esc(w)}</p>`).join("") || ""}
      <h3>Which cut works better?</h3>
      <div class="cu-ratings"><span>Score 1–10</span><b>A</b><b>B</b>
      ${S.categories.map(c=>`<span>${esc(shownAs(c))}</span>${score("A",c)}${score("B",c)}`).join("")}</div>
      <textarea aria-label="Why this cut?" placeholder="What made the difference? (optional)" maxlength="400" id="cuReason">${esc(reason)}</textarea>
      <div class="cu-row">${button("vote:A","I prefer A",picked==="A"?"done":"")}${button("vote:B","I prefer B",picked==="B"?"done":"")}</div>
      <p>Preferences stay on this PC and guide suggestions. Neither button changes your original judging.</p>
      </div></div>`, (result.data ? button("edit","Adjust B") : button("prepare","Try more edits")) +
      (picked === "B" ? button("use","Use B as version 2","primary") : button("close","Keep original")),
      picked ? "Saved your pick · "+picked+". The original stays on file." : "Watch either cut. Playing one pauses the other.");
  }
  function play(a,b) {
    const v = $("cuSource");
    v.currentTime = a;
    stopAt = b;
    return v.play();
  }
  async function act(action) {
    const [cmd,i] = action.split(":");
    switch (cmd) {
      case "close": box.close(); break;
      case "analyze":
        screen("Recheck source?", '<div class="cu-pane">Checking the source again resets pending edits. Your last rendered cut stays available.</div>',
          button("edit","Back")+button("prepare","Recheck source","primary"),"",true);
        break;
      case "prepare": case "render": return run(cmd);
      case "edit": edit(); break;
      case "compare": compare(); break;
      case "apply": {
        const tips = Object.fromEntries(result.tips.map(t=>[t.kind,t.value]));
        if (result.profiles[tips.Style]) Object.assign(options,defaults(tips.Style));
        if (result.fonts.includes(tips.Font)) options.font=tips.Font;
        if (result.data.hooks.some(h=>h.name===tips.Opening)) options.opening=tips.Opening;
        if (tips.Zooms) options.density=tips.Zooms;
        if (tips.Look) [options.look,options.colours]=tips.Look.split(", ");
        pane();
        message("Applied matching preferences to this preview only.");
        break;
      }
      case "aim":
        $("cuSource").pause();
        $("cuAim").firstChild.hidden = true;
        $("cuAim").hidden = !$("cuAim").hidden;
        break;
      case "undo": options.manual.pop(); pane(); break;
      case "hook": {
        const d = result.data;
        return play(...(d.hooks[i].range || [d.start,d.start+3]));
      }
      case "play": return play(Math.max(0,+i-.4),+i+1.6);
      case "word": {
        const w = options.rows[i];
        return play(Math.max(0,w.start-.4),w.end+.4);
      }
      case "remember":
        if (await call(cmd,{word:options.rows[i].raw})) message("Name saved for future listens.");
        break;
      case "add": {
        const a = Math.min($("cuSource").currentTime,result.data.duration-.5);
        $("cuSource").pause();
        options.rows.push({start:+a.toFixed(3),end:+(a+.5).toFixed(3),raw:"",issues:[]});
        pane();
        box.querySelector(".cu-word:last-child input").focus();
        break;
      }
      case "vote":
        if (S.categories.some(c=>!ratings.A[c] || !ratings.B[c])) return message("Score all six rows for both cuts first.",true);
        if (await call(cmd,{preview:result.preview.name,pick:i,ratings,why:reason})) {
          result.vote = {preview:result.preview.name,pick:i};
          compare();
        }
        break;
      case "use":
        if (await call(cmd,{preview:result.preview.name})) {
          box.close();
          await refresh(true);
          toast("Version 2 is ready to judge. The original is still in your folder.");
        }
        break;
      case "mode": {
        const r = await api().stream_editing(box.querySelector("[name=mode]:checked").value);
        if (r.ok) { box.close(); toast("Editing while live · "+r.mode); }
        else message(r.error,true);
      }
    }
  }
  function fail(e) { if (box.open) message(e.message || "Could not open the comparison.",true); }
  box.onclick = e => {
    const b = e.target.closest("button");
    if (!b) return;
    if (b.dataset.tabcut) { tab = b.dataset.tabcut; pane(); return; }
    b.disabled = true;
    act(b.dataset.cu).catch(fail).finally(()=>{ b.disabled = false; });
  };
  box.oninput = e => {
    const el = e.target, d = el.dataset;
    const value = el.type === "checkbox" ? el.checked : el.type === "number" ? el.valueAsNumber : el.value;
    if (d.option === "profile") { Object.assign(options, defaults(value)); pane(); }
    else if (d.option) options[d.option] = value;
    else if (el.name === "opening") options.opening = value;
    else if (d.word) options.rows[el.closest("[data-row]").dataset.row][d.word] = value;
    else if (d.rating) ratings[d.rating][d.category] = Number(value) || 0;
    else if (el.id === "cuReason") reason = value;
    else if (el.id === "cuFilter") box.querySelectorAll(".cu-word").forEach(row => {
      row.hidden = value && !options.rows[row.dataset.row].issues.length;
    });
  };
  box.onclose = () => {
    generation++;
    clearTimeout(timer);
    box.querySelectorAll("video").forEach(v => v.pause());
    box.innerHTML = "";
  };
  async function open(it) {
    generation++;
    item = it;
    result = options = null;
    tab = "Style";
    $("video").pause();
    busy("Opening your comparison…");
    await flush();
    await load().catch(fail);
  }
  async function mode() {
    item = null;
    const r = await api().stream_editing();
    const modes = [["Full quality","Keep both listens, reactions, teaser and levelling while live."],
      ["Performance","Use a faster single listen, without automatic zooms, teaser or levelling."],
      ["Balanced","Choose full quality when CPU and memory are available. Use Performance if unsure."]];
    screen("Editing while live", `<div class="cu-pane">${modes.map(([m,desc],i)=>`<div class="cu-choice">
      <input type="radio" name="mode" id="mode${i}" value="${m}" ${m===r.mode?"checked":""}>
      <label for="mode${i}"><b>${m}</b><small>${desc}</small></label></div>`).join("")}
      <p>Light cuts get a separate full edit during an offline watcher check. You choose which to keep.</p></div>`,
      button("mode","Save mode","primary"),"Applies to future clips.",true);
  }
  return {open,mode};
})();
