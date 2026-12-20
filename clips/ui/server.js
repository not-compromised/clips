"use strict";
// Make new shorts on: this PC or my server. The line from the server is kept in Credential Manager.
const maker = (() => {
  const box = $("maker");
  let pasting = false;
  const m = () => S.maker || {where: "pc", configured: false, state: "never", line: "", warnings: []};
  const message = (text, kind = "") => { const el = $("svMessage"); if (el) { el.textContent = text; el.className = kind === true ? "sv-alert" : kind; } };

  function render() {
    const now = m(), onServer = now.where === "server";
    const showPaste = pasting || onServer;
    box.innerHTML = `<form method="dialog" class="sv" autocomplete="off">
      <div class="sv-top"><h2 id="svTitle">Make new shorts on</h2><button class="btn quiet" value="close">Close (Esc)</button></div>
      <p class="sv-sub">Where new Twitch clips become shorts. Judging, re-edits, Compare cuts and dropped videos stay on this PC either way.</p>
      <div class="sv-choices" role="radiogroup" aria-label="Make new shorts on">
        <button type="button" role="radio" aria-checked="${!onServer}" data-sv="pc"><b>This PC</b><small>Makes them here, under your Editing while live setting.</small></button>
        <button type="button" role="radio" aria-checked="${onServer}" data-sv="server"><b>My server</b><small>Your server makes them, so this PC never slows your stream or game. This PC only fetches them.</small></button>
      </div>
      ${onServer && now.line ? `<p class="sv-state ${now.state === "ok" ? "" : "sv-alert"}" role="status">${esc(now.line)}</p>` : ""}
      ${onServer && now.warnings.length ? `<ul class="sv-warn">${now.warnings.map(w => `<li>${esc(w)}</li>`).join("")}</ul>` : ""}
      ${showPaste ? `<div class="sv-paste">
        <label for="svLine">${now.configured ? "Paste a new line from your server" : "Paste the line from your server"}</label>
        <div class="sv-row"><input id="svLine" type="password" spellcheck="false" placeholder="clips-server https://… (the line its install printed)">
        <button type="button" class="btn primary" data-sv="connect">Connect</button></div>
        <small>Your server's install prints this line. It is kept in Windows Credential Manager, never in a file.</small>
      </div>` : ""}
      <p id="svMessage" role="status"></p>
    </form>`;
  }

  async function act(what) {
    if (what === "connect") {
      const input = $("svLine");
      message("Connecting…");
      const r = await api().connect_server(input.value);
      if (!r.ok) return message(r.error, true);
      input.value = "";
      pasting = false;
      await refresh(true);
      render();
      message(r.message, "sv-ok");
      return;
    }
    if (what === "server" && !m().configured) {
      pasting = true;
      render();
      message("Paste the line from your server, then press Connect.");
      $("svLine").focus();
      return;
    }
    const r = await api().make_on(what);
    if (!r.ok) return message(r.error, true);
    pasting = false;
    await refresh(true);
    render();
    message(r.note || (what === "server" ? "New shorts are made on your server." : "New shorts are made on this PC."), r.note ? true : "sv-ok");
  }

  box.addEventListener("click", e => {
    const b = e.target.closest("[data-sv]");
    if (!b) return;
    b.disabled = true;
    act(b.dataset.sv).finally(() => { b.disabled = false; });
  });
  box.addEventListener("keydown", e => { if (e.key === "Enter" && e.target.id === "svLine") { e.preventDefault(); act("connect"); } });
  box.addEventListener("close", () => { pasting = false; box.innerHTML = ""; });

  function open() { pasting = false; render(); box.showModal(); }
  return {open};
})();
