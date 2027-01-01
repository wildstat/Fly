"use strict";
/* The Fly window. It holds no data rules of its own: every button sends one
   command to the web API, which is the same command a script would use. */

const $ = id => document.getElementById(id);
const ROW = 26, HEAD = 42, PAGE = 200, TALLEST = 12e6;
const MEASURES = ["continuous", "ordinal", "nominal"];
const token = (() => {
  const given = location.hash.slice(1);
  if (given) { sessionStorage.setItem("token", given); history.replaceState(null, "", "/"); }
  return given || sessionStorage.getItem("token") || "";
})();

let state = { tables: [], script: "", folder: "" }, stateText = "", catalogue = null;
let current = null;          // variable of the table on show
let told = new Map();        // how many notes of each table have been shown
let view = {};               // per table: chosen columns, cell, scroll, pages, widths
let panel = "column", panelKey = "", busy = 0;
let looking = "data";        // what the middle of the window shows: "data", "graph" or the name of an analysis

function h(tag, props = {}, ...children) {
  const e = document.createElement(tag);
  for (const [k, x] of Object.entries(props)) {
    if (k.startsWith("on")) e.addEventListener(k.slice(2), x);
    else if (k === "pressed") e.setAttribute("aria-pressed", x);
    else if (k in e && k !== "list") e[k] = x;
    else e.setAttribute(k, x);
  }
  e.append(...children.flat().filter(x => x !== null && x !== undefined && x !== false));
  return e;
}

// ------------------------------------------------------------ talking to Fly

async function api(path, body) {
  let reply;
  try {
    reply = await fetch("/api/" + path, {
      method: body ? "POST" : "GET", body: body && JSON.stringify(body),
      headers: { "X-Fly-Token": token, "Content-Type": "application/json" } });
  } catch { throw new Error("Fly has stopped. Start it again to carry on."); }
  const data = await reply.json();
  if (!reply.ok) throw Object.assign(new Error(data.error), { unclear: data.unclear });
  return data;
}

function say(text, good = false, ...buttons) {
  $("message").hidden = !text;
  $("message").className = good ? "good" : "";
  $("message").replaceChildren(h("span", {}, text || ""), ...buttons, h("button", { onclick: () => say("") }, "Dismiss"));
}

async function attempt(work) {
  busy++;
  try { say(""); return await work(); }
  catch (e) { say(e.message); return undefined; }
  finally { busy--; }
}

const table = () => state.tables.find(t => t.variable === current);
const column = name => table()?.columns.find(c => c.name === name);
const at = (t, rest) => `tables/${encodeURIComponent(t.variable)}/${rest}`;

/* Send one command for the table on show, then redraw. Returns undefined if it failed. */
function command(name, settings = {}) {
  return attempt(async () => {
    const t = table(), before = state.tables.map(x => x.variable);
    const { result } = await api(at(t, name), settings);
    await refresh();
    const made = result && result.variable && !before.includes(result.variable);
    if (made) show(result.variable);
    return result ?? true;
  });
}

/* Send a command that reads text as numbers. If a number could be read two ways, offer both, and if values don't suit a new
   type, offer to make them missing. Returns undefined if it failed. after is called if an offer is taken and works. */
function commandOrAsk(name, settings, after = () => {}) {
  const t = table();
  return attempt(async () => {
    let result;
    try { result = (await api(at(t, name), settings)).result; }
    catch (e) {
      if (e.message.includes('invalid="missing"')) {
        say(e.message.replace(/ Fix them first.*/, ""), false, h("button", { onclick: async () => {
          const done = await commandOrAsk(name, { ...settings, invalid: "missing" }, after);
          if (done !== undefined) after(done);
        } }, "Make those values missing"));
        return undefined;
      }
      if (!e.unclear) throw e;
      say(e.message, false, ...readings(e.unclear, t.version));
      return undefined;
    }
    await refresh();
    if (name === "set_cells" && result.unclear) $("message").querySelector("span").after(...readings(result.unclear, result.version, true));
    return result;
  });

  function readings({ text, readings: found }, version, keptAsText = false) {
    return [["Point", "."], ["Comma", ","]].map(([label, mark]) => h("button", { type: "button",
      onmousedown: e => e.preventDefault(),   // so that a box being typed in isn't left, and sent again
      onclick: async () => {
        if (table()?.variable !== t.variable || table().version !== version) return say("The table has changed since. Type or paste the values again.");
        if (editor) stopEdit();
        if (keptAsText && await command("undo") === undefined) return;
        const done = await commandOrAsk(name, { ...settings, decimal_mark: mark }, after);
        if (done !== undefined) after(done);
      } }, `${label}: ${text} is ${found[mark]}`));
  }
}

async function refresh(quiet = false) {
  const fresh = await api("state"), text = JSON.stringify(fresh);
  if (text === stateText) return;
  if (quiet && busy) return;
  state = fresh; stateText = text;
  if (!table()) current = state.tables.at(-1)?.variable ?? null;
  const notes = state.tables.flatMap(t => t.notes.slice(told.get(t.variable) ?? 0));
  told = new Map(state.tables.map(t => [t.variable, t.notes.length]));
  if (notes.length) say(notes.join("\n"), true);
  draw();
}

function show(variable) {
  current = variable; panel = "column"; draw();
  $("grid").scrollTop = v().top; $("grid").scrollLeft = v().left;
}

function v() {
  return view[current] ??= { columns: [], row: 1, col: 0, row2: 1, col2: 0, top: 0, left: 0, pages: new Map(), version: -1, widths: {} };
}

// ------------------------------------------------------------ the command bar

const here = () => !!table();
const picked = () => here() && table().selected > 0;
const chosen = () => here() && v().columns.length > 0;
/* Each button: what it says, what it does, when it can be pressed, when it is on, and its name in full if it says less. */
const TOOLS = [   // in every view
  ["File", ["Open", "open"], ["Save", "save", here]],
  ["Show", ["Data table", () => look("data"), () => true, () => looking === "data"], ["GraphIt", () => look("graph"), here, () => looking === "graph"],
    ["One variable", () => look("one_variable_analysis"), here, () => looking === "one_variable_analysis"],
    ["Two variables", () => look("two_variable_analysis"), here, () => looking === "two_variable_analysis"],
    ["LLM", () => toggleLLM(), () => true, () => llmOpen]],
  ["Edit", ["Undo", () => command("undo"), () => table()?.can_undo], ["Redo", () => command("redo"), () => table()?.can_redo]],
  ["Fly", ["Quit", quit]],
];
const OPERATIONS = [   // only with the data table
  ["Cells", ["Copy", () => copy(), here], ["Paste", pasteButton, here], ["Clear", clearCells, here]],
  ["Rows", ["Add", "add_rows", here, undefined, "Add rows"], ["Delete", () => command("delete_rows"), picked, undefined, "Delete rows"],
    ["Exclude", () => command("exclude_rows"), picked], ["Include", () => command("include_rows"), picked],
    ["Sort", "sort", () => here() && table().columns.length], ["Fill", "fill", picked]],
  ["Columns", ["Add", "add_column", here, undefined, "Add column"],
    ["Delete", () => command("delete_columns", { columns: v().columns }), chosen, undefined, "Delete column"],
    ["Move left", () => move(-1), () => chosen() && place() > 0],
    ["Move right", () => move(1), () => chosen() && place() < table().columns.length - 1]],
  ["Table", ["New", newTable, () => true, undefined, "New table"], ["Rename", "rename", here]],
  ["Make a new table", ["Subset", "subset", here], ["Summarize", "summarize", here], ["Stack", "stack", here],
    ["Split", "split", here], ["Join", "join", () => state.tables.length > 1], ["Append", "append", () => state.tables.length > 1]],
];

