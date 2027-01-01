"use strict";
/* The analyses. Columns are chosen with buttons on the left, which are the same whatever is
   chosen. The report changes only when a button is pressed or a setting is written. Fly works the report out and writes
   it; this file only shows it. */

const ANALYSES = {
  one_variable_analysis: { places: [["columns", "Analyze"], ["overlay", "Overlay"]], usual: { columns: [], overlay: null, test_mean: null, distributions: [] },
    start: "Press Analyze beside a column on the left. Each column is analyzed on its own." },
  two_variable_analysis: { places: [["y", "Y"], ["x", "X"], ["overlay", "Overlay"]], usual: { y: [], x: [], overlay: null, equal_variances: false, distributions: [], fits: ["line"] },
    start: "Press Y beside the column to explain, and X beside the column that may explain it." },
};
const DISTRIBUTIONS = [["normal", "Normal"], ["students_t", "Student's t"], ["logistic", "Logistic"], ["smallest_extreme_value", "Smallest extreme value"],
  ["largest_extreme_value", "Largest extreme value"], ["exponential", "Exponential"], ["gamma", "Gamma"], ["lognormal", "Lognormal"], ["weibull", "Weibull"],
  ["beta", "Beta"], ["smooth", "Smooth (kernel density)"]];
const FITS = [["line", "Line"], ["quadratic", "Quadratic"], ["cubic", "Cubic"], ["quartic", "Quartic"], ["quintic", "Quintic"], ["spline", "Smoothing spline"],
  ["bivariate_normal", "Bivariate normal"], ["kernel_density", "Kernel density"]];
const CAPTION = "Press to use a column, and again to take it off. Overlay takes one, the others several.";
const isAnalysis = view => view in ANALYSES;
const modelOf = (name = looking) => ANALYSES[name].model;   // for a linear model and a design: the place that holds the columns of the model
const settingsOf = (name = looking) => (v().analyses ??= {})[name] ??= ANALYSES[name].begin?.() ?? structuredClone(ANALYSES[name].usual);
const ready = (name, s) => ANALYSES[name].places.every(([k]) => !needed(name, k) || list(s[k]).length);
const needed = (name, place) => !["overlay", ...(ANALYSES[name].extra ?? [])].includes(place);

let reportKey = "", reportWrong = "", reportAsked = 0, reportShown = null, analysisColumnsKey = "", analysisPath = {};

/* Only the settings that differ from the usual ones, so that the code stays short. */
const analysisSettings = (name, s) => name === "evaluate_design" ? evaluationSettings(s) : shortSettings(name, s);
const shortSettings = (name, s) => Object.fromEntries(Object.entries(s).filter(([k, x]) => JSON.stringify(x) !== JSON.stringify(ANALYSES[name].usual[k]))
  .map(([k, x]) => [k, k === "predict" ? Object.fromEntries(Object.entries(x).map(([c, at]) => [c, at.length === 1 ? at[0] : at])) : k === "distributions" && x.length === DISTRIBUTIONS.length ? "all" : Array.isArray(x) && x.length === 1 ? x[0] : x]));

function openAnalysis({ table: variable, analysis, settings }) {
  current = variable;
  const all = modelOf(analysis) ? openModel(analysis, settings) : { ...ANALYSES[analysis].usual, ...settings };
  for (const [k] of ANALYSES[analysis].places) if (Array.isArray(ANALYSES[analysis].usual[k])) all[k] = list(all[k]);
  if (all.distributions === "all") all.distributions = DISTRIBUTIONS.map(([k]) => k);
  for (const k of ["distributions", "fits"]) if (k in ANALYSES[analysis].usual) all[k] = list(all[k]);
  (v().analyses ??= {})[analysis] = all;
  look(analysis);
}

function drawAnalysis() {
  const t = table(), s = settingsOf();
  for (const [k] of ANALYSES[looking].places) if (k !== "interactions") s[k] = Array.isArray(s[k]) ? s[k].filter(column) : s[k] && column(s[k]) ? s[k] : null;   // a column may have been deleted or renamed
  if (modelOf()) tidyModel(s);
  drawAnalysisColumns(t, s);
  drawAnalysisSettings(s);
  const name = `${current} ${looking}`;
  const path = analysisPath[name] ??= `${savedIn ?? state.folder}/${t.name.replace(/[/\\:]/g, "-")} ${looking.replaceAll("_", " ")}.html`;
  if (document.activeElement !== $("report-path")) $("report-path").value = path;
  updateReport();
}

