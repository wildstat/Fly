"use strict";
/* GraphIt. The columns are on the left, with one button for each way a graph can use them. X and Y can hold several
   columns, and the other places one. The buttons are the same whatever is chosen, and the graph changes only when one is pressed. Fly draws the picture; this file only
   shows it, finds what is under the pointer, and turns clicks into select_rows commands. */

const PLACES = [["x", "X"], ["y", "Y"], ["overlay", "Overlay"], ["color", "Color"], ["panels_across", "Panels across"], ["panels_down", "Panels down"]];
const EMPTY = { x: [], y: [], overlay: null, color: null, panels_across: null, panels_down: null, separate: false, graph_type: "auto", statistic: "mean",
  stacked: false, bin_width: "auto", title: null, x_title: null, y_title: null,
  x_min: null, x_max: null, y_min: null, y_max: null, x_scale: "linear", y_scale: "linear" };
const AXES = ["x", "y"], LIMITS = [["min", "Smallest"], ["max", "Largest"]];
/* What belongs to the columns on an axis, and starts over when they change. */
const axisOf = (k, from = {}, of = k) => Object.fromEntries(["title", "min", "max", "scale"].map(s => [`${k}_${s}`, from[`${of}_${s}`] ?? EMPTY[`${k}_${s}`]]));
const words = x => (x[0].toUpperCase() + x.slice(1)).replaceAll("_", " ");
const darkMode = matchMedia("(prefers-color-scheme: dark)");

let shown = null, shownKey = "", asked = 0, columnsKey = "", wrongKey = "", savePath = {}, changing = null;   // changing: the last change, which may still be on its way

const graph = () => v().graph ??= { ...EMPTY };

/* Only the settings that differ from the usual ones, so that the code stays short. */
const given = g => Object.fromEntries(Object.entries(g).map(([k, x]) => [k, Array.isArray(x) && x.length === 1 ? x[0] : x])
  .filter(([k, x]) => x !== EMPTY[k] && x?.length !== 0));
const list = x => x == null ? [] : [x].flat();

function openGraph(variable, settings) {
  current = variable;
  const { width, height, ...rest } = settings;   // the window decides the size itself
  v().graph = { ...EMPTY, ...rest, x: list(rest.x), y: list(rest.y) };
  look("graph");
}

function drawGraphIt() {
  const t = table(), g = graph();
  for (const [k] of PLACES) {   // a column may have been deleted or renamed
    if (list(g[k]).every(column)) continue;
    g[k] = Array.isArray(g[k]) ? g[k].filter(column) : null;
    if (AXES.includes(k)) Object.assign(g, axisOf(k));
  }
  drawColumns(t, g);
  drawSettings(g);
  const path = savePath[current] ??= `${savedIn ?? state.folder}/${t.name.replace(/[/\\:]/g, "-")} graph.png`;
  if (document.activeElement !== $("graph-path")) $("graph-path").value = path;
  updatePicture();
}

// ------------------------------------------------------------ the columns

function drawColumns(t, g) {
  const key = JSON.stringify([current, t.columns.map(c => [c.name, c.measure, c.type])]);
  const box = $("graph-columns");
  if (key !== columnsKey) {
    columnsKey = key;
    box.querySelector("thead").replaceChildren(
      h("tr", {}, h("th", {}), h("th", { colSpan: PLACES.length }, "Put it on"), h("th", { colSpan: MEASURES.length }, "Treat it as")),
      h("tr", {}, h("th", { scope: "col" }, "Column"), PLACES.map(([, label]) => h("th", { scope: "col" }, label)), MEASURES.map(m => h("th", { scope: "col" }, m))));
    const put = (place, label, name) => h("td", {}, h("button", { type: "button", className: "put", "data-place": place, "data-name": name ?? "", "aria-label": `${label}: ${name ?? "nothing"}`,
      onclick: () => assign(place, name) }));
    box.querySelector("tbody").replaceChildren(
      h("tr", {}, h("th", { scope: "row", className: "none" }, "Nothing"), PLACES.map(([k, label]) => put(k, label, null)), h("td", { colSpan: MEASURES.length })),
      ...t.columns.map(c => h("tr", {}, h("th", { scope: "row", title: [c.name, c.description].filter(Boolean).join("\n") }, c.name), PLACES.map(([k, label]) => put(k, label, c.name)),
        MEASURES.map(m => h("td", {}, h("button", { type: "button", className: "put treat", "data-measure": m, pressed: c.measure === m, "aria-label": `Treat ${c.name} as ${m}`,
          onclick: () => command("set_column", { column: c.name, measure: m }) }))))));
  }
  for (const b of box.querySelectorAll("button[data-place]")) {
    const chosen = list(g[b.dataset.place]);
    b.setAttribute("aria-pressed", b.dataset.name ? chosen.includes(b.dataset.name) : !chosen.length);
  }
}

