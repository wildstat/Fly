"use strict";
/* The view for designing an experiment. Every control is always there. What the design can tell apart is shown before its table is
   made, by the same report that Evaluate design shows afterwards. The report changes only when a button is pressed or a setting is
   written. Fly makes the design; this file only asks for it. */

const DESIGN_TYPES = [["full_factorial_design", "Full factorial", "Every combination of the settings"],
  ["fractional_factorial_design", "Fractional factorial", "A part of the combinations, for many factors with two settings each"],
  ["central_composite", "Central composite", "A factorial with axial points, to find how the response bends"],
  ["box_behnken", "Box-Behnken", "Three settings for each factor, and never all at an extreme together"]];
const FRACTION_RUNS = [4, 8, 16, 32, 64, 128];
const AXIAL_PLACES = [["rotatable", "Rotatable", "Outside the low and high, for equally precise predictions in every direction"],
  ["face", "On the faces", "At the low and high, so that no setting goes further"],
  ["orthogonal_blocks", "For the blocks", "Where the blocks don't affect the estimates. Needs at least 2 blocks"]];
const isSurface = type => ["central_composite", "box_behnken"].includes(type);

const newSeed = () => Math.floor(Math.random() * 1e6);
const draft = { type: "full_factorial_design", runs: null, axial: "rotatable", replicates: 1, centers: { factorial: 0, surface: 4 }, blocks: 1,
  responses: "Response", random_order: true, seed: newSeed(), name: "Experiment",
  factors: ["Factor 1", "Factor 2", "Factor 3"].map(name => ({ name, continuous: true, settings: "-1, 1", units: "" })) };
let designKey = "", designAsked = 0, designReady = false, sizesKey = "", resolutions = {};

const splitList = x => x.split(",").map(y => y.trim()).filter(Boolean);
const centersOf = () => draft.centers[isSurface(draft.type) ? "surface" : "factorial"];

/* The function of Fly that makes this design, and its settings. Those that are as usual are left out. */
function designRequest() {
  const factors = {}, units = {};
  for (const f of draft.factors) {
    const name = f.name.trim(), settings = splitList(f.settings);
    if (!name) throw new Error("Give every factor a name, or remove it.");
    if (name in factors) throw new Error(`There are two factors called ${name}.`);
    const wrong = f.continuous && settings.find(x => !Number.isFinite(Number(x)));
    if (wrong) throw new Error(`"${wrong}" is not a number. Write the settings of ${name} with commas between them, such as 150, 200. If they are names, press Groups.`);
    factors[name] = f.continuous ? settings.map(Number) : settings;
    if (f.units.trim()) units[name] = f.units.trim();
  }
  const surface = isSurface(draft.type), settings = { factors };
  if (surface && draft.type !== "central_composite") settings.design = draft.type;
  if (draft.type === "fractional_factorial_design") {
    if (!draft.runs) throw new Error("Press the number of runs for the fraction on the left. More runs give a higher resolution.");
    settings.runs = draft.runs;
  }
  if (draft.type === "central_composite" && draft.axial !== "rotatable") settings.axial = draft.axial;
  const responses = splitList(draft.responses);
  if (responses.join() !== "Response") settings.responses = responses.length === 1 ? responses[0] : responses;
  if (draft.replicates !== 1) settings.replicates = draft.replicates;
  if (centersOf() !== (surface ? 4 : 0)) settings.center_points = centersOf();
  if (draft.blocks !== 1) settings.blocks = draft.blocks;
  if (Object.keys(units).length) settings.units = units;
  if (draft.random_order) settings.seed = draft.seed; else settings.random_order = false;
  settings.name = draft.name.trim() || "Experiment";
  return { design: surface ? "response_surface_design" : draft.type, settings };
}

function changeDesign(changes) { Object.assign(draft, changes); say(""); drawDesign(); }