function drawAnalysisColumns(t, s) {
  const { places, predict } = ANALYSES[looking], key = JSON.stringify([current, looking, t.columns.map(c => [c.name, c.measure, c.type])]);
  const box = $("analysis-columns"), scroll = box.scrollTop;
  if (key !== analysisColumnsKey) {
    analysisColumnsKey = key;
    $("analysis-side").classList.toggle("wide", !!modelOf());
    box.querySelector("caption").textContent = ANALYSES[looking].caption ?? CAPTION;
    box.querySelector("thead").replaceChildren(
      h("tr", {}, h("th", {}), h("th", { colSpan: places.length + !!predict }, "Use it"), h("th", { colSpan: MEASURES.length }, "Treat it as")),
      h("tr", {}, h("th", { scope: "col" }, "Column"), places.map(([, label]) => h("th", { scope: "col" }, label)),
        predict && h("th", { scope: "col" }, "Predict at"), MEASURES.map(m => h("th", { scope: "col" }, m))));
    const put = (place, label, name) => h("td", {}, h("button", { type: "button", className: "put", "data-use": place, "data-name": name ?? "",
      "aria-label": `${label}: ${name ?? "nothing"}`, onclick: () => useColumn(place, name) }));
    box.querySelector("tbody").replaceChildren(
      h("tr", {}, h("th", { scope: "row", className: "none" }, "Nothing"), places.map(([k, label]) => put(k, label, null)),
        predict && h("td", {}, h("button", { type: "button", className: "put", "data-use": "predict", "data-name": "", "aria-label": "Predict at: nothing", onclick: () => changeAnalysis({ predict: {} }) })),
        h("td", { colSpan: MEASURES.length })),
      ...t.columns.map(c => h("tr", {}, h("th", { scope: "row", title: [c.name, c.description].filter(Boolean).join("\n") }, c.name), places.map(([k, label]) => put(k, label, c.name)),
        predict && h("td", {}, predictBox(c)),
        MEASURES.map(m => h("td", {}, h("button", { type: "button", className: "put treat", "data-measure": m, pressed: c.measure === m, "aria-label": `Treat ${c.name} as ${m}`,
          onclick: () => command("set_column", { column: c.name, measure: m }) }))))));
    box.scrollTop = scroll;
  }
  if (modelOf()) return showModelColumns(box, s);
  for (const b of box.querySelectorAll("button[data-use]")) {
    const chosen = list(s[b.dataset.use]);
    b.setAttribute("aria-pressed", b.dataset.name ? chosen.includes(b.dataset.name) : !chosen.length);
  }
}

/* Pressing a button uses a column, and pressing it again takes the column off. */
function useColumn(place, name) {
  if (modelOf()) return useInModel(place, name);
  const s = settingsOf(), changes = {};
  if (place === "overlay") changes.overlay = s.overlay === name ? null : name;
  else changes[place] = name === null ? [] : s[place].includes(name) ? s[place].filter(x => x !== name) : [...s[place], name];
  for (const [other] of ANALYSES[looking].places) {   // a column has one place at a time
    if (other !== place && name !== null && list(s[other]).includes(name)) changes[other] = other === "overlay" ? null : s[other].filter(x => x !== name);
  }
  changeAnalysis(changes);
}

function changeAnalysis(changes) {
  Object.assign(settingsOf(), changes);
  say("");
  drawAnalysis();
}

