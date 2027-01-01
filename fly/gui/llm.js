"use strict";
/* The LLM panel. It shows one of three things: the conversation with every step the LLM takes, everything sent to it,
   or the settings: which LLM, its key and what it can see.
   The LLM itself is talked to by Fly, not by this page, which only shows how it is going. */

const LLM_SHARE = { names: "Names only", results: "Names and results" };
const LLM_ASK = { saving: "Before saving or closing", every_step: "Before every step" };
const LLM_STATES = { running: "Running", waiting: "Waiting for you", done: "Done", failed: "Did not finish", refused: "Not run" };

let llm = null, llmText = "", llmOpen = false, llmView = "conversation";
let llmFinished = null;   // how many events were finished with when last looked at

const llmParts = {
  settings: h("div", { id: "llm-settings" }),
  about: h("div", { id: "llm-about", className: "row" }),
  log: h("div", { id: "llm-log", tabIndex: 0, role: "log", "aria-label": "Conversation" }),
  request: h("textarea", { id: "llm-request", "aria-label": "What to do", placeholder: "Write what you want done, such as: compare body mass between the species" }),
  key: h("input", { id: "llm-key", type: "password", autocomplete: "off", spellcheck: false, "aria-label": "Key" }),
  model: h("input", { id: "llm-model", spellcheck: false, "aria-label": "Another model", placeholder: "another model's name" }),
  ask: h("button", { type: "button", className: "main", onclick: () => askLLM() }, "Ask"),
  stop: h("button", { type: "button", onclick: () => llmSend("stop") }, "Stop"),
  fresh: h("button", { type: "button", onclick: () => llmSend("new") }, "New conversation"),
  talk: h("button", { type: "button", onclick: () => lookLLM("conversation") }, "Conversation"),
  sent: h("button", { type: "button", onclick: () => lookLLM("sent") }, "Everything sent"),
  set: h("button", { type: "button", onclick: () => lookLLM("settings") }, "LLM settings"),
};
llmParts.actions = h("div", { className: "row" }, llmParts.ask, llmParts.stop, llmParts.fresh);
$("llm").append(h("div", { id: "llm-views", className: "row" }, llmParts.talk, llmParts.sent, llmParts.set, h("span", { id: "llm-state", role: "status" })),
  llmParts.settings, llmParts.about, llmParts.log, llmParts.request, llmParts.actions);
llmParts.request.addEventListener("keydown", e => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); askLLM(); } });
llmParts.key.addEventListener("keydown", e => { if (e.key === "Enter") saveKey(); });
llmParts.model.addEventListener("keydown", e => { if (e.key === "Enter") useModel(); });

function toggleLLM() {
  llmOpen = !llmOpen;
  $("llm").hidden = !llmOpen;
  draw();
  if (llmOpen) attempt(async () => {
    await followLLM();
    lookLLM(!llm.key && llm.state === "ready" ? "settings" : "conversation");   // nothing can be asked without a key
    (llmView === "settings" ? llmParts.key : llmParts.request).focus();
  });
}

const llmSend = (what, body = {}) => attempt(async () => { await seeLLM(await api("llm/" + what, body)); return true; });
const llmChoose = choice => llmSend("settings", choice);

async function askLLM() {
  const request = llmParts.request.value;
  if (!request.trim()) return say("Write what you want done first.");
  llmView = "conversation";
  if (await llmSend("ask", { request })) llmParts.request.value = "";
}

async function saveKey() {
  if (!llmParts.key.value.trim()) return say("Paste the key first.");
  if (await llmSend("key", { provider: llm.provider, key: llmParts.key.value })) llmParts.key.value = "";
}

async function useModel() {
  if (!llmParts.model.value.trim()) return say("Write the model's name first.");
  if (await llmChoose({ model: llmParts.model.value })) llmParts.model.value = "";
}

function lookLLM(at) { llmView = at; drawLLMButtons(); attempt(drawLog); }

const followLLM = async () => seeLLM(await api("llm"));

/* Take in the news. Steps that have finished since last time may have changed the tables, or made a table or graph to show. */
async function seeLLM(fresh) {
  const text = JSON.stringify(fresh), first = llm === null;
  if (text === llmText) return;
  llm = fresh; llmText = text;
  const over = e => e.kind !== "step" || !["running", "waiting"].includes(e.state);
  let finished = llm.events.findIndex(e => !over(e));
  if (finished < 0) finished = llm.events.length;
  const news = first || finished < llmFinished ? [] : llm.events.slice(llmFinished, finished).filter(e => e.kind === "step");
  llmFinished = finished;
  drawLLM();
  await drawLog();
  if (!news.length) return;
  await refresh();
  const open = x => state.tables.some(t => t.variable === x);
  const made = news.flatMap(e => e.new_tables).filter(open).at(-1);
  const seen = news.filter(e => [e.graph, e.analysis].some(x => x && open(x.table))).at(-1);
  if (seen?.graph) openGraph(seen.graph.table, seen.graph.settings);
  else if (seen) openAnalysis(seen.analysis);
  else if (made && looking === "data") show(made);
}