/* Pressing a button puts a column on a place, and pressing it again takes the column off. */
function assign(place, name) {
  const g = graph(), other = { x: "y", y: "x" }[place];
  if (!other) return change({ [place]: g[place] === name ? null : name });
  const changes = { bin_width: "auto", ...axisOf(place) };   // these belonged to the old columns
  changes[place] = name === null ? [] : g[place].includes(name) ? g[place].filter(x => x !== name) : [...g[place], name];
  if (g[other].includes(name)) Object.assign(changes, axisOf(other), { [other]: g[other].filter(x => x !== name) });   // a column can't be on both axes
  return change(changes);
}

/* Change some settings. If Fly can't draw the result, say why and go back. */
function change(changes) { return changing = makeChange(changes); }

async function makeChange(changes) {
  const w = v(), before = graph();
  w.graph = { ...before, ...changes };
  drawColumns(table(), w.graph);
  await attempt(async () => {
    try { await updatePicture(true); }
    catch (e) { w.graph = before; if (w === v()) { drawColumns(table(), before); drawSettings(before); } throw e; }
  });
}

// ------------------------------------------------------------ the settings above the graph

function drawSettings(g) {
  const box = $("graph-settings"), drawn = !!shown && shown.of === current && g.x.length + g.y.length > 0;
  if (!box.children.length) {
    const button = (group, value, label, press) => h("button", { type: "button", "data-group": group, "data-value": value, onclick: press }, label);
    const pick = (group, value, label) => button(group, value, label, async e => {
      const pressed = e.currentTarget;
      await changing;   // whether this button suits the graph depends on what was pressed just before it
      const why = pressed.dataset.why;
      return why ? say(why) : change({ [group]: value === "true" ? true : value === "false" ? false : value });
    });
    const title = (key, label) => h("input", { id: `graph-${key}`, "aria-label": label, placeholder: label, onchange: e => change({ [key]: e.target.value.trim() || null }) });
    const limit = (k, [end, label]) => h("input", { id: `graph-${k}_${end}`, className: "limit", "aria-label": `${label} ${k.toUpperCase()}`, placeholder: label, onchange: async e => {
      const box = e.target, text = box.value.trim(), dates = list(graph()[k]).some(n => column(n)?.type === "date");
      await change({ [`${k}_${end}`]: !text ? null : dates || !Number.isFinite(Number(text)) ? text : Number(text) });
      box.value = graph()[`${k}_${end}`] ?? "";   // what was there before, if Fly can't use this
    } });
    const row = (label, ...parts) => h("div", { className: "row", role: "group", "aria-label": label }, h("span", { className: "label" }, label), parts.flat());
    box.append(
      row("Type of graph", pick("graph_type", "auto", "Automatic"), catalogue.graph_types.map(t => pick("graph_type", t.name, words(t.name)))),
      h("div", { className: "rows" },
        row("Several columns on X or Y", pick("separate", "false", "One graph"), pick("separate", "true", "A graph for each")),
        row("Lines and bars show the", catalogue.graph_statistics.map(s => pick("statistic", s, s))),
        row("Groups of bars", pick("stacked", "false", "Side by side"), pick("stacked", "true", "Stacked")),
        row("Histogram bars", button("bins", "narrower", "Narrower", e => bins(e, -1)), button("bins", "wider", "Wider", e => bins(e, 1)), pick("bin_width", "auto", "Automatic"))),
      h("div", { className: "rows" }, AXES.map(k => row(`${k.toUpperCase()} axis`, LIMITS.map(x => limit(k, x)),
        pick(`${k}_scale`, "linear", "Linear"), pick(`${k}_scale`, "log", "Log")))),
      row("Titles", title("title", "Title of the graph"), title("x_title", "Title of X"), title("y_title", "Title of Y"),
        button("whole", "swap", "Swap X and Y", () => change({ x: graph().y, y: graph().x, ...axisOf("x", graph(), "y"), ...axisOf("y", graph(), "x") })),
        button("whole", "over", "Start over", () => change({ ...EMPTY }))));
  }
  const why = {
    separate: () => "",
    graph_type: x => x === "auto" ? "" : drawn ? shown.problems[x] : "Put a column on X or Y first.",
    statistic: () => drawn && shown.uses_statistic ? "" : "Only a line, or bars of a continuous column, show a statistic.",
    stacked: x => x === "false" || drawn && shown.stackable ? "" : "Only bars that show counts or sums can be stacked.",
    bins: () => !drawn || !shown.histogram ? "Only a histogram has bars whose width can change." : shown.bin_width ? "" :
      "Each of these histograms has a bar width of its own. Take the others off to change one.",
    ...Object.fromEntries(AXES.map(k => [`${k}_scale`, x => x === "linear" ? "" : drawn ? shown.log_problems[k] : "Put a column on X or Y first."])),
    bin_width: () => drawn && shown.histogram ? "" : "Only a histogram has bars whose width can change.",
  };
  for (const b of box.querySelectorAll("button")) {
    const { group, value } = b.dataset;
    if (!why[group]) continue;
    b.dataset.why = why[group](value);
    b.classList.toggle("unsuited", !!b.dataset.why);
    b.title = b.dataset.why || (group === "graph_type" ? catalogue.graph_types.find(t => t.name === value)?.description ?? "The type that suits the columns" : "");
    b.classList.toggle("now", group === "graph_type" && g.graph_type === "auto" && !!drawn && shown.graph_type.split(", ").includes(value));
    if (group !== "bins") b.setAttribute("aria-pressed", String(g[group]) === value);
  }
  for (const k of ["title", ...AXES.flatMap(a => ["title", "min", "max"].map(s => `${a}_${s}`))]) if (document.activeElement !== $(`graph-${k}`)) $(`graph-${k}`).value = g[k] ?? "";
}