const place = () => table().columns.findIndex(c => c.name === v().columns[0]);
const move = by => command("move_column", { column: v().columns[0], position: place() + 1 + by });

function drawTools() {
  for (const [id, groups] of [["toolbar", TOOLS], ["operations", OPERATIONS]]) $(id).replaceChildren(...groups.map(([group, ...tools]) => h("fieldset", {}, h("legend", {}, group),
    tools.map(([label, act, ready = () => true, on = () => looking === "data" && panel === act, name = label]) => h("button", {
      type: "button", disabled: !ready(), pressed: on(), "aria-label": name, title: name === label ? "" : name,
      onclick: typeof act === "string" ? () => { panel = on() ? "column" : act; looking = "data"; panelKey = ""; draw(); } : () => act(),
    }, label)))));
}

function look(at) {
  looking = at; draw();
  if (at === "data" && table()) { grid.scrollTop = v().top; grid.scrollLeft = v().left; }
}

async function newTable() {
  looking = "data";
  await attempt(async () => {
    const made = await api("tables", { name: "New table", columns: { "Column 1": [], "Column 2": [], "Column 3": [] } });
    await refresh(); show(made.variable);
  });
  $("grid").focus();
}

function open(path, settings = {}) {
  return attempt(async () => {
    const made = await api("open", { path, ...settings });
    await refresh(); show(made.variable);
  });
}

async function quit() {
  await refresh().catch(() => {});
  const stop = async () => {
    try { await api("quit", {}); } catch { /* already gone */ }
    clearInterval(polling);
    addEventListener("keydown", e => e.stopImmediatePropagation(), true);
    for (const part of document.body.children) part.hidden = true;
    document.body.append(h("div", { id: "has-quit", role: "status" }, h("h1", {}, "Fly has quit"), h("p", {}, "You can close this page.")));
    window.close();  // a browser refuses if other pages were visited in this tab, and then the message stays
  };
  const unsaved = state.tables.filter(t => t.unsaved);
  if (!unsaved.length) return stop();
  say(`These tables have changes that are not saved: ${unsaved.map(t => t.name).join(", ")}.`, false, h("button", { onclick: stop }, "Quit without saving"));
}

async function closeTable(t) {
  await attempt(refresh);
  t = state.tables.find(x => x.variable === t.variable);
  if (!t) return;
  const go = () => attempt(async () => { await api(at(t, "close"), {}); delete view[t.variable]; await refresh(); });
  if (!t.unsaved) return go();
  say(`"${t.name}" has changes that are not saved.`, false, h("button", { onclick: go }, "Close without saving"));
}

function drawTables() {
  $("tables").replaceChildren(h("span", { className: "label" }, state.tables.length ? "Tables" : ""), ...state.tables.map(t => h("span", {},
    h("button", { type: "button", pressed: t.variable === current, onclick: () => show(t.variable) }, t.name + (t.unsaved ? " (not saved)" : "")),
    h("button", { type: "button", "aria-label": `Close ${t.name}`, title: `Close ${t.name}`, onclick: () => closeTable(t) }, "×"))));
}

// ------------------------------------------------------------ choosing rows

$("chooser").addEventListener("submit", e => { e.preventDefault(); choose("replace"); });
$("chooser").addEventListener("click", e => {
  const { mode, rows } = e.target.dataset;
  if (rows) command("select_rows", { rows });
  else if (mode && mode !== "replace") choose(mode);
});
$("invert").addEventListener("click", () => command("invert_selection"));

async function choose(mode) {
  const rows = $("condition").value.trim();
  if (!rows) return say('Write a condition first, such as: age > 30. Row numbers work too, such as: 1-5, 9');
  await command("select_rows", { rows, mode });
}

function drawCounts() {
  const t = table(), n = x => x.toLocaleString();
  for (const b of $("chooser").querySelectorAll("button, input")) b.disabled = !t;
  $("counts").textContent = t ? `${n(t.rows)} rows, ${n(t.selected)} selected, ${n(t.excluded)} excluded` : "";
}

// ------------------------------------------------------------ the data grid

const grid = $("grid");
const heads = h("div", { className: "heads" }), cellBox = h("div", {}), body = h("div", {}, cellBox), numWidth = () => Math.max(44, String(table().rows + 1).length * 8 + 18);
let frame = 0, editor = null, dragging = null;

const widthOf = (c, w = v()) => w.widths[c.name] ??= Math.min(260, Math.max(100, c.name.length * 7.6 + 20));
const tall = () => (table().rows + 1) * ROW;
const scaled = () => tall() > TALLEST;
/* How far down the table is scrolled. Safari gives less than 0 for a moment when it bounces at the top. */
const scrolled = () => Math.max(0, grid.scrollTop);
const fits = () => Math.max(1, Math.floor((grid.clientHeight - HEAD) / ROW));

/* The first row to show. Browsers can't scroll past about 30 million pixels, so very long tables use a scaled scroll bar. */
function topRow() {
  if (!scaled()) return Math.floor(scrolled() / ROW);
  return Math.round(scrolled() / (TALLEST - grid.clientHeight + HEAD) * (table().rows + 1 - fits()));
}

function rowAt(i) {
  const page = v().pages.get(Math.floor(i / PAGE));
  return page && { cells: page.rows[i % PAGE], selected: page.selected.has(i + 1), excluded: page.excluded.has(i + 1) };
}

/* Fetch a page of rows, once for each version of the table. */
function load(p) {
  const w = v(), t = table(), key = `${p}:${t.version}`;
  w.asked ??= new Map();
  if (!w.asked.has(key)) w.asked.set(key, fetchPage(w, t, p, key));
  return w.asked.get(key);
}

async function fetchPage(w, t, p, key) {
  const version = t.version;
  try {
    const page = await api(at(t, `rows?start=${p * PAGE + 1}&count=${PAGE}`));
    if (w.version !== version) return;
    w.pages.set(p, { version, rows: page.rows, selected: new Set(page.selected), excluded: new Set(page.excluded) });
    widen(w, t, page.rows);
    if (w === v()) later();
  } catch (e) { w.asked.delete(key); say(e.message); return false; }
}

/* Widen columns to show their values in full. Long text is cut off at 260 pixels, but numbers and dates never are. */
function widen(w, t, rows) {
  const boxes = t.columns.map((c, i) => h("div", { className: "cell measure" }, [...new Set(rows.map(r => format(r[i], c)))].join("\n")));
  grid.append(...boxes);
  const needs = boxes.map(b => Math.ceil(b.getBoundingClientRect().width) + 2);
  boxes.forEach(b => b.remove());
  t.columns.forEach((c, i) => { w.widths[c.name] = Math.max(widthOf(c, w), c.type === "text" ? Math.min(260, needs[i]) : needs[i]); });
}

function format(x, c) {
  if (x === null || x === undefined) return "";
  return c.type === "number" && c.decimals !== null ? x.toFixed(c.decimals) : String(x);
}

function later() { cancelAnimationFrame(frame); frame = requestAnimationFrame(drawGrid); }