function drawLLM() {
  const p = llm.providers.find(x => x.name === llm.provider), idle = llm.state === "ready";
  const row = (label, ...parts) => h("div", { className: "row" }, h("span", { className: "label" }, label), parts.flat());
  const button = (label, on, go, title = "") => h("button", { type: "button", pressed: on, disabled: !idle, title, onclick: go }, label);
  const explain = (list, name) => catalogue[list].find(x => x.name === name).description;
  const own = p.models.every(m => m.name !== llm.model);
  llmParts.key.placeholder = llm.key ? "paste another key to replace it" : `paste your key from ${p.company}`;
  llmParts.key.disabled = llmParts.model.disabled = !idle;
  const typing = [llmParts.key, llmParts.model].find(x => x === document.activeElement);
  llmParts.settings.replaceChildren(
    row("Provider", llm.providers.map(x => button(`${x.title} (${x.company})`, x === p, () => llmChoose({ provider: x.name })))),
    row("Model", p.models.map(m => button(m.title, m.name === llm.model, () => llmChoose({ model: m.name }), `${m.name}\n${m.note}`)),
      own && button(llm.model, true, () => {}), llmParts.model, h("button", { type: "button", disabled: !idle, onclick: useModel }, "Use")),
    row("Key", llmParts.key, h("button", { type: "button", disabled: !idle, onclick: saveKey }, "Save key"),
      h("button", { type: "button", disabled: !idle || !["password store", "memory"].includes(llm.key), onclick: () => llmSend("key", { provider: p.name, key: "" }) }, "Remove key")),
    h("p", { id: "llm-key-state" }, llm.key ? llm.key_note
      : [`${p.title} needs a key, and ${p.company} charges for its use. `, h("a", { href: p.key_page, target: "_blank", rel: "noopener noreferrer" }, "Get a key")]),
    row(`${p.title} sees`, Object.keys(LLM_SHARE).map(x => button(LLM_SHARE[x], x === llm.share, () => llmChoose({ share: x }), explain("llm_share", x)))),
    h("p", { id: "llm-share" }, `Sent to ${p.company}: your requests. ${explain("llm_share", llm.share)}.`),
    row("Ask me", Object.keys(LLM_ASK).map(x => button(LLM_ASK[x], x === llm.ask_first, () => llmChoose({ ask_first: x }), explain("llm_ask_first", x)))));
  typing?.focus();
  const model = p.models.find(m => m.name === llm.model)?.title ?? llm.model;
  llmParts.about.replaceChildren(...llm.key ? [`${p.title}, model ${model}, sees ${LLM_SHARE[llm.share].toLowerCase()}.`]
    : [`${p.title} needs a key. `, h("button", { type: "button", onclick: () => { lookLLM("settings"); llmParts.key.focus(); } }, "Enter a key")]);
  drawLLMButtons();
}

function drawLLMButtons() {
  const idle = llm.state === "ready";
  llmParts.ask.disabled = llmParts.fresh.disabled = !idle;
  llmParts.stop.disabled = idle;
  llmParts.talk.setAttribute("aria-pressed", llmView === "conversation");
  llmParts.sent.setAttribute("aria-pressed", llmView === "sent");
  llmParts.set.setAttribute("aria-pressed", llmView === "settings");
  llmParts.settings.hidden = llmView !== "settings";
  for (const part of ["about", "log", "request", "actions"]) llmParts[part].hidden = llmView === "settings";
  $("llm-state").textContent = idle ? "" : llm.stopping ? "Stopping..." : llm.state === "waiting" ? "Waiting for you" : "Working...";
}

async function drawLog() {
  const log = llmParts.log, end = log.scrollHeight - log.scrollTop - log.clientHeight < 40;
  if (llmView === "sent") {
    const { text } = await api("llm/sent");
    if (llmView === "sent") log.replaceChildren(h("pre", {}, text || "Nothing has been sent in this conversation."));
    return;
  }
  const title = llm.providers.find(x => x.name === llm.provider).title;
  const answer = (e, agree) => llmSend("answer", { step: e.number, agree });
  log.replaceChildren(...llm.events.map(e => e.kind !== "step"
    ? h("div", { className: "said " + e.kind }, h("strong", {}, { request: "You", reply: title, problem: "Problem" }[e.kind]), h("div", {}, e.text))
    : h("div", { className: "said step " + e.state }, h("strong", {}, `${title}'s step: ${LLM_STATES[e.state]}`), h("div", {}, e.purpose), h("pre", { className: "code" }, e.script),
      e.output && h("pre", { className: "shown" }, e.output), e.error && h("div", { className: "error" }, e.error),
      e.state === "waiting" && h("div", { className: "question" }, h("div", {}, e.reasons.join(" ")),
        h("button", { type: "button", className: "main", onclick: () => answer(e, true) }, "Run this step"), " ",
        h("button", { type: "button", onclick: () => answer(e, false) }, "Don't run it")))));
  if (end) log.scrollTop = log.scrollHeight;
}

/* Look often while the LLM is working, and now and then otherwise, as other programs can ask it too. */
let llmLooked = 0;
setInterval(async () => {
  if (!llmOpen || document.hidden || llm?.state === "ready" && Date.now() - llmLooked < 2000) return;
  llmLooked = Date.now();
  await followLLM().catch(() => {});
}, 400);
