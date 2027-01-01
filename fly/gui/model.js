"use strict";
/* The linear model view: one Y, several X, and which squares and interactions of them are in the model. It is one of the
   ANALYSES, so analysis.js shows its columns and report. The controls are the same whatever is chosen. */

ANALYSES.linear_model = {
  places: [["y", "Y"], ["x", "X"], ["squares", "X²"], ["interactions", "X × X"]], extra: ["squares", "interactions"], predict: true,
  usual: { y: null, x: [], interactions: [], squares: [], compare_groups_with: "mean", predict: {} },
  caption: "Press to use a column, and again to take it off. Y takes one, the others several.",
  start: "Press Y beside the column to explain, and X beside each column that may explain it." };

let firstOfPair = null;   // the first column of an interaction, until the second is pressed

const samePair = (a, b) => a.includes(b[0]) && a.includes(b[1]);
const isAmount = name => column(name)?.measure === "continuous";
const everyPair = x => x.flatMap((a, i) => x.slice(i + 1).map(b => [a, b]));

/* The settings of a model that a command made, with "all" written out. */
function openModel(settings) {
  const s = { ...structuredClone(ANALYSES.linear_model.usual), ...settings };
  for (const k of ["x", "squares"]) if (s[k] !== "all") s[k] = list(s[k]);
  if (s.squares === "all") s.squares = s.x.filter(isAmount);
  if (s.interactions === "all") s.interactions = everyPair(s.x);
  s.predict = Object.fromEntries(Object.entries(s.predict ?? {}).map(([k, x]) => [k, list(x)]));
  firstOfPair = null;
  return s;
}

/* Every part of the model uses only its X columns, which may have been taken off, deleted or renamed. */
function tidyModel(s) {
  s.squares = s.squares.filter(x => s.x.includes(x));
  s.interactions = s.interactions.filter(p => p.every(x => s.x.includes(x)));
  s.predict = Object.fromEntries(Object.entries(s.predict).filter(([x]) => s.x.includes(x)));
  if (firstOfPair && !s.x.includes(firstOfPair)) firstOfPair = null;
}

/* A square or an interaction puts its columns on X as well, and taking a column off X takes everything made from it off. */
function useInModel(place, name) {
  const s = settingsOf(), x = s.x.includes(name) || name === null ? s.x : [...s.x, name], y = s.y === name ? null : s.y;
  const first = firstOfPair;
  if (place !== "interactions" || name === null) firstOfPair = null;
  if (place === "y") return changeAnalysis({ y: s.y === name ? null : name, x: s.x.filter(k => k !== name) });
  if (name === null) return changeAnalysis({ [place]: [] });
  if (place === "x") return changeAnalysis({ y, x: s.x.includes(name) ? s.x.filter(k => k !== name) : x });
  if (place === "squares") {
    if (!isAmount(name)) return say(`${name} is treated as groups, which have no square.`);
    return changeAnalysis({ y, x, squares: s.squares.includes(name) ? s.squares.filter(k => k !== name) : [...s.squares, name] });
  }
  if (first === null || first === name) {
    firstOfPair = first === name ? null : name;
    return changeAnalysis({ y, x });
  }
  const pair = [first, name], there = s.interactions.some(p => samePair(p, pair));
  firstOfPair = null;
  changeAnalysis({ y, x, interactions: there ? s.interactions.filter(p => !samePair(p, pair)) : [...s.interactions, pair] });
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

function modelSettings(row) {
  const button = (label, name, act, more = {}) => h("button", { type: "button", "aria-label": name, onclick: () => act(settingsOf()), ...more }, label);
  return [
    h("div", { id: "model-terms", role: "status" }),
    row("Squares (X²)", button("All", "Every square", s => changeAnalysis({ squares: s.x.filter(isAmount) }), { "data-model": "squares" }),
      button("None", "No squares", () => changeAnalysis({ squares: [] }), { "data-none": "squares" })),
    row("Interactions (X × X)", button("All", "Every interaction", s => { firstOfPair = null; changeAnalysis({ interactions: everyPair(s.x) }); }, { "data-model": "interactions" }),
      button("None", "No interactions", () => { firstOfPair = null; changeAnalysis({ interactions: [] }); }, { "data-none": "interactions" })),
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
  const all = { squares: s.x.filter(isAmount), interactions: everyPair(s.x) };
  for (const b of $("analysis-settings").querySelectorAll("button")) {
    const { model, none, compare } = b.dataset;
    if (model) b.setAttribute("aria-pressed", all[model].length > 0 && s[model].length === all[model].length);
    if (none) b.setAttribute("aria-pressed", !s[none].length);
    if (compare) b.setAttribute("aria-pressed", compare === s.compare_groups_with);
  }
  const terms = [...s.x, ...s.squares.map(x => `${x}²`), ...s.interactions.map(p => p.join(" × "))];
  $("model-terms").textContent = firstOfPair ? `Now press X × X beside the column that ${firstOfPair} interacts with. If they interact already, that takes it off.`
    : `Terms: ${terms.join(", ") || "none yet"}. For one interaction, press X × X beside each of its two columns.`;
}