/* The next round width: 1, 2 or 5 followed by zeros. */
function bins(e, by) {
  if (e.currentTarget.dataset.why) return say(e.currentTarget.dataset.why);
  const now = shown.bin_width, steps = [];
  for (let p = Math.floor(Math.log10(now)) - 1; p <= Math.log10(now) + 1; p++) for (const m of [1, 2, 5]) steps.push(Number(`${m}e${p}`));
  const next = by > 0 ? steps.find(x => x > now * 1.001) : steps.findLast(x => x < now * 0.999);
  return change({ bin_width: next });
}

// ------------------------------------------------------------ the picture

const room = () => {
  const box = $("graph-area").getBoundingClientRect(), fit = x => Math.min(4000, Math.max(200, Math.floor(x)));
  return { width: fit(box.width), height: fit(box.height) };
};

/* Ask Fly for the picture if anything about it has changed. Problems go in place of the graph, or to the caller. */
async function updatePicture(strict = false) {
  const t = table(), g = graph(), settings = { ...given(g), ...room(), dark: darkMode.matches };
  const key = JSON.stringify([current, t.version, settings]);
  if (key === shownKey || !strict && key === wrongKey) return;
  const turn = ++asked;
  if (!g.x.length && !g.y.length) {
    shown = null; shownKey = key;
    $("graph-picture").replaceChildren(h("p", { className: "start" }, "Press X or Y beside a column on the left to start a graph."));
    $("graph-facts").replaceChildren(); $("graph-code").value = "";
    drawSettings(g);
    return;
  }
  let made;
  try { made = await api(at(t, "draw_graph"), settings); }
  catch (e) {
    if (strict) throw e;
    if (turn !== asked) return;
    shown = null; shownKey = ""; wrongKey = key;
    $("graph-picture").replaceChildren(h("p", { className: "start" }, e.message));
    $("graph-facts").replaceChildren(); $("graph-code").value = "";
    drawSettings(g);
    return;
  }
  if (turn !== asked) return;
  shown = { ...made, of: t.variable }; shownKey = key; wrongKey = "";
  // a type of graph or stacking that no longer suits the columns has given way to one that does
  if (g.graph_type !== "auto" && made.graph_type !== g.graph_type) g.graph_type = "auto";
  if (g.stacked && !made.stackable) g.stacked = false;
  const picture = new DOMParser().parseFromString(made.svg, "image/svg+xml").documentElement;
  $("graph-picture").replaceChildren(document.importNode(picture, true));
  $("graph-facts").replaceChildren(...[...made.details, ...made.notes].map(x => h("div", {}, x)));
  $("graph-code").value = made.code.replace(/, (width|height): \d+/g, "");
  tip(null);
  drawSettings(g);
}