function drawGrid() {
  const t = table();
  if (looking !== "data") return;
  if (!t) {
    grid.replaceChildren(h("div", { className: "start" }, h("p", {}, "Open a data file, or make a new table and type or paste into it."),
      h("button", { className: "main", onclick: () => { panel = "open"; draw(); } }, "Open a file"),
      h("button", { onclick: newTable }, "New table"), h("button", { onclick: openSample }, "Open the sample data (344 penguins)")));
    return;
  }
  if (heads.parentNode !== grid) grid.replaceChildren(heads, body);
  const w = v(), lead = numWidth(), first = topRow(), last = Math.min(t.rows, first + fits() + 1);
  if (w.version !== t.version) { w.version = t.version; w.asked = new Map(); }
  for (let p = Math.floor(first / PAGE); p <= Math.floor(Math.max(first, last - 1) / PAGE); p++)
    if (p * PAGE < t.rows && w.pages.get(p)?.version !== t.version) load(p);
  let x = lead;
  const shown = [];
  t.columns.forEach((c, i) => {
    const wide = widthOf(c);
    if (x + wide > grid.scrollLeft && x < grid.scrollLeft + grid.clientWidth) shown.push({ c, i, x, wide });
    x += wide;
  });
  const across = x + 110;
  body.style.cssText = `position:relative;height:${Math.min(tall(), TALLEST)}px;width:${across}px`;
  heads.style.width = across + "px";
  heads.replaceChildren(h("div", { className: "num head", style: `position:sticky;left:0;display:inline-block;width:${lead}px`, title: "Row number" }, h("small", {}, "row")),
    ...shown.map(({ c, x, wide }) => h("div", {
      className: "head" + (w.columns.includes(c.name) ? " on" : "") , role: "columnheader", style: `left:${x}px;top:0;width:${wide}px`,
      title: [c.name, c.description, c.formula && "Formula: " + c.formula].filter(Boolean).join("\n"), onclick: e => pickColumn(c.name, e),
    }, h("span", {}, c.name), h("small", {}, `${c.measure}${c.units ? ", " + c.units : ""}${c.formula ? ", formula" : ""}`))),
    h("div", { className: "head", style: `left:${x}px;top:0;width:110px`, role: "button", onclick: () => { panel = "add_column"; draw(); } }, "+ Add column"));
  const shift = scaled() ? scrolled() : first * ROW, cells = [];
  const [r1, r2] = [w.row, w.row2].sort((a, b) => a - b), [c1, c2] = [w.col, w.col2].sort((a, b) => a - b);
  for (let i = first; i <= last; i++) {
    const row = i < t.rows ? rowAt(i) : null, top = shift + (i - first) * ROW;
    const mark = (row?.selected || dragging && i + 1 >= Math.min(...dragging) && i + 1 <= Math.max(...dragging) ? " picked" : "") + (row?.excluded ? " out" : "");
    cells.push(h("div", { className: "num" + mark, style: `top:${top}px;left:${grid.scrollLeft}px;width:${lead}px`, "data-row": i + 1,
      title: i < t.rows ? (row?.excluded ? "Excluded from calculations" : "Click to select this row") : "Type in this row to add it" }, i < t.rows ? i + 1 : "+"));
    for (const { c, i: k, x, wide } of shown) {
      const inside = i + 1 >= r1 && i + 1 <= r2 && k >= c1 && k <= c2, text = row?.cells ? format(row.cells[k], c) : "";
      cells.push(h("div", { className: "cell" + mark + (c.type === "number" ? " right" : "") + (inside && (r1 !== r2 || c1 !== c2) ? " range" : "")
        + (i + 1 === w.row && k === w.col ? " here" : ""), role: "gridcell", style: `top:${top}px;left:${x}px;width:${wide}px`,
        "data-row": i + 1, "data-col": k, title: text.length > 14 ? text : "" }, text));
    }
  }
  cellBox.replaceChildren(...cells);
}

async function toggleRow(row) {
  const p = Math.floor((row - 1) / PAGE);
  v().anchor = row;
  while (v().pages.get(p)?.version !== table().version) { drawGrid(); if (await load(p) === false) return; }
  command("select_rows", { rows: String(row), mode: rowAt(row - 1).selected ? "remove" : "add" });
}

function pickColumn(name, e = {}) {
  const w = v(), names = table().columns.map(c => c.name);
  if (e.metaKey || e.ctrlKey) w.columns = w.columns.includes(name) ? w.columns.filter(x => x !== name) : [...w.columns, name];
  else if (e.shiftKey && w.columns.length) {
    const [a, b] = [names.indexOf(w.columns[0]), names.indexOf(name)].sort((p, q) => p - q);
    w.columns = names.slice(a, b + 1);
  } else { w.columns = [name]; w.col = w.col2 = names.indexOf(name); }
  draw();
}

function moveTo(row, col, extend = false) {
  const t = table(), w = v();
  row = Math.min(t.rows + 1, Math.max(1, row)); col = Math.min(t.columns.length - 1, Math.max(0, col));
  if (extend) { w.row2 = Math.min(row, t.rows || 1); w.col2 = col; }
  else {
    Object.assign(w, { row, col, row2: row, col2: col });
    const name = t.columns[col]?.name;
    if (name && w.columns[0] !== name || w.columns.length > 1) { w.columns = [name]; drawTools(); drawPanel(); }
  }
  const first = topRow(), see = fits();
  if (row - 1 < first || row > first + see) {
    const want = row - 1 < first ? row - 1 : row - see;
    grid.scrollTop = scaled() ? want / (t.rows + 1 - see) * (TALLEST - grid.clientHeight + HEAD) : want * ROW;
  }
  let x = numWidth();
  for (let i = 0; i < col; i++) x += widthOf(t.columns[i]);
  const wide = widthOf(t.columns[col] ?? { name: "" });
  if (x - numWidth() < grid.scrollLeft) grid.scrollLeft = x - numWidth();
  else if (x + wide > grid.scrollLeft + grid.clientWidth) grid.scrollLeft = x + wide - grid.clientWidth;
  later();
}

grid.addEventListener("scroll", () => { if (table() && looking === "data") { v().top = grid.scrollTop; v().left = grid.scrollLeft; later(); } });
new ResizeObserver(later).observe(grid);

grid.addEventListener("mousedown", e => {
  const d = e.target.dataset;
  if (!d.row || e.target === editor) return;
  const row = +d.row, w = v();
  if (d.col !== undefined) {
    finishEdit().then(() => { grid.focus(); moveTo(row, +d.col, e.shiftKey); dragging = null; });
    const drag = m => { const c = m.target.dataset; if (m.buttons && c?.col !== undefined) moveTo(+c.row, +c.col, true); };
    grid.addEventListener("mousemove", drag);
    addEventListener("mouseup", () => grid.removeEventListener("mousemove", drag), { once: true });
    e.preventDefault();
    return;
  }
  if (row > table().rows) return;
  e.preventDefault(); grid.focus();
  if (e.metaKey || e.ctrlKey) { toggleRow(row); return; }
  dragging = [e.shiftKey && w.anchor ? w.anchor : row, row];
  w.anchor = dragging[0];
  later();
  const over = m => { const r = +m.target.dataset?.row; if (r && r <= table().rows) { dragging = [dragging[0], r]; later(); } };
  grid.addEventListener("mousemove", over);
  addEventListener("mouseup", async () => {
    grid.removeEventListener("mousemove", over);
    const [a, b] = [...dragging].sort((p, q) => p - q);
    await command("select_rows", { rows: a === b ? String(a) : `${a}-${b}` });
    dragging = null; later();
  }, { once: true });
});
grid.addEventListener("dblclick", e => { if (e.target.dataset.col !== undefined) startEdit(); });

