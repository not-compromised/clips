"use strict";
// The short on screen: its scores, note and buttons, the A/B pair, re-edit status, posting, and the
// line that says what to do next. Loaded before app.js, which holds the state, the list and the keys.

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
const noteBox = (note, hint) => `<div class="note-edit">
  <textarea class="note" data-field="note" aria-label="Note" ${picking && picking === sel ? "readonly" : ""} placeholder="${innerHeight < 640 ? "N: what to change" : hint || "N: what to change, what you liked"}">${esc(note)}</textarea>
  <select class="moment" aria-label="Mark this moment in the note" title="Pause and add a timed note (M)" ${picking && picking === sel ? "disabled" : ""}>
    <option value="" disabled selected>Mark (M)</option>
    <option>Use this as the hook</option>
    <option>Keep this for context</option>
    <option>Cut this part</option>
    <option>Fix the captions here</option>
    <option>Keep the reaction</option>
    <option value="custom">Write my own…</option>
  </select></div>`;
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
    ${it.version === 1 && (it.info.source || it.info.url) && !Object.keys(it.posted || {}).length ?
      `<div class="row ends"><button class="btn" data-act="experiment">${it.offlineCut === "Ready" ? "Compare full cut" : "Try another cut…"}</button>
      <span class="hint">${esc(it.offlineCut || "Your original stays saved")}</span></div>` : ""}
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
    <div class="row field"><textarea class="grow posttitle" data-field="postTitle" aria-label="YouTube title to paste" maxlength="100" placeholder="Type a YouTube title">${esc(shown(it, "postTitle", postTitle(it)) || "")}</textarea>
      <button class="btn ${redCopy(it) === "title" ? "primary" : ""}" data-act="copyTitle" ${!copyText(it, "copyTitle") && said(it) ? "hidden" : ""} aria-disabled="${!copyText(it, "copyTitle")}">Copy title${didCopy(it, "copyTitle") ? " ✓" : ""}</button>${
      said(it) ? `<button type="button" class="btn" data-act="useWords" ${copyText(it, "copyTitle") ? "hidden" : ""} title="Puts these words in the title: ${esc(words(said(it), 70))}">Use <span class="long">opening </span>words</button>` : ""}</div></div>
    <div class="pf"><div class="flabel">Caption</div>
    <textarea class="caption" data-field="caption" aria-label="Caption to paste">${esc(shown(it, "caption", it.caption))}</textarea></div>
    <div class="row">
      <button class="btn ${redCopy(it) === "caption" ? "primary" : ""}" data-act="copyCaption">Copy caption${didCopy(it, "copyCaption") ? " ✓" : ""}</button>
      <button class="btn ${redCopy(it) === "tiktok" ? "primary" : ""}" data-act="copyTikTok" title="Title and caption together, for TikTok's one box">Copy for TikTok${didCopy(it, "copyTikTok") ? " ✓" : ""}</button>
      <button class="btn" data-act="copyPath" title="Paste this into the upload window's file box">Copy file location</button>
      <button class="btn" data-act="reveal">Show file</button>
    </div>
    <div class="row">${toggles}${both}</div>
    ${errorIn(it, "post")}</div>`;
}

function fontPicker(info, off) {
  const fonts = ["Classic", "Apex", "Mochi", "Respawn"];
  const current = fonts.includes(info.caption_font) ? info.caption_font : "Classic";
  return `<div class="flabel">Caption font <span>choose one to remake this short</span></div>
    <div class="fonts" role="group" aria-label="Caption font">${fonts.map((font, i) =>
      `<button type="button" class="font-choice" data-font="${font}" aria-pressed="${font === current}"
        ${font === current ? "disabled" : off}><span style="background-position: 0 ${i * 100 / 3}%"></span>${font}</button>`).join("")}</div>`;
}

const myStyleRevision = info => parseInt((info.my_style || "0").split(" ")[0], 10) || 0;

// A short of a Twitch clip is made from the stream around the clip (shorts.fetch_clip): say what it took.
function footageNote(info) {
  const m = /\((\d+(?:\.\d+)?) s from before the clip, (\d+(?:\.\d+)?) s from after it\)/.exec(info.footage || "");
  if (!m) return "";
  const before = Number(m[1]), after = Number(m[2]);
  const took = [before >= 0.5 ? `${Math.round(before)} s from before the clip` : "", after >= 0.5 ? `${Math.round(after)} s from after it` : ""].filter(Boolean);
  const text = (info.footage || "").includes("the broadcast is gone from Twitch") ? "Twitch no longer has the stream around the clip, so this one is made from the clip itself."
    : took.length ? `More of the stream, for context: ${took.join(" and ")}.` : "Nothing in the stream around the clip was worth adding, so the short is the clip itself.";
  return `<div class="row"><span class="hint grow">${esc(text)}</span></div>`;
}

function fixBox(it) {
  if (it.pair || it.changes || finishing === it.key) return "";
  const info = it.info || {}, can = (info.url || info.source) && it.version === 1, busy = job(it.key);
  const off = busy ? `disabled title="${comparing(busy) ? "Wait for the comparison cut" : "Being remade now"}"` : "";
  const whole = (info.trimmed || "").startsWith("off");
  const inside = `
    ${it.version > 1 ? `<span class="hint">This version was made from an edit plan, so its big text and cuts can't be changed here. Write what to change in the note and send it for changes.</span>` : can ? `<div class="flabel">Big text on the video <span><span class="long">first 3 seconds · a change remakes it</span><span class="short">a change remakes it</span></span></div>
    <form class="row field retitle"><input class="grow" data-field="newtitle" maxlength="60" value="${esc(info.title || "")}" placeholder="None yet: type some" aria-label="Big text on the video">
      <button class="btn" ${off || 'aria-disabled="true"'}>${info.title ? "Change it" : "Add it"}</button>${
        info.title ? `<button type="button" class="btn" data-act="untitle" ${off}>${sure === it.key ? "Yes, remove it" : "Remove"}</button>` : ""}</form>` : `<span class="hint">No Twitch link or source file to remake this one from.</span>`}
    ${can && !it.sent ? fontPicker(info, off) : ""}
    ${can && !it.sent ? `<div class="flabel">Opening teaser <span>remakes the short</span></div>
      <div class="row"><span class="hint grow">${info.hook ? esc(info.hook) : "Pause on the action to show a 3-second preview first."}</span>
      <button class="btn" data-act="teaser" ${off}>Open from here</button>
      ${info.hook ? `<button class="btn" data-act="noTeaser" ${off}>Remove teaser</button>` : ""}</div>` : ""}
    ${can && !it.sent && !it.inMyStyle ? `<div class="flabel">My style <span>remakes the short</span></div>
      <div class="row"><span class="hint grow">${myStyleRevision(info) ? "Made with an earlier version of My style." : "Made before your current My style."} Its big text, trim and teaser stay.</span>
      <button class="btn" data-act="restyle" ${off}>Remake with My style</button></div>` : ""}
    ${it.version === 1 ? footageNote(info) : ""}
    ${trimmed(it) ? `<div class="row"><span class="hint grow">The program cut ${esc(trimmed(it))} where nothing happens.</span><button class="btn" data-act="untrim" ${off}>Put the cut back</button></div>` : ""}
    ${whole && can && !info.moment ? `<div class="row"><span class="hint grow">This one keeps the whole clip.</span><button class="btn" data-act="retrim" ${off}>Trim the dull start</button></div>` : ""}
    ${errorIn(it, "fix")}
    <div class="row foot">
      ${info.url ? `<button class="btn quiet" data-act="copyLink">Copy Twitch link</button>` : ""}
      ${it.sent ? "" : `<button class="btn quiet" data-act="reveal">Show file</button>
      <button class="btn quiet" data-act="aside" ${off || `title="Moves it to the 'set aside' folder. Nothing is deleted."`}>Set aside</button>`}
    </div>`;
  if (it.sent && it.version > 1) return "";
  const what = it.sent ? `Fix it: big text on the video${trimmed(it) ? ", trimmed part" : ""}` : `More: ${it.version > 1 ? "" : `caption font, teaser, big text${trimmed(it) ? ", trim" : ""}, `}show file, set aside`;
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
  $("veil").textContent = !busy ? "" : comparing(busy) ? `Making a comparison cut: ${busy.line}. This short stays as it is.`
    : `Remaking this short: ${busy.line}. This is still the old one.`;
  const sig = JSON.stringify([armed && armed.key === it.key ? armed.label : "", it.key, it.name, it.file, it.sent, it.posted, it.info, it.reedit, it.talk, it.pair && it.pair.map(p => [p.name, full(p.scores)]),
    it.offlineCut, it.changes, it.rounds.length, finishing === it.key, side, !!busy, where(it), scoresOpen === it.key, it.seconds, panelError, sure, fixOpen === it.key,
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
  const silent = (it.pair || [it]).filter(p => p.info?.said === "(no speech found)");
  const missing = !it.sent && !it.changes && silent.length
    ? `<span class="chip warn" title="Check for missed speech. Use Mark to flag a line.">No captions${it.pair ? " on " + silent.map(p => esc(p.label)).join(" + ") : ""}</span>` : "";
  const more = said(it) && (info.title || said(it).length > 60);
  const head = `<div class="head">
    <div class="htop"><h2>${esc(nameOf(it) + numbered(it))}</h2>${it.id ? `<button type="button" class="btn quiet idbtn" data-act="copyId" title="Copy this short's ID, to tell an agent which clip to work on">${esc(it.id)} · Copy ID</button>` : ""}</div>
    <div class="meta"><span class="place">${STEP[where(it)]}${at ? ` · ${at}` : ""}</span><span>${esc(meta || it.name)}</span>${missing}${
      it.sent ? `<span class="chip ov">Overall ${esc((it.finalScores.Overall || it.scores.Overall) ?? "–")}</span>` : ""}${
      more ? `<details class="said" ${saidOpen ? "open" : ""}><summary><span class="long">All that is said</span><span class="short">What's said</span></summary><p>“${esc(said(it))}”</p></details>` : ""}${
      !it.pair && it.version > 1 && changesList(info).length ? `<details class="said" ${roomy() ? "open" : ""}><summary><span class="long">${info.profile ? "What changed" : "What T3 changed"}</span><span class="short">Changes</span> (${changesList(info).length})</summary><ul class="changes">${changesList(info).map(c => `<li>${esc(c)}</li>`).join("")}</ul></details>` : ""}</div>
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
  renderTop(); renderStrip(); renderJobs(); renderList(); renderShort(force); renderActivity(); renderWW(force); renderVideos(force);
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
  if (!restored) { restored = true; draftsBack().then(() => refresh(true)); }  // once the shorts are known: last time's unsaved words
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
