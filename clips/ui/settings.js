"use strict";
// Settings (the gear in the corner), and talking instead of typing: Clips listens to the microphone
// chosen in Settings and writes what was said onto the note. The sound never leaves this PC.
const MIC_ICON = `<svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 15a3 3 0 0 0 3-3V6a3 3 0 0 0-6 0v6a3 3 0 0 0 3 3zm5-3a5 5 0 0 1-10 0H5a7 7 0 0 0 6 6.9V22h2v-3.1A7 7 0 0 0 19 12z"/></svg>`;

const speak = (() => {
  // One recording at a time. into: the note it is for ({key, name, which}), or "test" in Settings.
  let now = null;  // {into, state: "starting" | "listening" | "writing", level, seconds}
  let timer = 0;
  const onScreen = () => { const it = selected(), t = it && target(it); return t && t.obj ? {key: it.key, name: t.name, which: t.which} : null; };
  const same = (a, b) => !!a && !!b && a !== "test" && b !== "test" && a.key === b.key && a.name === b.name && a.which === b.which;
  const clock = () => mmss(now.seconds || 0);
  const state = () => now && now.state;

  // The note's Talk button, as it is right now.
  function button() {
    const mine = now && same(now.into, onScreen());
    if (now && now.into !== "test" && !mine && now.state === "listening") setTimeout(finish, 0);  // another short came on screen: these words are done
    const off = (picking && picking === sel) || (now && !mine);
    if (!mine) return `<button type="button" class="btn speak" data-act="speak" ${off ? "disabled" : ""} title="Say what to change instead of typing it (T). Pick the microphone in Settings.">${MIC_ICON}Talk (T)</button>`;
    if (now.state === "listening") return `<button type="button" class="btn speak on" data-act="speak" style="--level:${Math.round((now.level || 0) * 100)}%" title="Stop and write what you said (T). Esc throws it away.">
      <span class="rec" aria-hidden="true"></span>Stop <span class="secs">${clock()}</span></button>`;
    return `<button type="button" class="btn speak busy" data-act="speak" disabled>${now.state === "starting" ? "Starting…" : "Writing…"}</button>`;
  }
  function paint() {
    const b = $("panel").querySelector(".speak");
    if (b) { const had = document.activeElement === b; b.outerHTML = button(); if (had) $("panel").querySelector(".speak")?.focus(); }
    settingsPanel.paint();
  }

  async function start(into) {
    if (now) return;
    if (into !== "test") activeVideo(selected()).pause();
    const mine = now = {into, state: "starting", level: 0, seconds: 0};
    paint();
    const r = await api().voice_start().catch(() => ({ok: false, error: "Clips couldn't start listening. Try again."}));
    if (now !== mine) { if (r.ok) api().voice_stop(false); return; }  // given up while it was starting
    if (!r.ok) { now = null; paint(); return problem(into, r); }
    now.state = "listening";
    paint();
    timer = setInterval(tick, 120);
  }
  async function tick() {
    const mine = now, r = await api().voice_level().catch(() => null);
    if (!r || now !== mine || mine.state !== "listening") return;
    if (!r.on) return finish();  // three minutes are up, or the microphone was unplugged
    mine.level = r.level; mine.seconds = r.seconds;
    document.querySelectorAll(".speak.on, .st-meter").forEach(el => el.style.setProperty("--level", Math.round(Math.min(1, r.level * 1.6) * 100) + "%"));
    document.querySelectorAll(".speak.on .secs, .st-secs").forEach(el => { el.textContent = clock(); });
  }
  // Stops listening. keep: write what was said where it was meant to go; otherwise it is thrown away.
  async function finish(keep = true) {
    const mine = now;
    if (!mine || mine.state === "writing") return;
    clearInterval(timer);
    if (!keep) { now = null; paint(); await api().voice_stop(false).catch(() => null); return; }
    mine.state = "writing";
    paint();
    const r = await api().voice_stop(true).catch(() => ({ok: false, error: "Clips couldn't turn that into text. Try again."}));
    now = null;
    paint();
    if (!r.ok) return problem(mine.into, r);
    if (mine.into === "test") settingsPanel.heard(r.text); else write(mine.into, r.text);
  }
  function problem(into, r) {
    if (into === "test") return settingsPanel.heard("", r.error);
    if (r.choose) return settingsPanel.open(r.error);
    const it = selected();
    if (it && it.key === into.key) boxError(it, "judge", r.error); else toast(r.error);
  }

  // What was said goes on the end of the note it was said for, also when another short is on screen by now.
  function write(into, said) {
    const add = old => old + (old && !/\s$/.test(old) ? " " : "") + said;
    const box = same(into, onScreen()) && picking !== into.key ? $("panel").querySelector("textarea.note") : null;
    if (box) {
      box.value = add(box.value);
      box.dispatchEvent(new Event("input", {bubbles: true}));  // saved the way typed words are
      box.focus();
      box.setSelectionRange(box.value.length, box.value.length);
      box.scrollTop = box.scrollHeight;
      return;
    }
    const it = S.items.find(i => i.key === into.key);
    const obj = it && (it.pair ? it.pair.find(p => p.label === into.which && p.name === into.name) : !it.sent && !it.changes && it.name === into.name && !into.which ? it : null);
    if (!obj) { toast(`That short changed before your words were written: “${said}”`, "Copy", () => api().copy(said)); return; }
    const slot = slotOf("note", into.key, into.which, into.name), d = drafts.get(slot), text = add(d ? d.text : obj.note || "");
    obj.note = text;
    drafts.set(slot, {key: into.key, name: into.name, field: "note", which: into.which, text, call: () => api().note(into.key, into.name, text, into.which), what: "note", failed: !!(d || {}).failed});
    keepDrafts();
    saveSlot(slot);
    toast(`Added to the note on ${nameOf(it)}${into.which ? " " + into.which : ""}.`);
  }

  // Talk on the short on screen: starts, or stops and writes.
  function toggle() {
    if (now) { if (now.state === "listening" && now.into !== "test") finish(); return; }
    const into = onScreen();
    if (into && picking !== into.key) start(into);
  }
  const cancel = () => { if (!now || now.state === "writing") return false; finish(false); return true; };
  return {button, toggle, cancel, state, start, finish, now: () => now};
})();
ACTS.speak = () => speak.toggle();