grid.addEventListener("keydown", e => {
  const t = table(), w = v();
  if (!t || e.target === editor || !t.columns.length) return;
  const ctrl = e.metaKey || e.ctrlKey, step = { ArrowUp: [-1, 0], ArrowDown: [1, 0], ArrowLeft: [0, -1], ArrowRight: [0, 1],
    PageUp: [-fits(), 0], PageDown: [fits(), 0], Tab: [0, e.shiftKey ? -1 : 1] }[e.key];
  if (step) {
    if (e.key === "Tab" && (w.col + step[1] < 0 || w.col + step[1] >= t.columns.length)) return;  // let the focus leave the grid
    const extend = e.shiftKey && e.key !== "Tab", from = extend ? [w.row2, w.col2] : [w.row, w.col];
    if (ctrl) moveTo(step[0] ? (step[0] < 0 ? 1 : t.rows) : from[0], step[1] ? (step[1] < 0 ? 0 : t.columns.length - 1) : from[1], extend);
    else moveTo(from[0] + step[0], from[1] + step[1], extend);
  } else if (ctrl && e.key.toLowerCase() === "z") command(e.shiftKey ? "redo" : "undo");
  else if (ctrl && e.key.toLowerCase() === "a") command("select_rows", { rows: "all" });
  else if (ctrl) return;
  else if (e.key === "Home") moveTo(w.row, 0);
  else if (e.key === "End") moveTo(w.row, t.columns.length - 1);
  else if (e.key === "Delete" || e.key === "Backspace") clearCells();
  else if (e.key === "Enter" || e.key === "F2") startEdit();
  else if (e.key.length === 1) startEdit(e.key);
  else return;
  e.preventDefault();
});

// ---- typing in cells

function startEdit(typed) {
  const t = table(), w = v(), c = t.columns[w.col];
  if (!c) return;
  if (c.formula) return say(`"${c.name}" is worked out by a formula. Change the formula in the panel on the right, or press Remove formula to type values.`);
  const old = w.row <= t.rows ? rowAt(w.row - 1)?.cells?.[w.col] ?? "" : "";
  let x = numWidth();
  for (let i = 0; i < w.col; i++) x += widthOf(t.columns[i]);
  const top = scaled() ? scrolled() + (w.row - 1 - topRow()) * ROW : (w.row - 1) * ROW;
  editor = h("input", { className: "edit", value: typed ?? String(old), style: `left:${x}px;top:${top}px;width:${Math.max(widthOf(c), 120)}px`,
    "aria-label": `${c.name}, row ${w.row}` });
  Object.assign(editor, { row: w.row, column: c.name, old: String(old), of: t.variable });
  editor.addEventListener("keydown", async e => {
    if (e.key === "Escape") { stopEdit(); grid.focus(); }
    else if (e.key === "Enter" || e.key === "Tab") {
      e.preventDefault();
      const by = e.key === "Enter" ? [e.shiftKey ? -1 : 1, 0] : [0, e.shiftKey ? -1 : 1];
      if (await finishEdit()) { grid.focus(); moveTo(w.row + by[0], w.col + by[1]); }
    }
    e.stopPropagation();
  });
  editor.addEventListener("blur", () => finishEdit());
  body.append(editor);
  editor.focus();
  if (typed === undefined) editor.select(); else editor.setSelectionRange(1, 1);
}

function stopEdit() {
  const box = editor;
  editor = null;   // first, because taking away the box makes it lose the focus
  box?.remove();
  later();
}

/* Send what was typed. Returns false, and keeps the box open, if it isn't allowed. */
async function finishEdit() {
  const box = editor;
  if (!box || box.sending) return true;
  if (box.value === box.old || box.of !== current) { stopEdit(); return true; }
  box.sending = true;
  const done = await commandOrAsk("set_cells", { row: box.row, column: box.column, values: box.value === "" ? null : box.value }, () => grid.focus());
  box.sending = false;
  if (done === undefined) { if (editor === box) box.focus(); return false; }
  if (editor === box) stopEdit();
  return true;
}

function range() {
  const t = table(), w = v(), sort = (a, b) => a < b ? [a, b] : [b, a];
  const [r1, r2] = sort(w.row, w.row2), [c1, c2] = sort(w.col, w.col2);
  return { r1, r2: Math.min(r2, t.rows), c1, c2 };
}

