"use strict";
/* The views that have a model: the linear model, with one Y and several X, and the evaluation of a design, with its factors.
   Both choose which squares and interactions are in the model. They are among the ANALYSES, so analysis.js shows their columns and
   report. The controls are the same whatever is chosen. */

ANALYSES.linear_model = { model: "x", alone: ["y"],
  places: [["y", "Y"], ["x", "X"], ["squares", "X²"], ["interactions", "X × X"]], extra: ["squares", "interactions"], predict: true,
  usual: { y: null, x: [], interactions: [], squares: [], compare_groups_with: "mean", predict: {} },
  caption: "Press to use a column, and again to take it off. Y takes one, the others several.",
  start: "Press Y beside the column to explain, and X beside each column that may explain it." };

ANALYSES.evaluate_design = { model: "factors", alone: ["block", "response"],
  places: [["factors", "Factor"], ["squares", "X²"], ["interactions", "X × X"], ["block", "Block"], ["response", "Response"]],
  extra: ["squares", "interactions", "block", "response"],
  usual: { factors: [], interactions: [], squares: [], block: null, response: null, high_correlation: 0.5 },
  begin: () => table().design && { ...structuredClone(ANALYSES.evaluate_design.usual), ...designModel(table().design, "factors") },
  caption: "Press to use a column, and again to take it off. Block and Response take one. With a Response, only the runs that have one are used.",
  start: "Press Factor beside each column that is a factor of the experiment." };

let firstOfPair = null;   // the first column of an interaction, until the second is pressed

const samePair = (a, b) => a.includes(b[0]) && a.includes(b[1]);
const isAmount = name => column(name)?.measure === "continuous";
const inModel = s => s[modelOf()];   // the columns whose squares and interactions can be in the model
const everyPair = x => x.flatMap((a, i) => x.slice(i + 1).map(b => [a, b]));

/* The model that a design was made for, as settings of a view. */
function designModel(design, place) {
  const factors = Object.keys(design.factors);
  return { [place]: factors, interactions: design.interactions === "all" ? everyPair(factors) : structuredClone(design.interactions),
    squares: design.squares === "all" ? factors : [...design.squares], ...(place === "factors" ? { block: design.block } : {}) };
}

/* For a design made in Fly, what is the same as in the design is left out. */
function evaluationSettings(s) {
  const design = table().design, { factors, block, interactions, squares, ...rest } = s, few = shortSettings("evaluate_design", s);
  const own = design && designModel(design, "factors"), same = (a, b) => a.length === b.length && a.every(x => b.some(y => Array.isArray(x) ? samePair(x, y) : x === y));
  const all = few.interactions && factors.length > 2 && interactions.length === everyPair(factors).length ? { interactions: "all" } : {};
  if (squares.length > 1 && squares.length === factors.filter(isAmount).length) all.squares = "all";   // Fly leaves out those that can't be estimated
  if (!own || own.block !== block || !same(factors, own.factors)) return { ...few, ...all };
  const { factors: _, block: __, ...left } = { ...few, ...all };
  for (const k of ["interactions", "squares"]) { if (same(s[k], own[k])) delete left[k]; else left[k] ??= []; }
  return left;
}

/* The settings of a model that a command made, with "all" written out. */
function openModel(name, settings) {
  const { model, usual } = ANALYSES[name], s = { ...structuredClone(usual), ...settings };
  for (const k of [model, "squares"]) if (s[k] !== "all") s[k] = list(s[k]);
  if (s.squares === "all") s.squares = s[model].filter(isAmount);
  if (s.interactions === "all") s.interactions = everyPair(s[model]);
  if (usual.predict) s.predict = Object.fromEntries(Object.entries(s.predict ?? {}).map(([k, x]) => [k, list(x)]));
  firstOfPair = null;
  return s;
}

/* Every part of the model uses only its own columns, which may have been taken off, deleted or renamed. */
function tidyModel(s) {
  const own = inModel(s);
  s.squares = s.squares.filter(x => own.includes(x));
  s.interactions = s.interactions.filter(p => p.every(x => own.includes(x)));
  if (s.predict) s.predict = Object.fromEntries(Object.entries(s.predict).filter(([x]) => own.includes(x)));
  if (firstOfPair && !own.includes(firstOfPair)) firstOfPair = null;
}

/* A square or an interaction puts its columns in the model as well, and taking a column out takes everything made from it out. */
function useInModel(place, name) {
  const { model, alone } = ANALYSES[looking], s = settingsOf(), own = s[model], first = firstOfPair;
  const withIt = { [model]: own.includes(name) || name === null ? own : [...own, name] };
  for (const k of alone) if (s[k] === name) withIt[k] = null;   // a column has one place at a time
  if (place !== "interactions" || name === null) firstOfPair = null;
  if (alone.includes(place)) {
    const off = s[place] === name;
    return changeAnalysis({ ...withIt, [model]: own.filter(k => k !== name), [place]: off ? null : name });
  }
  if (name === null) return changeAnalysis({ [place]: [] });
  if (place === model) return changeAnalysis({ ...withIt, [model]: own.includes(name) ? own.filter(k => k !== name) : withIt[model] });
  if (place === "squares") {
    if (!isAmount(name)) return say(`${name} is treated as groups, which have no square.`);
    return changeAnalysis({ ...withIt, squares: s.squares.includes(name) ? s.squares.filter(k => k !== name) : [...s.squares, name] });
  }
  if (first === null || first === name) {
    firstOfPair = first === name ? null : name;
    return changeAnalysis(withIt);
  }
  const pair = [first, name], there = s.interactions.some(p => samePair(p, pair));
  firstOfPair = null;
  changeAnalysis({ ...withIt, interactions: there ? s.interactions.filter(p => !samePair(p, pair)) : [...s.interactions, pair] });
}