function drawDesign() {
  const side = $("design-side");
  if (!side.childElementCount) buildDesign(side);
  drawDesignFactors();
  for (const b of side.querySelectorAll("[data-type]")) b.setAttribute("aria-pressed", b.dataset.type === draft.type);
  for (const b of side.querySelectorAll("[data-axial]")) b.setAttribute("aria-pressed", draft.type === "central_composite" && b.dataset.axial === draft.axial);
  for (const b of side.querySelectorAll("[data-order]")) b.setAttribute("aria-pressed", b.dataset.order === String(draft.random_order));
  for (const b of side.querySelectorAll("[data-runs]")) {
    const resolution = resolutions[b.dataset.runs];
    b.setAttribute("aria-pressed", draft.type === "fractional_factorial_design" && +b.dataset.runs === draft.runs);
    b.querySelector("small").textContent = resolution ?? "–";
    b.title = resolution ? `${b.dataset.runs} runs, resolution ${resolution}` : `There is no standard fraction with ${b.dataset.runs} runs for ${draft.factors.length} factors`;
  }
  const shown = { "design-replicates": draft.replicates, "design-centers": centersOf(), "design-blocks": draft.blocks, "design-seed": draft.seed,
    "design-responses": draft.responses, "design-name": draft.name, "design-axial": typeof draft.axial === "number" ? draft.axial : "" };
  for (const [id, x] of Object.entries(shown)) if (document.activeElement !== $(id)) $(id).value = x;
  updateSizes();
  updateDesign();
}

function buildDesign(side) {
  const row = (label, ...parts) => h("div", { className: "row", role: "group", "aria-label": label }, h("span", { className: "label" }, label), parts);
  const whole = (id, label, set) => {
    const box = h("input", { id, "aria-label": label, inputMode: "numeric", onchange: () => {
      const x = Number(box.value);
      if (!box.value.trim() || !Number.isInteger(x) || x < 0) return say(`${label} needs a whole number.`);
      set(x);
    } });
    return box;
  };
  const words = (id, label, key) => { const box = h("input", { id, className: "wide", "aria-label": label, spellcheck: false, onchange: () => changeDesign({ [key]: box.value }) }); return box; };
  const axial = h("input", { id: "design-axial", "aria-label": "Distance of the axial points", placeholder: "1.5", onchange: () => {
    if (!axial.value.trim()) return changeDesign({ axial: "rotatable" });
    if (!(Number(axial.value) > 0)) return say("Write a distance above 0, where the low and high are at 1.");
    changeDesign({ type: "central_composite", axial: Number(axial.value) });
  } });
  side.replaceChildren(
    row("Type", ...DESIGN_TYPES.map(([k, label, about]) => h("button", { type: "button", "data-type": k, title: about, onclick: () => changeDesign({ type: k }) }, label))),
    h("table", { id: "design-factors" }, h("caption", {}, "Factors. Write the settings with commas between them: the low and high, or the names of groups."),
      h("thead", {}, h("tr", {}, ["Name", "Treat it as", "Settings", "Units", ""].map(x => h("th", { scope: "col" }, x)))), h("tbody", {})),
    h("div", { className: "row" }, h("button", { type: "button", onclick: () => {
      let n = draft.factors.length + 1;
      while (draft.factors.some(f => f.name === `Factor ${n}`)) n++;
      changeDesign({ factors: [...draft.factors, { name: `Factor ${n}`, continuous: true, settings: "-1, 1", units: "" }] });
    } }, "Add factor")),
    row("Runs of a fraction", ...FRACTION_RUNS.map(n => h("button", { type: "button", className: "size", "data-runs": n, "aria-label": `${n} runs`,
      onclick: () => resolutions[n] ? changeDesign({ type: "fractional_factorial_design", runs: n }) : say(`There is no standard fraction with ${n} runs for ${draft.factors.length} factors.`) }, String(n), h("small", {})))),
    row("Axial points", ...AXIAL_PLACES.map(([k, label, about]) => h("button", { type: "button", "data-axial": k, title: about,
      onclick: () => changeDesign({ type: "central_composite", axial: k }) }, label)), h("span", { className: "label" }, "or at"), axial),
    h("div", { className: "row" }, h("label", { className: "label", htmlFor: "design-replicates" }, "Replicates"), whole("design-replicates", "Replicates", x => changeDesign({ replicates: x })),
      h("label", { className: "label", htmlFor: "design-centers" }, "Center points in each block"),
      whole("design-centers", "Center points", x => changeDesign({ centers: { ...draft.centers, [isSurface(draft.type) ? "surface" : "factorial"]: x } })),
      h("label", { className: "label", htmlFor: "design-blocks" }, "Blocks"), whole("design-blocks", "Blocks", x => changeDesign({ blocks: x }))),
    row("Order of the runs", ...[[true, "Random"], [false, "Standard"]].map(([k, label]) => h("button", { type: "button", "data-order": k, onclick: () => changeDesign({ random_order: k }) }, label)),
      h("label", { className: "label", htmlFor: "design-seed" }, "Seed"), whole("design-seed", "Seed", x => changeDesign({ seed: x })),
      h("button", { type: "button", onclick: () => changeDesign({ seed: newSeed() }) }, "New seed")),
    h("div", { className: "row" }, h("label", { className: "label", htmlFor: "design-responses" }, "Responses"), words("design-responses", "Responses", "responses"),
      h("label", { className: "label", htmlFor: "design-name" }, "Table name"), words("design-name", "Table name", "name")),
    h("div", { className: "row" }, h("button", { type: "button", className: "main", id: "make-design", onclick: makeDesign }, "Make the table")));
}