async function copyText() {
  const { r1, r2, c1, c2 } = range(), rows = [];
  for (let start = r1; start <= r2; start += 10000)
    rows.push(...(await api(at(table(), `rows?start=${start}&count=${Math.min(10000, r2 - start + 1)}`))).rows);
  const safe = x => x === null ? "" : /[\t\n"]/.test(String(x)) ? '"' + String(x).replaceAll('"', '""') + '"' : String(x);
  return rows.map(r => r.slice(c1, c2 + 1).map(safe).join("\t")).join("\n");
}

const copy = () => attempt(async () => navigator.clipboard.writeText(await copyText()));

function readTabbed(text) {
  const rows = [[]];
  let cell = "", quoted = false, i = 0;
  text = text.replace(/\r\n?/g, "\n").replace(/\n$/, "");
  for (; i < text.length; i++) {
    const c = text[i];
    if (quoted) { if (c !== '"') cell += c; else if (text[i + 1] === '"') { cell += c; i++; } else quoted = false; }
    else if (c === '"' && cell === "") quoted = true;
    else if (c === "\t") { rows.at(-1).push(cell); cell = ""; }
    else if (c === "\n") { rows.at(-1).push(cell); cell = ""; rows.push([]); }
    else cell += c;
  }
  rows.at(-1).push(cell);
  return rows;
}

function paste(text) {
  const { r1, c1 } = range(), c = table().columns[c1];
  if (!text) return;
  if (!c) return say("Add a column before pasting.");
  return commandOrAsk("set_cells", { row: Math.min(v().row, v().row2, table().rows + 1) || r1, column: c.name, values: readTabbed(text) }, () => grid.focus());
}

async function pasteButton() {
  try { await paste(await navigator.clipboard.readText()); }
  catch { say(`The browser did not allow this. Click a cell and press ${/Mac/.test(navigator.platform) ? "Command" : "Ctrl"}+V instead.`); }
}

grid.addEventListener("copy", e => { if (e.target !== editor && table()) { e.preventDefault(); copy(); } });
grid.addEventListener("paste", e => { if (e.target !== editor && table()) { e.preventDefault(); paste(e.clipboardData.getData("text/plain")); } });

function clearCells() {
  const { r1, r2, c1, c2 } = range();
  if (r2 < r1) return;
  return command("set_cells", { row: r1, column: table().columns[c1].name,
    values: Array.from({ length: r2 - r1 + 1 }, () => Array(c2 - c1 + 1).fill(null)) });
}

// ------------------------------------------------------------ the settings panel

const quoteName = x => /^[A-Za-z_][A-Za-z0-9_.]*$/.test(x) && !["and", "or", "not", "in", "missing", "true", "false"].includes(x.toLowerCase())
  ? x : `[${x.replaceAll("]", "]]")}]`;
const quoteText = x => `"${x.replaceAll('"', '""')}"`;

/* A row of buttons of which one, or several, can be on. */
function options(all, on, change, { many = false, label = x => x, tidy = false } = {}) {
  let now = many ? [...on] : on;
  const box = h("div", { className: tidy ? "row" : "chips", role: "group" });
  const fill = () => box.replaceChildren(...all.map(x => {
    const is = many ? now.includes(x) : now === x, spot = many && is && now.length > 1 ? `${now.indexOf(x) + 1}. ` : "";
    return h("button", { type: "button", pressed: is, title: label(x), onclick: () => {
      now = many ? (is ? now.filter(y => y !== x) : [...now, x]) : x;
      fill(); change(now);
    } }, spot + label(x));
  }));
  fill();
  return box;
}

function formulaBox(value) {
  const box = h("textarea", { value, spellcheck: false, "aria-label": "Formula", placeholder: "body_mass_g / 1000" });
  const put = text => {
    const [a, b] = [box.selectionStart, box.selectionEnd];
    box.setRangeText(text, a, b, "end");
    if (text.endsWith("()")) box.selectionStart = box.selectionEnd = a + text.length - 1;
    box.focus();
  };
  const signs = ["+", "-", "*", "/", "^", "(", ")", "=", "<", ">", "and", "or", "not"];
  const pieces = h("div", {},
    h("h3", {}, "Put in a sign"), h("div", { className: "chips" }, signs.map(s => h("button", { type: "button", onclick: () => put(` ${s} `) }, s))),
    h("h3", {}, "Put in a column"), h("div", { className: "chips" }, table().columns.map(c => h("button", { type: "button", onclick: () => put(quoteName(c.name)) }, c.name))),
    h("h3", {}, "Put in a function"), h("div", { className: "chips" }, catalogue.formula_functions.map(f =>
      h("button", { type: "button", title: `${f.signature}\n${f.description}`, onclick: () => put(f.name + "()") }, f.name + "()"))));
  return { box, pieces };
}

const names = () => table().columns.map(c => c.name);
const type = (...kinds) => table().columns.filter(c => kinds.includes(c.type)).map(c => c.name);
const others = () => state.tables.filter(t => t.variable !== current);
const act = (label, go) => h("div", { className: "do" }, h("button", { type: "button", className: "main", onclick: go }, label), " ",
  h("button", { type: "button", onclick: () => { panel = "column"; draw(); } }, "Cancel"));
const field = (label, input) => [h("h3", {}, label), h("div", { className: "row" }, input)];
const text = (value, label) => h("input", { value, "aria-label": label });
const done = made => { if (made !== undefined) { panel = "column"; draw(); } };

/* A tree of the folders on this computer and the files in them that Fly can open. Each folder is read when it is opened.
   choose(folder, file, byHand) is told what was picked, with no file for a folder. open(file) is told of a double click or Enter. */
function folderTree({ choose, open }) {
  const box = h("div", { className: "tree", role: "tree", "aria-label": "Files" }, "Looking...");
  const same = (a, b) => a.normalize().toLowerCase() === b.normalize().toLowerCase();
  const steps = path => path.split(separator).filter(Boolean);
  let separator = "/", places = [], picked = null, latest = 0;

  function item(name, path, parent, bytes) {
    const n = { name, path, parent, folder: bytes === undefined, items: [], read: false, isOpen: false };
    n.row = h("div", { className: "item", title: path, style: `padding-left:${4 + 14 * (parent ? parent.level + 1 : 0)}px` },
      h("span", { className: "arrow", onclick: e => { if (!n.folder) return; e.stopPropagation(); pick(n); attempt(() => n.isOpen ? shut(n) : expand(n)); } }, n.folder ? "▸" : ""),
      h("span", { className: n.folder ? "name folder" : "name" }, name), n.folder ? null : h("small", {}, size(bytes)));
    n.row.addEventListener("click", () => { pick(n); if (n.folder) attempt(() => expand(n)); });
    n.row.addEventListener("dblclick", () => { if (!n.folder) open(n.path); });
    n.level = parent ? parent.level + 1 : 0;
    n.group = h("div", { role: "group", hidden: true });
    n.box = h("div", { role: "treeitem", tabIndex: -1, "aria-label": name, "aria-level": n.level + 1, "aria-selected": false }, n.row, n.group);
    if (n.folder) n.box.setAttribute("aria-expanded", false);
    n.box.item = n;
    return n;
  }
  const inside = (parent, name, bytes) =>
    item(name, parent.path + (parent.path.endsWith(separator) ? "" : separator) + name, parent, bytes);

  function pick(n, focus = true) {
    if (picked) { picked.box.setAttribute("aria-selected", false); picked.box.tabIndex = -1; }
    picked = n; latest++;   // picking something ends any search still going on
    n.box.setAttribute("aria-selected", true); n.box.tabIndex = 0;
    if (focus) n.box.focus({ preventScroll: true });
    n.row.scrollIntoView({ block: "nearest" });
    choose(n.folder ? n.path : n.parent.path, n.folder ? null : n.path, focus);
  }

  function shut(n) {
    n.isOpen = false; n.group.hidden = true; n.box.setAttribute("aria-expanded", false); n.row.firstChild.textContent = "▸";
  }
  function unfold(n) {
    n.isOpen = true; n.group.hidden = false; n.box.setAttribute("aria-expanded", true); n.row.firstChild.textContent = "▾";
  }
  function fill(n, found) {
    n.items = [...found.folders.map(x => inside(n, x)), ...found.files.map(x => inside(n, x.name, x.bytes))];
    n.read = true;
    n.group.replaceChildren(...n.items.length ? n.items.map(x => x.box)
      : [h("p", { style: `padding-left:${22 + 14 * (n.level + 1)}px` }, "No folders, and no files that Fly can open.")]);
  }
  /* Opening a folder reads it again, so that new files are there. */
  async function expand(n) {
    if (n.isOpen) return;
    const found = await look(n.path);
    if (n.isOpen) return;
    fill(n, found); unfold(n);
  }

  /* Open every folder on the way to this one. A folder on the way that may not be looked in shows only the next step. */
  async function goTo(folder) {
    const turn = ++latest;
    const [found, all] = await Promise.all([folder === undefined ? api("files") : look(folder), places.length ? null : api("places")]);
    if (turn !== latest) return;
    separator = found.separator;
    if (all) { places = all.map(p => item(p.name, p.folder)); box.replaceChildren(...places.map(p => p.box)); }
    const way = steps(found.folder);
    const holds = p => { const s = steps(p.path); return s.length <= way.length && s.every((x, i) => same(x, way[i])); };
    let n = places.find(holds);
    if (!n) { n = item(found.folder, found.folder); places.push(n); box.append(n.box); }
    for (const name of way.slice(steps(n.path).length)) {
      if (!n.read) {
        const there = await look(n.path).catch(() => ({ folders: [], files: [] }));
        if (turn !== latest) return;
        fill(n, there);
      }
      let next = n.items.find(x => x.folder && x.name === name) ?? n.items.find(x => x.folder && same(x.name, name));
      if (!next) { next = inside(n, name); if (!n.items.length) n.group.replaceChildren(); n.items.unshift(next); n.group.prepend(next.box); }
      unfold(n); n = next;
    }
    fill(n, found); unfold(n); pick(n, false);
    n.row.scrollIntoView({ block: "center" });
  }
  const look = path => api("files?folder=" + encodeURIComponent(path));

  box.addEventListener("keydown", e => {
    const n = e.target.item;
    if (!n || e.metaKey || e.ctrlKey || e.altKey) return;
    const shown = [...box.querySelectorAll("[role=treeitem]")].filter(x => x.offsetParent), i = shown.indexOf(n.box);
    const step = { ArrowDown: shown[i + 1], ArrowUp: shown[i - 1], Home: shown[0], End: shown.at(-1) };
    if (e.key in step) { if (step[e.key]) pick(step[e.key].item); }
    else if (e.key === "ArrowRight") { if (n.isOpen) { if (n.items.length) pick(n.items[0]); } else if (n.folder) attempt(() => expand(n)); }
    else if (e.key === "ArrowLeft") { if (n.isOpen) shut(n); else if (n.parent) pick(n.parent); }
    else if (e.key === "Enter") { if (n.folder) attempt(() => expand(n)); else open(n.path); }
    else return;
    e.preventDefault();
  });
  return { box, goTo };
}

const size = bytes => bytes < 1000 ? `${bytes} bytes` : bytes < 1e6 ? `${Math.round(bytes / 1000)} KB` : `${(bytes / 1e6).toFixed(1)} MB`;

/* The Folder box and the tree below it, kept in step. Used by Open and Save. */
function folderChooser(start, choose, open = () => {}) {
  let held = false, before = "", now = "";   // held: a path is being written, so the tree must not change it
  const path = text("", "Folder");
  const tree = folderTree({
    choose(folder, file, byHand) {
      if (byHand) held = false;
      if (!held) path.value = folder;
      state.folder = now = folder;
      choose(file, file && file.slice(folder.length).replace(/^[/\\]/, ""));
    }, open });
  const go = () => { held = false; return attempt(() => tree.goTo(path.value)); };
  path.addEventListener("focus", () => { held = true; before = path.value; });
  path.addEventListener("input", () => { held = true; });
  path.addEventListener("blur", () => { if (held && path.value === before) { held = false; path.value = now; } });
  path.addEventListener("keydown", e => { if (e.key === "Enter") go(); });
  attempt(() => start ? tree.goTo(start).catch(() => tree.goTo()) : tree.goTo());   // without a start, where a file was last opened from
  return { path, parts: [h("h3", {}, "Folder"), h("div", { className: "row" }, path, h("button", { type: "button", onclick: go }, "Go")), tree.box] };
}
let savedIn;                 // the folder last saved in, where Save starts next time

const PANELS = {
  open() {
    const marks = { auto: "Decide from the file", ".": "Point: 1.5", ",": "Comma: 1,5" };
    const noSheets = "Choose an Excel file to see its sheets here.";
    let mark = "auto", file = null, sheet = null;
    const sheets = h("div", { role: "group", "aria-label": "Sheet" }, h("p", {}, noSheets));
    const first = h("input", { type: "number", min: 1, "aria-label": "First row", placeholder: "auto" });
    const go = () => {
      if (first.validity.badInput) return say("The first row must be a whole number.");
      return open(file, { decimal_mark: mark, ...(sheet !== null && { sheet }), ...(first.value && { first_row: +first.value }) });
    };
    const showSheets = async () => {
      const wanted = file;
      sheet = null;
      if (!/\.xls[xm]$/i.test(wanted ?? "")) return sheets.replaceChildren(h("p", {}, wanted ? "This file has no sheets. Only Excel files do." : noSheets));
      sheets.replaceChildren(h("p", {}, "Looking..."));
      const found = await api("sheets?path=" + encodeURIComponent(wanted)).catch(e => e);
      if (file !== wanted) return;   // another file was chosen in the meantime
      if (found instanceof Error) return sheets.replaceChildren(h("p", {}, found.message));
      if (found.sheets.length > 1) sheet = found.first;   // a script need not name the only sheet
      sheets.replaceChildren(options(found.sheets, found.first, x => { if (found.sheets.length > 1) sheet = x; }));
    };
    const name = h("span", {}, "Open"), button = h("button", { type: "button", className: "main", disabled: true, onclick: go }, name);
    const folder = folderChooser(undefined, (chosen, called) => {
      button.disabled = !chosen;
      name.textContent = chosen ? `Open ${called}` : "Open";
      if (chosen !== file) { file = chosen; showSheets(); }
    }, chosen => { file = chosen; go(); });
    return [h("div", { className: "files" }, h("h2", {}, "Open a file"), folder.parts,
      h("h3", {}, "Sheet"), sheets,
      h("h3", {}, "First row"), h("div", { className: "row" }, first, h("span", { style: "align-self:center" }, "The row with the column names. Empty: Fly finds it.")),
      h("h3", {}, "Decimal mark"), options(Object.keys(marks), mark, x => { mark = x; }, { label: x => marks[x] }),
      h("div", { className: "do" }, button, " ", h("button", { type: "button", onclick: () => { panel = "column"; draw(); } }, "Cancel")),
      h("h3", {}, "Sample data"), h("div", {}, h("button", { type: "button", onclick: openSample }, "penguins.csv (344 penguins)")))];
  },
  save() {
    let kind = ".flytable";
    const t = table(), path = text(t.name, "File name"), ending = /\.(flytable|csv|tsv)$/i, format = h("div");
    const drawFormat = () => format.replaceChildren(options([".flytable", ".csv", ".tsv"], kind, x => { kind = x; }, { tidy: true }));
    drawFormat();
    const { path: folder, parts } = folderChooser(savedIn, (file, called) => {
      if (!file) return;
      path.value = called.replace(/\.(flytable|csv|tsv|txt)$/i, "");   // a file that is chosen is one to replace
      if (ending.test(called)) { kind = called.match(ending)[0].toLowerCase(); drawFormat(); }
    });
    const go = async (sure = false) => {
      const file = path.value.replace(ending, "") + kind, whole = /^([/~\\]|[A-Za-z]:)/.test(file);
      if (!whole && !folder.value.trim()) return say("Choose a folder first.");
      const full = whole ? file : `${folder.value.replace(/[/\\]$/, "")}/${file}`, cut = Math.max(full.lastIndexOf("/"), full.lastIndexOf("\\"));
      const place = full.slice(0, cut) || "/";
      if (!sure) {
        const there = await attempt(() => api("files?folder=" + encodeURIComponent(place)));
        if (!there) return;
        if (there.files.some(f => f.name.toLowerCase() === full.slice(cut + 1).toLowerCase()))
          return say(`There is already a file called "${full.slice(cut + 1)}" in that folder.`, false, h("button", { onclick: () => go(true) }, "Replace it"));
      }
      const saved = await command("save", { path: full });
      if (saved !== undefined) { savedIn = place; done(saved); say(`Saved as ${full}`, true); }
    };
    return [h("div", { className: "files" }, h("h2", {}, `Save ${t.name}`), field("Name", path), parts, h("h3", {}, "Format"), format,
      h("p", {}, ".flytable keeps everything, including types, formulas and excluded rows. .csv and .tsv keep only names and values, for other programs."),
      act("Save", () => go()))];
  },
  rename() {
    const name = text(table().name, "Table name");
    return [h("h2", {}, "Rename the table"), ...field("New name", name), act("Rename", async () => done(await command("rename_table", { name: name.value })))];
  },
  add_rows() {
    let where = "At the end";
    const count = h("input", { type: "number", min: 1, value: 1, "aria-label": "How many" }), row = v().row;
    return [h("h2", {}, "Add rows"), ...field("How many", count), h("h3", {}, "Where"),
      options(["At the end", `Above row ${row}`], where, x => { where = x; }, { tidy: true }),
      act("Add rows", async () => done(await command("add_rows", { count: +count.value, ...(where !== "At the end" && { position: row }) })))];
  },
  sort() {
    let by = v().columns.slice(), down = "Smallest first";
    return [h("h2", {}, "Sort the rows"), h("h3", {}, "Sort by (press the most important first)"),
      options(names(), by, x => { by = x; }, { many: true }), h("h3", {}, "Direction"),
      options(["Smallest first", "Largest first"], down, x => { down = x; }, { tidy: true }), h("p", {}, "Missing values go last."),
      act("Sort", async () => done(await command("sort_rows", { by, ...(down === "Largest first" && { descending: true }) })))];
  },
  fill() {
    let into = v().columns[0] ?? names()[0];
    const value = text("", "Value");
    return [h("h2", {}, `Fill the ${table().selected.toLocaleString()} selected rows`), h("h3", {}, "Column"),
      options(table().columns.filter(c => !c.formula).map(c => c.name), into, x => { into = x; }), ...field("Value (leave empty for missing)", value),
      act("Fill", async () => done(await commandOrAsk("fill_cells", { column: into, value: value.value === "" ? null : value.value }, done)))];
  },
  add_column() {
    let kind = "number";
    const name = text(`Column ${table().columns.length + 1}`, "Column name"), f = formulaBox(""), extra = h("div", { hidden: true }, h("h3", {}, "Formula"), f.box);
    f.pieces.hidden = true;
    return [h("h2", {}, "Add a column"), ...field("Name", name), h("h3", {}, "It will hold"),
      options(["number", "text", "date", "formula"], kind, x => { kind = x; extra.hidden = f.pieces.hidden = x !== "formula"; }, { tidy: true }), extra,
      act("Add column", async () => {
        const made = await command("add_column", { name: name.value, ...(kind === "formula" ? { formula: f.box.value } : { type: kind }) });
        if (made !== undefined) { v().columns = [name.value.trim()]; done(made); moveTo(v().row, table().columns.length - 1); }
      }), f.pieces];
  },
  subset() {
    let rows = table().selected ? "Selected rows" : "All rows", columns = [];
    const which = { "Selected rows": "selected", "All rows": "all", "Rows not excluded": "included" }, name = text(`${table().name} subset`, "Name");
    return [h("h2", {}, "Copy part of the table"), h("h3", {}, "Rows"), options(Object.keys(which), rows, x => { rows = x; }, { tidy: true }),
      h("h3", {}, "Columns (choose none for all)"), options(names(), columns, x => { columns = x; }, { many: true }), ...field("Name of the new table", name),
      act("Make table", () => command("subset", { rows: which[rows], name: name.value, ...(columns.length && { columns }) }))];
  },
  summarize() {
    const able = type("number", "date");
    let columns = v().columns.filter(x => able.includes(x)), by = [], statistics = ["count", "mean", "sd"];
    const name = text(`${table().name} summary`, "Name");
    return [h("h2", {}, "Summarize by group"), h("h3", {}, "Columns to summarize"), options(able, columns, x => { columns = x; }, { many: true }),
      h("h3", {}, "One row for each"), options(names(), by, x => { by = x; }, { many: true }),
      h("h3", {}, "Statistics"), options(catalogue.statistics.map(s => s.name), statistics, x => { statistics = x; }, { many: true }), ...field("Name of the new table", name),
      act("Make table", () => command("summarize", { columns, by, statistics, name: name.value }))];
  },
  stack() {
    let columns = v().columns.length > 1 ? v().columns.slice() : [];
    const label = text("label", "Label column"), value = text("value", "Value column"), name = text(`${table().name} stacked`, "Name");
    return [h("h2", {}, "Stack columns into one"), h("p", {}, "Turns several columns into one long column, with another saying which each value came from."),
      h("h3", {}, "Columns to stack"), options(names(), columns, x => { columns = x; }, { many: true }), ...field("Column of labels", label), ...field("Column of values", value),
      ...field("Name of the new table", name), act("Make table", () => command("stack", { columns, label: label.value, value: value.value, name: name.value }))];
  },
  split() {
    let labels = null, values = null, by = [];
    const name = text(`${table().name} split`, "Name");
    return [h("h2", {}, "Split a column into several"), h("p", {}, "Makes one new column for each label. The opposite of stack."),
      h("h3", {}, "Labels: these become the column names"), options(names(), labels, x => { labels = x; }), h("h3", {}, "Values: these fill the new columns"), options(names(), values, x => { values = x; }),
      h("h3", {}, "One row for each (choose none for all the other columns)"), options(names(), by, x => { by = x; }, { many: true }), ...field("Name of the new table", name),
      act("Make table", () => labels && values ? command("split", { labels, values, name: name.value, ...(by.length && { by }) }) : say("Choose the labels and the values first."))];
  },
  join() {
    let other = others()[0], by = [], keep = "matching";
    const shared = h("div"), keeps = { matching: "Only rows that match", first_table: `Every row of ${table().name}`, both_tables: "Every row of both" };
    const share = () => { const both = names().filter(x => other.columns.some(c => c.name === x)); by = [];
      shared.replaceChildren(both.length ? options(both, by, x => { by = x; }, { many: true }) : h("p", {}, "These tables have no column names in common. Rename a column so that they match.")); };
    share();
    const name = text(`${table().name} joined`, "Name");
    return [h("h2", {}, "Join another table's columns"), h("h3", {}, "Other table"), options(others(), other, x => { other = x; share(); }, { label: t => t.name }),
      h("h3", {}, "Match rows by"), shared, h("h3", {}, "Keep"), options(Object.keys(keeps), keep, x => { keep = x; }, { label: k => keeps[k] }), ...field("Name of the new table", name),
      act("Make table", () => command("join", { other: other.name, by, keep, name: name.value }))];
  },
  append() {
    let other = others()[0];
    const name = text(`${table().name} appended`, "Name");
    return [h("h2", {}, "Append another table's rows"), h("p", {}, "Columns are matched by name."), h("h3", {}, "Other table"),
      options(others(), other, x => { other = x; }, { label: t => t.name }), ...field("Name of the new table", name),
      act("Make table", () => command("append", { other: other.name, name: name.value }))];
  },
  column() {
    const c = column(v().columns[0]);
    if (!c) return [h("h2", {}, "Column"), h("p", {}, "Click a column heading or a cell to see and change its settings here.")];
    const set = settings => command("set_column", { column: c.name, ...settings });
    const name = text(c.name, "Column name"), units = text(c.units, "Units"), note = text(c.description, "Description"), f = formulaBox(c.formula ?? "");
    const onEnter = (input, go) => { input.addEventListener("keydown", e => { if (e.key === "Enter") go(); }); return input; };
    const rename = async () => { const to = name.value.trim(); if (await command("rename_column", { column: c.name, name: to }) !== undefined) { v().columns = [to]; v().widths[to] = v().widths[c.name]; draw(); } };
    const retype = async kind => {
      if (await commandOrAsk("set_column", { column: c.name, type: kind }) === undefined) { panelKey = ""; drawPanel(); }
    };
    const facts = h("div", {}, "Working...");
    drawFacts(c, facts);
    return [h("h2", {}, c.name),
      ...field("Name", onEnter(name, rename)).with(1, h("div", { className: "row" }, name, h("button", { onclick: rename }, "Rename"))),
      h("h3", {}, "Holds"), options(["number", "text", "date"], c.type, retype, { tidy: true }),
      h("h3", {}, "Treat as"), options(MEASURES, c.measure, async x => { if (await set({ measure: x }) === undefined) { panelKey = ""; drawPanel(); } }, { tidy: true }),
      c.type === "number" && [h("h3", {}, "Decimals shown"), options(["auto", 0, 1, 2, 3, 4, 5, 6], c.decimals ?? "auto", x => set({ decimals: x }), { tidy: true, label: String })],
      h("h3", {}, "Units"), h("div", { className: "row" }, onEnter(units, () => set({ units: units.value })), h("button", { onclick: () => set({ units: units.value }) }, "Set units")),
      h("h3", {}, "Description"), h("div", { className: "row" }, onEnter(note, () => set({ description: note.value })), h("button", { onclick: () => set({ description: note.value }) }, "Set description")),
      facts,
      h("h3", {}, "Formula"), f.box, h("div", { className: "row" },
        h("button", { onclick: () => command("set_formula", { column: c.name, formula: f.box.value }) }, "Set formula"),
        h("button", { disabled: !c.formula, onclick: () => command("remove_formula", { column: c.name }) }, "Remove formula")),
      f.pieces];
  },
};

/* Statistics for amounts; counts of each value for groups. */
async function drawFacts(c, box) {
  try {
    if (c.measure === "continuous") {
      const { result } = await api(at(table(), "column_statistics"), { columns: c.name });
      const r = Object.fromEntries(result.columns.map((x, i) => [x.name, result.rows[0][i]]));
      const neat = x => typeof x === "number" ? String(+x.toPrecision(6)) : x;
      const lines = Object.entries(r).filter(([k, x]) => !["column", "type", "measure"].includes(k) && x !== null);
      box.replaceChildren(h("h3", {}, "Statistics"), h("table", {}, lines.map(([k, x]) => h("tr", {}, h("td", {}, k), h("td", { className: "n" }, neat(x))))));
      return;
    }
    const { result } = await api(at(table(), "value_counts"), { column: c.name });
    const rows = result.rows.slice(0, 200), most = Math.max(1, ...rows.map(r => r[1])), inputs = new Map();
    const same = x => `${quoteName(c.name)} = ${c.type === "number" ? x : quoteText(String(x))}`;
    const earlier = i => { const all = result.rows.map(r => r[0]); [all[i - 1], all[i]] = [all[i], all[i - 1]]; command("set_column", { column: c.name, order: all }); };
    const replaceAll = () => {
      const changes = Object.fromEntries([...inputs].filter(([, e]) => e.value !== "").map(([k, e]) => [k, e.value]));
      if (!Object.keys(changes).length) return say("Write a new value beside at least one of the values first.");
      commandOrAsk("replace_values", { column: c.name, changes });
    };
    box.replaceChildren(h("h3", {}, `Values (${result.rows.length.toLocaleString()})`), h("p", {}, "Press a value to select its rows."),
      h("table", { className: "values" }, rows.map(([x, n], i) => {
        const input = text("", `New value for ${x}`);
        input.placeholder = "new value"; input.disabled = !!c.formula; inputs.set(String(x), input);
        return h("tr", {}, h("td", {}, h("button", { className: "value", title: String(x), onclick: () => command("select_rows", { rows: same(x) }) }, String(x)),
          h("div", { className: "bar", style: `width:${n / most * 100}%` })), h("td", { className: "n" }, n.toLocaleString()), h("td", {}, input),
          h("td", {}, h("button", { disabled: i === 0, title: "Put this value earlier in the order", "aria-label": `Move ${x} earlier`, onclick: () => earlier(i) }, "↑")));
      })),
      rows.length < result.rows.length ? h("p", {}, `Showing the first ${rows.length}.`) : "",
      h("div", { className: "row", style: "margin-top:6px" }, h("button", { disabled: !!c.formula, onclick: replaceAll }, "Replace values"),
        h("button", { onclick: () => command("select_rows", { rows: `is_missing(${quoteName(c.name)})` }) }, "Select missing")));
  } catch (e) { box.replaceChildren(h("p", {}, e.message)); }
}

function drawPanel() {
  const t = table();
  if (!t && !["open", "column"].includes(panel)) panel = "column";
  if (["join", "append"].includes(panel) && state.tables.length < 2) panel = "column";
  const key = panel === "open" ? "open" : panel === "save" ? JSON.stringify(["save", current, t.name]) : panel === "column" ? JSON.stringify(["column", current, t?.version, t && v().columns[0]])
    : JSON.stringify([panel, current, t.selected, t.columns.map(c => c.name), state.tables.length]);
  if (key === panelKey) return;
  $("panel").classList.toggle("wide", ["open", "save"].includes(panel));
  const spot = panelKey.split(",").slice(0, 2).join() === key.split(",").slice(0, 2).join() ? $("panel").scrollTop : 0;
  panelKey = key;
  if (!t && panel === "column") $("panel").replaceChildren(h("h2", {}, "Settings"), h("p", {}, "Open a table to see its columns' settings here."));
  else $("panel").replaceChildren(...PANELS[panel]().flat().filter(Boolean));
  $("panel").scrollTop = spot;
}

// ------------------------------------------------------------ script and commands

$("copy-script").addEventListener("click", () => attempt(async () => { await navigator.clipboard.writeText((await api("script")).script); say("Script copied.", true); }));
$("save-script").addEventListener("click", () => {
  const path = text(`${state.folder}/script.fly`, "Script file");
  path.style.flex = "1";
  say("Save the script as", true, path, h("button", { onclick: () => attempt(async () => { await api("save_script", { path: path.value }); say(`Saved as ${path.value}`, true); }) }, "Save"));
  $("message").firstChild.style.flex = "none";
});
$("run").addEventListener("click", run);
$("stop").addEventListener("click", () => api("stop", {}).catch(e => say(e.message)));
$("help").addEventListener("click", () => attempt(async () => output((await api("run", { script: "help()" })).output)));
$("commands").addEventListener("keydown", e => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) { e.preventDefault(); run(); } });