function showModelColumns(box, s) {
  for (const b of box.querySelectorAll("button[data-use]")) {
    const { use, name } = b.dataset;
    const chosen = use === "interactions" ? [...s.interactions.flat(), firstOfPair].filter(Boolean) : use === "predict" ? Object.keys(s.predict) : list(s[use]);
    b.setAttribute("aria-pressed", name ? chosen.includes(name) : !chosen.length);
    b.classList.toggle("first", use === "interactions" && !!name && name === firstOfPair);
  }
  for (const i of box.querySelectorAll(".predict")) if (document.activeElement !== i) i.value = (s.predict[i.dataset.name] ?? []).map(writeValue).join(", ");
}

const writeValue = x => typeof x === "string" && x.includes(",") ? `"${x}"` : String(x);

/* The place to type values of a column to predict at. Several are separated by commas, and quotes hold one with a comma. */
function predictBox(c) {
  const box = h("input", { className: "predict", "data-name": c.name, "aria-label": `Predict at: ${c.name}`, spellcheck: false, autocomplete: "off",
    title: "Values to predict Y for, such as 20, 40. If one column has values, the others are at about their mean, or in each group.", onchange: () => {
      const parts = [...box.value.matchAll(/"([^"]*)"|[^,]+/g)].map(m => (m[1] ?? m[0]).trim()).filter(x => x !== ""), { ...predict } = settingsOf().predict;
      const values = c.type === "number" ? parts.map(Number) : parts, wrong = parts.find((x, i) => c.type === "number" && !Number.isFinite(values[i]));
      if (wrong !== undefined) return say(`"${wrong}" is not a number. Write several values with commas between them, such as 1.5, 2.`);
      if (values.length && !settingsOf().x.includes(c.name)) { box.value = ""; return say(`Press X beside ${c.name} first, so that it is in the model.`); }
      delete predict[c.name];
      if (values.length) predict[c.name] = values;
      changeAnalysis({ predict });
    } });
  return box;
}

/* Choose the model that a design was made for. For a linear model, the blocks are in it too, and the response is its Y if there is none. */
function useDesign(s) {
  const design = table().design;
  if (!design) return say(`${table().name} was not made as a design in Fly. Choose the columns instead.`);
  firstOfPair = null;
  if (looking === "evaluate_design") return changeAnalysis(designModel(design, "factors"));
  const made = designModel(design, "x");
  changeAnalysis({ ...made, x: [...(design.block ? [design.block] : []), ...made.x], y: s.y && !made.x.includes(s.y) ? s.y : design.responses[0] ?? null });
}

function modelSettings(row) {
  const button = (label, name, act, more = {}) => h("button", { type: "button", "aria-label": name, onclick: () => act(settingsOf()), ...more }, label);
  const first = [h("div", { id: "model-terms", role: "status" }), row("Design made in Fly", button("Use its model", "Use the model of the design", useDesign))];
  const terms = [
    row("Squares (X²)", button("All", "Every square", s => changeAnalysis({ squares: inModel(s).filter(isAmount) }), { "data-model": "squares" }),
      button("None", "No squares", () => changeAnalysis({ squares: [] }), { "data-none": "squares" })),
    row("Interactions (X × X)", button("All", "Every interaction", s => { firstOfPair = null; changeAnalysis({ interactions: everyPair(inModel(s)) }); }, { "data-model": "interactions" }),
      button("None", "No interactions", () => { firstOfPair = null; changeAnalysis({ interactions: [] }); }, { "data-none": "interactions" })),
  ];
  if (looking === "evaluate_design") {
    const limit = h("input", { id: "high-correlation", "aria-label": "Smallest correlation to list", onchange: () => {
      const number = Number(limit.value);
      if (!(number > 0 && number <= 1)) return say("Write a number above 0 and up to 1, such as 0.5.");
      changeAnalysis({ high_correlation: number });
    } });
    return [...first, ...terms, row("List correlations from", limit)];
  }
  return [...first, ...terms,
    row("Compare each group with", ...[["mean", "Mean of the groups"], ["first", "First group"]].map(([k, label]) =>
      button(label, label, () => changeAnalysis({ compare_groups_with: k }), { "data-compare": k }))),
    row("Add columns to the table", button("Predicted values and residuals", "Add predicted values and residuals", s => {
      if (!ready("linear_model", s)) return say("Choose the columns of the model first.");
      const { compare_groups_with, predict, ...model } = analysisSettings("linear_model", s);
      return attempt(async () => {
        await api(at(table(), "add_linear_model_columns"), model);
        await refresh();
        say(`Predicted ${s.y} and Residual ${s.y} were added to the table.`, true);
      });
    })),
  ];
}

function showModelSettings(s) {
  const all = { squares: inModel(s).filter(isAmount), interactions: everyPair(inModel(s)) };
  for (const b of $("analysis-settings").querySelectorAll("button")) {
    const { model, none, compare } = b.dataset;
    if (model) b.setAttribute("aria-pressed", all[model].length > 0 && s[model].length === all[model].length);
    if (none) b.setAttribute("aria-pressed", !s[none].length);
    if (compare) b.setAttribute("aria-pressed", compare === s.compare_groups_with);
  }
  const terms = [...inModel(s), ...s.squares.map(x => `${x}²`), ...s.interactions.map(p => p.join(" × "))];
  if ($("high-correlation") && document.activeElement !== $("high-correlation")) $("high-correlation").value = s.high_correlation;
  $("model-terms").textContent = firstOfPair ? `Now press X × X beside the column that ${firstOfPair} interacts with. If they interact already, that takes it off.`
    : `Terms: ${terms.join(", ") || "none yet"}. For one interaction, press X × X beside each of its two columns.`;
}
