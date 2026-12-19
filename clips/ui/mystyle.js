"use strict";
// My style: the choices every new short starts from. Saving changes new shorts only.
const myStyle = (() => {
  const box = $("mystyle");
  let st, draft, previewOf = "", timer, generation = 0;
  const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
  const shownValue = (s, v) => s.key === "language" ? st.languages[v] : typeof v === "boolean" ? (v ? "yes" : "no") : Array.isArray(v) ? v.join(", ") : String(v);
  const changed = () => st.settings.filter(s => !same(draft[s.key], st.values[s.key]));
  const message = (text, error = false) => { const m = $("msMessage"); if (m) { m.textContent = text; m.className = error ? "ms-alert" : "ms-note"; } };
  const when = at => { const d = new Date(at); return `${d.toLocaleDateString([], {month: "short", day: "numeric"})}, ${d.toLocaleTimeString([], {hour: "numeric", minute: "2-digit"})}`; };
  const candidates = () => (S.items || []).filter(it => (it.info.url || it.info.source) && !(it.name || "").includes("/"));

  function control(s) {
    const v = draft[s.key], id = "ms_" + s.key;
    if (s.kind === "yes/no") return `<label class="ms-check"><input type="checkbox" id="${id}" data-key="${s.key}" ${v ? "checked" : ""}> ${esc(s.label)}</label>`;
    let input;
    if (s.kind === "list") input = `<div class="ms-ticks" role="group" aria-label="${esc(s.label)}">${s.allowed.map(a =>
      `<label class="ms-check"><input type="checkbox" data-key="${s.key}" data-item="${esc(a)}" ${v.includes(a) ? "checked" : ""}> ${esc(a)}</label>`).join("")}</div>`;
    else if (s.kind === "text") input = `<input id="${id}" data-key="${s.key}" maxlength="24" value="${esc(v)}">`;
    else {
      const options = s.kind === "number"
        ? Array.from({length: Math.round((s.high - s.low) / s.step) + 1}, (_, i) => +(s.low + i * s.step).toFixed(2))
        : s.allowed;
      if (s.kind === "choice" && options.length <= 4) input = `<div class="ms-seg" role="radiogroup" aria-label="${esc(s.label)}">${options.map(o =>
        `<button type="button" role="radio" aria-checked="${o === v}" data-key="${s.key}" data-value="${esc(o)}">${esc(o)}</button>`).join("")}</div>`;
      else input = `<select id="${id}" data-key="${s.key}" data-number="${s.kind === "number"}">${options.map(o =>
        `<option value="${esc(o)}" ${o === v ? "selected" : ""}>${esc(s.key === "language" ? st.languages[o] : o)}</option>`).join("")}</select>`;
    }
    return `<label class="ms-label" for="${id}">${esc(s.label)}</label>${input}`;
  }

  function form() {
    const groups = [];
    for (const s of st.settings) {
      let g = groups.find(x => x.name === s.group);
      if (!g) groups.push(g = {name: s.group, items: []});
      g.items.push(s);
    }
    return groups.map(g => {
      const moved = g.items.some(s => !same(draft[s.key], st.values[s.key]));
      return `<section class="ms-group${moved ? " moved" : ""}"><h3>${esc(g.name)}${moved ? ' <span class="ms-dot">changed</span>' : ""}</h3>
        ${g.items.map(s => `<div class="ms-field">${control(s)}${s.help ? `<small>${esc(s.help)}</small>` : ""}</div>`).join("")}
        ${g.name === "Language you speak" ? `<button type="button" class="btn quiet" data-ms="names">Names the captions should know…</button>` : ""}</section>`;
    }).join("");
  }

  function previewPane() {
    const list = candidates();
    if (!list.length) return `<h3>See it on one of your shorts</h3><p>Once you have a short from a Twitch link or a video file, you can try your style on it here.</p>`;
    if (!list.some(it => it.name === previewOf)) previewOf = (selected() && list.some(it => it.key === selected().key) ? selected() : list[0]).name;
    const it = list.find(x => x.name === previewOf);
    const p = st.preview && st.preview.short === previewOf ? st.preview : null;
    const stale = p && !same(p.values, draft);
    const last = (S.jobs || []).filter(j => j.key === "style preview").pop();
    const running = last && last.state === "running" ? last : null;
    const failed = last && last.state === "failed" ? last : null;
    return `<h3>See it on one of your shorts</h3>
      <div class="ms-row"><select data-ms-short aria-label="Short to try your style on">${list.slice(0, 30).map(x =>
        `<option value="${esc(x.name)}" ${x.name === previewOf ? "selected" : ""}>${esc(x.id ? x.id + " · " : "")}${esc(x.info.title || x.info.game || x.name)}</option>`).join("")}</select>
        <button type="button" class="btn" data-ms="preview" ${running ? "disabled" : ""}>${running ? "Making the preview…" : "Show before and after"}</button></div>
      <p>The short is made again with the settings on the left, next to it as it is now. Nothing is saved, and your short stays as it is. It takes as long as making a short.</p>
      <div class="ms-film"><figure><figcaption><b>Before</b>As it is</figcaption><video controls playsinline preload="metadata" src="${esc(it.file)}"></video></figure>
        <figure><figcaption><b>After</b>With these settings</figcaption>${p ? `<video controls playsinline preload="metadata" src="${esc(p.file)}"></video>`
          : `<div class="ms-empty">${running ? esc(running.line) : failed ? esc(failed.line) : "Press Show before and after."}</div>`}</figure></div>
      ${stale ? `<p class="ms-alert">You changed settings after this preview was made. Make it again to see them.</p>` : ""}`;
  }

  function history() {
    if (!st.history.length) return `<h3>Changes</h3><p>No changes yet: new shorts use the built-in style.</p>`;
    return `<h3>Changes</h3><ul class="ms-history">${st.history.map(h => `<li><span>${esc(when(h.at))} · ${esc(h.by)}</span>${h.changes.map(c => `<div>${esc(c)}</div>`).join("")}</li>`).join("")}</ul>
      ${st.canUndo ? `<button type="button" class="btn" data-ms="undo">Undo the last change</button>` : ""}`;
  }

  function render(note = "") {
    const keepScroll = box.querySelector(".ms-form")?.scrollTop || 0;
    box.querySelectorAll("video").forEach(v => v.pause());
    const n = changed().length;
    box.innerHTML = `<div class="ms-top"><h2 id="msTitle">My style</h2><span class="ms-sub">What every new short starts from. Shorts already made keep their look.</span>
        <button class="btn quiet" data-ms="close">Close</button></div>
      ${st.problem ? `<p class="ms-alert ms-banner">${esc(st.problem)}</p>` : ""}
      <div class="ms-board"><div class="ms-form">${form()}</div><div class="ms-side">${previewPane()}${history()}</div></div>
      <footer><span role="status" id="msMessage" class="ms-note">${esc(note || (n ? `${n} setting${n === 1 ? "" : "s"} changed, not saved yet.` : "Saving changes new shorts only."))}</span>
        <button class="btn quiet" data-ms="reset" ${same(st.values, Object.fromEntries(st.settings.map(s => [s.key, s.default]))) ? "disabled" : ""}>Back to the built-in style</button>
        <button class="btn primary" data-ms="save" aria-disabled="${!n || !!st.problem}">Save for new shorts</button></footer>`;
    if (!box.open) box.showModal();
    box.querySelector(".ms-form").scrollTop = keepScroll;
    box.querySelectorAll("video").forEach(v => v.onplay = () => box.querySelectorAll("video").forEach(o => { if (o !== v) o.pause(); }));
  }

  async function load(note) {
    const g = generation;
    const r = await api().style_state();
    if (g !== generation) return;
    st = r;
    if (!draft) draft = structuredClone(r.values);
    render(note);
    watch();
  }

  async function reload(mine, why) {
    const r = await api().style_state();
    st = r;
    draft = Object.assign(structuredClone(r.values), mine);
    render();
    message(why, true);
  }

  function watch() {
    clearTimeout(timer);
    if ((S.jobs || []).some(j => j.key === "style preview" && j.state === "running")) {
      timer = setTimeout(async () => { await refresh(); if (box.open) load(); }, 1500);
    }
  }

  async function act(what, el) {
    if (what === "close") return box.close();
    if (what === "names") { const r = await api().open_names(); if (!r.ok) message(r.error, true); return; }
    if (what === "save") {
      if (!changed().length) return message("Change a setting first.");
      const mine = Object.fromEntries(changed().map(s => [s.key, draft[s.key]]));
      const r = await api().style_save(mine, st.revision);
      if (!r.ok) return reload(mine, r.error);
      st = r; draft = structuredClone(r.values);
      render("Saved. New shorts use it from now on; shorts already made keep their look.");
      refresh();
      return;
    }
    if (what === "reset" || what === "undo") {
      const r = what === "reset" ? await api().style_reset(st.revision) : await api().style_undo(st.revision);
      if (!r.ok) return reload(Object.fromEntries(changed().map(s => [s.key, draft[s.key]])), r.error);
      st = r; draft = structuredClone(r.values);
      render(what === "reset" ? "Back to the built-in style for new shorts." : "Undone. New shorts use the style as it was before that change.");
      refresh();
      return;
    }
    if (what === "preview") {
      const r = await api().style_preview(previewOf, draft);
      if (!r.ok) return message(r.error, true);
      await refresh();
      render("Making the preview. You can keep changing settings meanwhile.");
      watch();
    }
  }

  box.addEventListener("click", e => {
    const seg = e.target.closest("[role=radio][data-key]");
    if (seg) { const s = st.settings.find(x => x.key === seg.dataset.key); draft[s.key] = s.kind === "number" ? +seg.dataset.value : seg.dataset.value; render(); return; }
    const b = e.target.closest("[data-ms]");
    if (!b || b.disabled || b.getAttribute("aria-disabled") === "true") return;
    b.disabled = true;
    act(b.dataset.ms, b).catch(err => message(err.message || "That didn't work.", true)).finally(() => { b.disabled = false; });
  });
  box.addEventListener("change", e => {
    const el = e.target, key = el.dataset.key;
    if (el.dataset.msShort !== undefined) { previewOf = el.value; render(); return; }
    if (!key) return;
    const s = st.settings.find(x => x.key === key);
    if (s.kind === "list") {
      const picked = [...box.querySelectorAll(`[data-key="${key}"][data-item]:checked`)].map(x => x.dataset.item);
      if (!picked.length) { el.checked = true; message("Keep at least one ticked.", true); return; }
      draft[key] = s.allowed.filter(a => picked.includes(a));
    } else if (s.kind === "yes/no") draft[key] = el.checked;
    else if (s.kind === "number") draft[key] = +el.value;
    else draft[key] = s.kind === "text" ? el.value.trim().replace(/\s+/g, " ") : el.value;
    render();
  });
  box.onclose = () => { generation++; clearTimeout(timer); box.querySelectorAll("video").forEach(v => v.pause()); box.innerHTML = ""; };

  async function open() {
    generation++;
    draft = null;
    $("video").pause();
    await flush();
    await load();
  }
  return {open, shownValue};
})();