function output(text) { $("output").textContent = text; $("output").scrollTop = 0; }

function run() {
  const script = $("commands").value;
  if (!script.trim()) return;
  let made = null, analyzed = null;   // the last graph or analysis that a line was the value of
  return attempt(async () => {
    $("run").disabled = true;
    try {
      const { output: text, error, graph, analysis } = await api("run", { script });
      output([text, error && "Error: " + error].filter(Boolean).join("\n") || "Done.");
      made = graph; analyzed = analysis;
    } finally { $("run").disabled = false; }
    await refresh();
    if (made && state.tables.some(t => t.variable === made.table)) openGraph(made.table, made.settings);
    if (analyzed && state.tables.some(t => t.variable === analyzed.table)) openAnalysis(analyzed);
  });
}

const openSample = () => attempt(async () => { const f = await api("files"); await open(f.sample + f.separator + "penguins.csv"); });

// ------------------------------------------------------------ drawing everything

function draw() {
  const t = table();
  if (t) {
    const w = v();
    w.columns = w.columns.filter(x => column(x));
    for (const k of ["col", "col2"]) w[k] = Math.max(0, Math.min(w[k], t.columns.length - 1));
    for (const k of ["row", "row2"]) w[k] = Math.max(1, Math.min(w[k], t.rows + 1));
  }
  if (!t) looking = "data";
  $("grid").hidden = $("panel").hidden = $("operations").hidden = looking !== "data";
  $("chooser").hidden = isAnalysis(looking);   // selecting rows changes the table and a graph, but never a report
  $("graphit").hidden = looking !== "graph";
  $("analysis").hidden = !isAnalysis(looking);
  document.querySelector("footer").classList.toggle("short", looking !== "data");
  document.title = t ? `${t.name} - Fly` : "Fly";
  drawTools(); drawTables(); drawCounts(); drawPanel();
  if ($("script").textContent !== state.script) { $("script").textContent = state.script; $("script").scrollTop = 1e9; }
  later();
  if (looking === "graph") drawGraphIt();
  if (isAnalysis(looking)) drawAnalysis();
}

/* Other programs can change the same tables through the API, so look for news. */
const polling = setInterval(() => { if (catalogue && !busy && !editor && !document.hidden) refresh(true).catch(() => {}); }, 2000);

/* Begin once the other scripts are here too, because drawing uses them. */
addEventListener("DOMContentLoaded", async () => {
  try { catalogue = await api("commands"); await refresh(); if (!table()) draw(); }
  catch (e) { say(e.message); }
});