let waiting = 0;
new ResizeObserver(() => { clearTimeout(waiting); waiting = setTimeout(() => { if (looking === "graph" && table()) updatePicture(); }, 120); }).observe($("graph-area"));
darkMode.addEventListener("change", () => { if (looking === "graph" && table()) updatePicture(); });

// ------------------------------------------------------------ pointing at the graph

const area = $("graph-area");
let drag = null, lastRow = 0;

function spot(e) { const box = $("graph-picture").getBoundingClientRect(); return [e.clientX - box.left, e.clientY - box.top]; }

function nearestRow(x, y) {
  if (!shown) return null;
  const { x: xs, y: ys, row } = shown.spots;
  let best = 100, found = null;   // within 10 pixels
  for (let i = 0; i < row.length; i++) {
    const far = (xs[i] - x) ** 2 + (ys[i] - y) ** 2;
    if (far < best) { best = far; found = row[i]; }
  }
  return found;
}

const frameAt = (x, y) => shown?.frames.find(f => x >= f.left && x <= f.left + f.width && y >= f.top && y <= f.top + f.height);

function tip(lines, e) {
  const box = $("graph-tip");
  box.hidden = !lines;
  if (!lines) return;
  box.replaceChildren(...lines.map((x, i) => h(i ? "div" : "strong", {}, x)));
  box.style.left = Math.min(e.clientX + 14, innerWidth - box.offsetWidth - 8) + "px";
  box.style.top = Math.max(8, Math.min(e.clientY + 14, innerHeight - box.offsetHeight - 8)) + "px";
}

async function rowTip(row, e) {
  lastRow = row;
  const t = table(), g = graph(), used = [...new Set(PLACES.flatMap(([k]) => list(g[k])))];
  let cells;
  try { cells = (await api(at(t, `rows?start=${row}&count=1`))).rows[0]; } catch { return; }
  if (lastRow !== row || !cells) return;
  tip([`Row ${row.toLocaleString()}`, ...used.map(name => { const i = t.columns.findIndex(c => c.name === name); return `${name}: ${format(cells[i], t.columns[i]) || "missing"}`; })], e);
}

area.addEventListener("pointermove", e => {
  const [x, y] = spot(e);
  if (drag) {
    const f = drag.frame, held = (v, a, size) => Math.min(a + size, Math.max(a, v));
    Object.assign(drag, { x2: held(x, f.left, f.width), y2: held(y, f.top, f.height) });
    drag.moved ||= Math.hypot(x - drag.x, y - drag.y) > 4;
    const box = $("graph-box");
    box.hidden = !drag.moved;
    box.style.cssText = `left:${Math.min(drag.x, drag.x2)}px;top:${Math.min(drag.y, drag.y2)}px;width:${Math.abs(drag.x2 - drag.x)}px;height:${Math.abs(drag.y2 - drag.y)}px`;
    if (drag.moved) { lastRow = 0; tip(null); }
    return;
  }
  const row = nearestRow(x, y), text = e.target.dataset?.tip;
  if (row) { if (row !== lastRow) rowTip(row, e); }
  else { lastRow = 0; tip(text ? text.split("\n") : null, e); }
});
area.addEventListener("pointerleave", () => { lastRow = 0; if (!drag) tip(null); });

area.addEventListener("pointerdown", e => {
  if (e.button || !shown) return;
  const [x, y] = spot(e), frame = frameAt(x, y), row = nearestRow(x, y), rows = e.target.dataset?.rows;
  if (!frame) { if (rows) selectRows(rows, e); return; }
  e.preventDefault();
  area.setPointerCapture(e.pointerId);
  drag = { x, y, x2: x, y2: y, frame, row, rows };
});
area.addEventListener("pointerup", e => {
  if (!drag) return;
  const d = drag;
  stopDrag();
  if (d.moved) selectRows(inBox(d), e);
  else if (d.row) selectRows(String(d.row), e);
  else if (d.rows !== undefined) selectRows(d.rows || "included", e);
  else selectRows("none", {});
});
area.addEventListener("pointercancel", stopDrag);
function stopDrag() { drag = null; $("graph-box").hidden = true; }