function drawAnalysisSettings(s) {
  const box = $("analysis-settings");
  if (box.dataset.of !== looking) {
    box.dataset.of = looking;
    // buttons that each turn one thing on or off, in the order they are listed whichever was pressed first
    const several = (setting, choices) => choices.map(([k, label]) => h("button", { type: "button", "data-setting": setting, "data-choice": k, onclick: () => {
      const chosen = settingsOf()[setting];
      changeAnalysis({ [setting]: choices.map(([x]) => x).filter(x => x === k ? !chosen.includes(k) : chosen.includes(x)) });
    } }, label));
    const distributions = [["All", DISTRIBUTIONS.map(([k]) => k)], ["None", []]].map(([label, all]) =>
      h("button", { type: "button", onclick: () => changeAnalysis({ distributions: all }) }, label)).concat(several("distributions", DISTRIBUTIONS));
    const row = (label, ...parts) => h("div", { className: "row", role: "group", "aria-label": label }, h("span", { className: "label" }, label), parts);
    if (modelOf()) {
      box.replaceChildren(...modelSettings(row));
    } else if (looking === "one_variable_analysis") {
      const mean = h("input", { id: "test-mean", "aria-label": "Compare the mean with", placeholder: "a number, or leave empty", onchange: () => {
        const text = mean.value.trim(), number = Number(text);
        if (text && !Number.isFinite(number)) return say(`"${text}" is not a number.`);
        changeAnalysis({ test_mean: text ? number : null });
      } });
      box.replaceChildren(row("Compare the mean with", mean, h("button", { type: "button", onclick: () => { mean.value = ""; changeAnalysis({ test_mean: null }); } }, "No test")),
        row("Fit distributions", ...distributions));
    } else {
      box.replaceChildren(row("When comparing means, the variances of the groups", ...[[false, "Can differ"], [true, "Are equal"]].map(([value, label]) =>
        h("button", { type: "button", "data-equal": value, onclick: () => changeAnalysis({ equal_variances: value }) }, label))),
        row("When comparing means, fit distributions", ...distributions), row("When Y and X are continuous, fit", ...several("fits", FITS)));
    }
  }
  if ($("test-mean") && document.activeElement !== $("test-mean")) $("test-mean").value = s.test_mean ?? "";
  if (modelOf()) return showModelSettings(s);
  for (const b of box.querySelectorAll("[data-choice]")) b.setAttribute("aria-pressed", s[b.dataset.setting].includes(b.dataset.choice));
  for (const b of box.querySelectorAll("[data-equal]")) b.setAttribute("aria-pressed", b.dataset.equal === String(s.equal_variances));
}

/* Ask Fly for the report if anything about it has changed. Problems go in place of the report. */
async function updateReport() {
  const t = table(), name = looking, s = settingsOf();
  const body = { analysis: name, settings: analysisSettings(name, s), dark: darkMode.matches };
  const key = JSON.stringify([current, t.version, body]);
  if (key === reportKey || key === reportWrong) return;
  const turn = ++reportAsked;
  const start = text => { reportShown = null; $("report").replaceChildren(h("p", { className: "start" }, text)); $("analysis-code").value = ""; };
  if (!ready(name, s)) { reportKey = key; reportWrong = ""; return start(ANALYSES[name].start); }
  busy++;
  try {
    const made = await api(at(t, "draw_report"), body);
    if (turn !== reportAsked) return;
    reportKey = key; reportWrong = ""; reportShown = made;
    const page = new DOMParser().parseFromString(made.html, "text/html");
    page.querySelectorAll("figure").forEach((f, i) => {
      if (made.graphs[i]) f.append(h("button", { type: "button", onclick: () => openGraph(t.variable, made.graphs[i]) }, "Open in GraphIt"));
    });
    const box = $("report"), top = box.dataset.of === `${t.variable} ${name}` ? box.scrollTop : 0;
    box.dataset.of = `${t.variable} ${name}`;
    box.replaceChildren(...page.body.childNodes);
    box.scrollTop = top;
    $("analysis-code").value = made.code;
  } catch (e) {
    if (turn !== reportAsked) return;
    reportKey = ""; reportWrong = key;
    start(e.message);
  } finally { busy--; }
}
darkMode.addEventListener("change", () => { if (isAnalysis(looking) && table()) updateReport(); });

// ------------------------------------------------------------ keeping the report

const needReport = () => { if (!reportShown) throw new Error("Choose the columns to analyze first."); };
$("report-path").addEventListener("input", e => { analysisPath[`${current} ${looking}`] = e.target.value; });
$("copy-analysis").addEventListener("click", () => attempt(async () => {
  needReport();
  await navigator.clipboard.writeText($("analysis-code").value);
  say("Code copied.", true);
}));
$("save-html").addEventListener("click", () => saveReport(".html"));
$("save-markdown").addEventListener("click", () => saveReport(".md"));

function saveReport(ending, replace = false) {
  return attempt(async () => {
    needReport();
    const path = $("report-path").value.trim().replace(/(\.(html|md))?$/i, ending);
    const { saved } = await api(at(table(), "save_report"), { analysis: looking, settings: analysisSettings(looking, settingsOf()), path, replace });
    if (!saved) return say(`There is already a file at ${path}.`, false, h("button", { onclick: () => saveReport(ending, true) }, "Replace it"));
    await refresh();
    say(`Saved as ${path}`, true);
  });
}