let factorsKey = "";
function drawDesignFactors() {
  const key = JSON.stringify(draft.factors);
  if (key === factorsKey) return;
  const before = document.activeElement, body = $("design-factors").querySelector("tbody");
  const spot = body.contains(before) ? before.getAttribute("aria-label") : null;
  factorsKey = key;
  const change = (i, changes) => changeDesign({ factors: draft.factors.map((f, k) => k === i ? { ...f, ...changes } : f) });
  body.replaceChildren(...draft.factors.map((f, i) => {
    const box = (what, k, more = {}) => { const b = h("input", { value: f[k], "aria-label": `${what} of factor ${i + 1}`, spellcheck: false, onchange: () => change(i, { [k]: b.value }), ...more }); return b; };
    const kind = (on, label) => h("button", { type: "button", pressed: f.continuous === on, "aria-label": `Treat factor ${i + 1} as ${label.toLowerCase()}`, onclick: () => change(i, { continuous: on,
      // the settings that a new factor starts with make sense for only one of the two
      settings: f.settings === "-1, 1" && !on ? "A, B" : f.settings === "A, B" && on ? "-1, 1" : f.settings }) }, label);
    return h("tr", {}, h("td", {}, box("Name", "name")), h("td", { className: "kind" }, kind(true, "Continuous"), " ", kind(false, "Groups")),
      h("td", {}, box("Settings", "settings")), h("td", { className: "units" }, box("Units", "units")),
      h("td", { className: "remove" }, h("button", { type: "button", "aria-label": `Remove factor ${i + 1}`,
        onclick: () => draft.factors.length > 1 ? changeDesign({ factors: draft.factors.filter((_, k) => k !== i) }) : say("A design needs at least one factor.") }, "Remove")));
  }));
  if (spot) body.querySelector(`[aria-label="${spot}"]`)?.focus();
}

/* The resolution that each number of runs gives, for the buttons. */
async function updateSizes() {
  const n = draft.factors.length, key = String(n);
  if (key === sizesKey) return;
  sizesKey = key;
  let found = {};
  if (n >= 3 && n <= 15) {
    try {
      const made = await api("designs/fractional_factorial_sizes", { factors: n });
      found = Object.fromEntries(made.rows.map(r => [r[0], r[2]]));
    } catch (e) { sizesKey = ""; return say(e.message); }
  }
  if (key !== sizesKey) return;   // another factor came or went meanwhile
  resolutions = found;
  if (draft.runs && !resolutions[draft.runs]) draft.runs = null;
  drawDesign();
}

/* Ask Fly for the report if anything has changed. Problems go in place of the report. */
async function updateDesign() {
  let request;
  const start = text => { designReady = false; $("design-report").replaceChildren(h("p", { className: "start" }, text)); $("design-code").value = ""; };
  try { request = { ...designRequest(), dark: darkMode.matches }; }
  catch (e) { designKey = ""; designAsked++; return start(e.message); }
  const key = JSON.stringify(request);
  if (key === designKey) return;
  designKey = key;
  const turn = ++designAsked;
  busy++;
  try {
    const made = await api("draw_design", request);
    if (turn !== designAsked) return;
    designReady = true;
    const page = new DOMParser().parseFromString(made.html, "text/html"), box = $("design-report"), top = box.scrollTop;
    box.replaceChildren(...page.body.childNodes);
    box.scrollTop = top;
    $("design-code").value = made.code;
  } catch (e) {
    if (turn === designAsked) start(e.message);
  } finally { busy--; }
}
darkMode.addEventListener("change", () => { if (looking === "design") updateDesign(); });

function makeDesign() {
  return attempt(async () => {
    const { design, settings } = designRequest();
    const made = await api(`designs/${design}`, settings);
    await refresh();
    show(made.variable);
    look("data");
    say(`${made.name} was made with ${made.rows} runs. Do them in this order, and type the results beside them.`, true);
  });
}

$("copy-design").addEventListener("click", () => attempt(async () => {
  if (!designReady) throw new Error("There is no design yet.");
  await navigator.clipboard.writeText($("design-code").value);
  say("Code copied.", true);
}));