const selectRows = (rows, e) => command("select_rows", { rows, ...((e.shiftKey || e.metaKey || e.ctrlKey) && { mode: "add" }) });

/* The condition for the rows inside a box drawn on the graph. An empty one means every row. When the axes show
   several columns, a row is inside if any of its points is. */
function inBox({ x, y, x2, y2, frame: f }) {
  const found = new Set();
  for (const pair of f.pairs) {
    const parts = [part(pair.x, (Math.min(x, x2) - f.left) / f.width, (Math.max(x, x2) - f.left) / f.width, f.width),
      part(pair.y, (Math.min(y, y2) - f.top) / f.height, (Math.max(y, y2) - f.top) / f.height, f.height)];
    if (!parts.includes(false)) found.add(parts.filter(Boolean).join(" and "));
  }
  if (!found.size) return "none";
  const any = found.has("") ? "" : found.size === 1 ? [...found][0] : `(${[...found].map(p => `(${p})`).join(" or ")})`;
  return [any, f.rows].filter(Boolean).join(" and ") || "included";
}

/* The condition for part of one axis, from 0 to 1. Empty if the axis doesn't narrow the rows, and false if nothing is there. */
function part(axis, from, to, pixels) {
  if (axis.kind === "none" || axis.all_shown && from <= 0 && to >= 1) return "";
  const span = axis.high - axis.low, along = share => axis.down ? 1 - share : share;
  const place = share => axis.log ? axis.low * (axis.high / axis.low) ** along(share) : axis.low + along(share) * span;
  const [a, b] = [place(from), place(to)].sort((p, q) => p - q);
  if (axis.kind === "groups") {
    const inside = axis.levels.filter((_, i) => i + 0.4 >= a && i - 0.4 <= b);
    return !inside.length ? false : inside.length === axis.levels.length ? "" : inside.length === 1 ? `${axis.name} = ${inside[0]}` : `${axis.name} in {${inside.join(", ")}}`;
  }
  const places = Math.min(15, Math.max(0, 1 - Math.floor(Math.log10(span / pixels))));
  const digits = Math.min(15, Math.max(1, 2 - Math.floor(Math.log10(Math.log(axis.high / axis.low) / pixels))));   // as fine as a pixel, on a log scale
  const write = x => axis.log ? String(Number(x.toPrecision(digits))) : axis.date ? quoteText(new Date(Math.round(x * 86400) * 1000).toISOString().slice(0, 19).replace("T", " ")) : String(Number(x.toFixed(places)));
  return `${axis.name} >= ${write(a)} and ${axis.name} <= ${write(b)}`;
}

// ------------------------------------------------------------ keeping the graph

$("graph-path").addEventListener("input", e => { savePath[current] = e.target.value; });
$("copy-graph").addEventListener("click", () => attempt(async () => {
  if (!$("graph-code").value) throw new Error("Put a column on X or Y first.");
  await navigator.clipboard.writeText($("graph-code").value);
  say("Code copied.", true);
}));
$("save-png").addEventListener("click", () => saveGraph(".png"));
$("save-svg").addEventListener("click", () => saveGraph(".svg"));

function saveGraph(ending, replace = false) {
  return attempt(async () => {
    if (!shown) throw new Error("Put a column on X or Y first.");
    const path = $("graph-path").value.trim().replace(/(\.(png|svg))?$/i, ending), dots = $("graph-dots").value.trim();
    if (ending === ".png" && !(dots && Number.isFinite(Number(dots)))) throw new Error("The dots per inch must be a number from 50 to 1200.");
    const fine = ending === ".png" && Number(dots) !== 300 ? { dots_per_inch: Number(dots) } : {};   // 300 is the usual number
    const { saved } = await api(at(table(), "save_graph"), { ...given(graph()), ...room(), ...fine, path, replace });
    if (!saved) return say(`There is already a file at ${path}.`, false, h("button", { onclick: () => saveGraph(ending, true) }, "Replace it"));
    await refresh();
    say(`Saved as ${path}`, true);
  });
}