const settingsPanel = (() => {
  const box = $("settings");
  let st = null, note = "", result = null;  // result: {text} or {error} from the last try-out

  function paint() {
    if (!box.open || !st) return;
    const state = speak.state(), testing = state && speak.now().into === "test", busy = !!state && !testing;
    const picked = st.mic ? st.mic.id : "";
    const options = (st.missing ? [{id: st.mic.id, name: `${st.mic.name} (not plugged in)`}] : []).concat(st.mics);
    const tried = result && (result.error ? `<p class="st-alert" role="alert">${esc(result.error)}</p>`
      : `<p class="st-heard"><b>Clips heard:</b> “${esc(result.text)}”</p>`);
    box.innerHTML = `<div class="st-top"><h2 id="stTitle">Settings</h2><button class="btn quiet" data-st="close">Close</button></div>
      <div class="st-body">
        ${note ? `<p class="st-alert st-banner" role="alert">${esc(note)}</p>` : ""}
        <section class="st-group"><h3>${MIC_ICON}Voice input</h3>
          <p>Say what to change instead of typing it. On a short, press <b>Talk</b> beside the note (or the T key), talk, then press it again: what you said is added to the note. Clips turns your voice into text on this PC, and nothing is sent anywhere.</p>
          <label class="st-label" for="stMic">Microphone</label>
          ${st.problem ? `<p class="st-alert">${esc(st.problem)}</p>` : `<select id="stMic" ${state ? "disabled" : ""}>
            ${picked ? "" : `<option value="" selected disabled>Choose a microphone…</option>`}
            ${options.map(m => `<option value="${esc(m.id)}" ${m.id === picked ? "selected" : ""}>${esc(m.name)}</option>`).join("")}</select>
          ${st.mics.length ? "" : `<p class="st-alert">Windows shows no microphone on this PC. Plug one in, then open Settings again.</p>`}`}
          <div class="st-try">
            <button type="button" class="btn ${testing && state === "listening" ? "speak on" : ""}" data-st="test" ${!picked || st.missing || busy || (testing && state !== "listening") ? "disabled" : ""}>${
              testing && state === "listening" ? `<span class="rec" aria-hidden="true"></span>Stop <span class="st-secs">${mmss(speak.now().seconds || 0)}</span>`
              : testing ? (state === "starting" ? "Starting…" : "Writing…") : `${MIC_ICON}Try it`}</button>
            <div class="st-meter ${testing && state === "listening" ? "live" : ""}" role="img" aria-label="How loud the microphone is"><i></i></div>
          </div>
          <small>${testing && state === "listening" ? "Say a sentence. The bar moves when this microphone hears you. Press Stop to see the words."
            : "Try it: say a sentence and watch the bar. If it stays still, this is not the microphone you are talking into."}</small>
          ${tried || ""}
          <small>The first time, Clips downloads a small speech model (about 480 MB, once, never while you are live). Until it has it, your words take a few seconds longer.</small>
        </section>
      </div>`;
    if (testing && state === "listening") box.querySelector(".st-meter").style.setProperty("--level", Math.round(Math.min(1, (speak.now().level || 0) * 1.6) * 100) + "%");
  }

  async function load() {
    st = await api().settings();
    paint();
  }
  box.addEventListener("click", async e => {
    const b = e.target.closest("[data-st]");
    if (!b || b.disabled) return;
    if (b.dataset.st === "close") box.close();
    else if (b.dataset.st === "test") {
      if (speak.state() === "listening") speak.finish();
      else { result = null; note = ""; speak.start("test"); }
    }
  });
  box.addEventListener("change", async e => {
    if (e.target.id !== "stMic") return;
    const r = await api().set_mic(e.target.value);
    result = r.ok ? null : {error: r.error};
    note = "";
    if (r.ok) st = r; else st = await api().settings();
    paint();
  });
  box.onclose = () => { if (speak.now() && speak.now().into === "test") speak.finish(false); box.innerHTML = ""; st = null; };

  // why: what sent the person here, such as a microphone that gave no sound.
  async function open(why = "") {
    note = why; result = null;
    $("video").pause(); $("videoB").pause();
    if (!box.open) box.showModal();
    await load();
  }
  const heard = (text, error = "") => { result = error ? {error} : {text}; paint(); };
  return {open, paint, heard};
})();
$("settingsBtn").onclick = () => settingsPanel.open();
