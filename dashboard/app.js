"use strict";
/* NOVA Command Center: talks to the FastAPI backend that serves this page.
   All DOM is built with textContent/createElement (never innerHTML), so
   user-supplied text such as emergency descriptions cannot inject markup. */

const SEVERITY_LEVELS = [
  { min: 8, label: "Critical", cls: "sev-critical", color: "#ef4444" },
  { min: 6, label: "High",     cls: "sev-high",     color: "#f97316" },
  { min: 4, label: "Moderate", cls: "sev-moderate", color: "#eab308" },
  { min: 0, label: "Low",      cls: "sev-low",      color: "#22c55e" },
];
const UNITS = {
  ambulance:  { letter: "A", label: "Ambulance",  color: "#38bdf8" },
  fire_truck: { letter: "F", label: "Fire truck", color: "#c084fc" },
  police:     { letter: "P", label: "Police",     color: "#2dd4bf" },
};
const EM_LABEL = { medical: "Medical", accident: "Accident", fire: "Fire", crime: "Crime" };
const STATUS_COLOR = { pending: "#ef4444", partial: "#eab308", assigned: "#22c55e", resolved: "#64748b" };
const TRAFFIC_STEPS = [1, 2, 4, 8];
const SVG_NS = "http://www.w3.org/2000/svg";

const state = {
  city: null, nodeIndex: {}, emergencies: [], resources: [], assignments: [],
  metrics: null, compare: null, routeMode: "active", selectedNode: null, online: false,
};

/* ---------- small helpers ---------- */
const $ = (id) => document.getElementById(id);
const severityOf = (score) => SEVERITY_LEVELS.find((l) => score >= l.min);
const fmt = (n, d = 1) => (n === null || n === undefined || Number.isNaN(n) ? "—" : Number(n).toFixed(d));
const pct = (n) => (n === null || n === undefined ? "—" : `${(n * 100).toFixed(1)}%`);

function build(node, attrs, kids) {
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k.startsWith("on") && typeof v === "function") node.addEventListener(k.slice(2), v);
    else node.setAttribute(k, v === true ? "" : String(v));
  }
  for (const kid of kids.flat()) {
    if (kid === null || kid === undefined || kid === false) continue;
    node.appendChild(typeof kid === "object" ? kid : document.createTextNode(String(kid)));
  }
  return node;
}
const el = (tag, attrs, ...kids) => build(document.createElement(tag), attrs, kids);
const svg = (tag, attrs, ...kids) => build(document.createElementNS(SVG_NS, tag), attrs, kids);

function nodeLabel(id) {
  const size = state.city ? state.city.size : 8;
  return `node ${id} (row ${Math.floor(id / size)}, col ${id % size})`;
}

function toast(message, kind = "info") {
  const box = $("toast");
  const t = el("div", { class: `toast ${kind}` }, message);
  box.appendChild(t);
  setTimeout(() => t.remove(), kind === "error" ? 7000 : 4500);
}

async function api(path, { method = "GET", body } = {}) {
  const res = await fetch(path, {
    method,
    headers: body ? { "Content-Type": "application/json" } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!res.ok) {
    let msg = res.statusText || `HTTP ${res.status}`;
    try {
      const j = await res.json();
      msg = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail);
    } catch (_) { /* keep default message */ }
    throw new Error(msg);
  }
  return res.json();
}

function setOnline(online) {
  state.online = online;
  const pill = $("api-status");
  pill.textContent = online ? "API online" : "API offline";
  pill.className = `pill ${online ? "online" : "offline"}`;
}

/* ---------- data loading ---------- */
async function loadCity() {
  state.city = await api("/city");
  state.nodeIndex = Object.fromEntries(state.city.nodes.map((n) => [n.id, n]));
  for (const input of document.querySelectorAll('input[name="location"]')) {
    input.max = String(state.city.nodes.length - 1);
  }
}

async function refresh() {
  try {
    if (!state.city) await loadCity();
    const [em, un, asg, met] = await Promise.all([
      api("/emergencies"), api("/resources"), api("/assignments"), api("/metrics"),
    ]);
    Object.assign(state, { emergencies: em, resources: un, assignments: asg, metrics: met });
    setOnline(true);
    renderAll();
  } catch (err) {
    setOnline(false);
  }
}

/* ---------- rendering: KPIs ---------- */
function renderKpis() {
  const open = state.emergencies.filter((e) => e.status !== "resolved");
  const waiting = open.filter((e) => e.status === "pending" || e.status === "partial");
  const critical = open.filter((e) => e.severity >= 8).length;
  const avail = state.resources.filter((r) => r.status === "available").length;
  const m = state.metrics || {};
  const cards = [
    { label: "Open emergencies", value: open.length, sub: `${critical} critical`, alert: critical > 0 },
    { label: "Awaiting units", value: waiting.length, sub: "pending or partially served", alert: waiting.length > 0 && critical > 0 },
    { label: "Units available", value: avail, sub: `of ${state.resources.length} total` },
    { label: "Fleet utilization", value: pct(m.resource_utilization), sub: "units currently dispatched" },
    { label: "Average ETA", value: m.avg_eta_minutes == null ? "—" : `${fmt(m.avg_eta_minutes)} min`,
      sub: m.max_eta_minutes == null ? "no dispatches yet" : `slowest ${fmt(m.max_eta_minutes)} min` },
  ];
  $("kpis").replaceChildren(...cards.map((c) =>
    el("div", { class: `kpi${c.alert ? " alert" : ""}` },
      el("div", { class: "label" }, c.label),
      el("div", { class: "value" }, String(c.value)),
      el("div", { class: "sub" }, c.sub))));
}

/* ---------- rendering: map ---------- */
function trafficClass(m) { return m <= 1 ? "t0" : m <= 2 ? "t1" : m <= 4 ? "t2" : "t3"; }

function routesToDraw() {
  const toRoute = (a, preview) => ({ path: a.path, type: a.resource_type, preview });
  if (state.routeMode === "active") return state.assignments.map((a) => toRoute(a, false));
  if ((state.routeMode === "greedy" || state.routeMode === "optimal") && state.compare) {
    return state.compare.strategies[state.routeMode].assignments.map((a) => toRoute(a, true));
  }
  return [];
}

function groupByNode(items) {
  const groups = {};
  for (const it of items) (groups[it.location] = groups[it.location] || []).push(it);
  return groups;
}

function renderMap() {
  const root = $("map");
  root.replaceChildren();
  const city = state.city;
  if (!city) return;
  const pad = 40, span = 560;
  const cell = city.size > 1 ? span / (city.size - 1) : 0;
  const pos = (id) => { const n = state.nodeIndex[id]; return [pad + n.x * cell, pad + n.y * cell]; };

  const gEdges = svg("g"), gRoutes = svg("g"), gNodes = svg("g"), gUnits = svg("g"), gEm = svg("g");

  for (const e of city.edges) {
    const [x1, y1] = pos(e.a), [x2, y2] = pos(e.b);
    const tip = `Road ${e.a}–${e.b}: ${fmt(e.minutes)} min free-flow` +
      (e.multiplier > 1 ? ` × ${e.multiplier} = ${fmt(e.minutes * e.multiplier)} min` : "") +
      ". Click to change traffic.";
    gEdges.append(
      svg("line", { x1, y1, x2, y2, class: `edge ${trafficClass(e.multiplier)}` }),
      svg("line", { x1, y1, x2, y2, class: "edge-hit", onclick: () => cycleTraffic(e) }, svg("title", {}, tip)));
  }

  for (const r of routesToDraw()) {
    if (!r.path || r.path.length < 2) continue;
    const points = r.path.map((id) => pos(id).join(",")).join(" ");
    gRoutes.append(svg("polyline", {
      points, class: `route${r.preview ? " preview" : ""}`, stroke: UNITS[r.type].color }));
  }

  for (const n of city.nodes) {
    const [x, y] = pos(n.id);
    gNodes.append(
      svg("circle", { cx: x, cy: y, r: 15, class: "node-hit", onclick: () => selectNode(n.id) },
        svg("title", {}, `Intersection ${nodeLabel(n.id)}. Click to use as location.`)),
      svg("circle", { cx: x, cy: y, r: 4, class: `node${state.selectedNode === n.id ? " sel" : ""}` }));
    if (state.selectedNode === n.id) gNodes.append(svg("circle", { cx: x, cy: y, r: 11, class: "sel-ring" }));
  }

  const units = groupByNode(state.resources);
  for (const [loc, list] of Object.entries(units)) {
    const [x, y] = pos(Number(loc));
    list.forEach((u, i) => {
      const dx = (i - (list.length - 1) / 2) * 22, t = UNITS[u.type];
      const busy = u.status !== "available";
      gUnits.append(svg("g", { class: `unit${busy ? " busy" : ""}`, transform: `translate(${x + dx},${y + 22})` },
        svg("rect", { x: -9, y: -9, width: 18, height: 18, rx: 4, fill: t.color }),
        svg("text", {}, t.letter),
        svg("title", {}, `${t.label} #${u.id} at ${nodeLabel(u.location)}: ${u.status}`)));
    });
  }

  const open = state.emergencies.filter((e) => e.status !== "resolved");
  for (const [loc, list] of Object.entries(groupByNode(open))) {
    const [x, y] = pos(Number(loc));
    list.forEach((e, i) => {
      const dx = (i - (list.length - 1) / 2) * 28, lvl = severityOf(e.severity);
      const waiting = e.status === "pending" || e.status === "partial";
      const cls = `em ${e.status}${lvl.min >= 8 ? " critical" : ""}${waiting ? " waiting" : ""}`;
      gEm.append(svg("g", { class: cls, transform: `translate(${x + dx},${y - 4})` },
        svg("circle", { class: "ring", r: 13, stroke: lvl.color }),
        svg("circle", { class: "body", r: 13, fill: lvl.color, stroke: "#0b1220", "stroke-width": 2 }),
        svg("text", {}, `E${e.id}`),
        svg("title", {}, `Emergency #${e.id}: ${EM_LABEL[e.type]}, ${lvl.label} (${fmt(e.severity)}), ` +
          `${nodeLabel(e.location)}, status ${e.status}`)));
    });
  }

  root.append(gEdges, gRoutes, gNodes, gUnits, gEm);
}

function renderLegend() {
  const items = [
    ...SEVERITY_LEVELS.slice().reverse().map((l) => el("span", {}, el("i", { style: `background:${l.color}` }), `${l.label} emergency`)),
    ...Object.values(UNITS).map((u) => el("span", {}, el("i", { class: "sq", style: `background:${u.color}` }), `${u.letter} = ${u.label}`)),
    el("span", {}, el("i", { class: "bar", style: "background:#3a4966" }), "free flow"),
    el("span", {}, el("i", { class: "bar", style: "background:#eab308" }), "×2"),
    el("span", {}, el("i", { class: "bar", style: "background:#f97316" }), "×4"),
    el("span", {}, el("i", { class: "bar", style: "background:#ef4444" }), "×8 jam"),
  ];
  $("legend").replaceChildren(...items);
}

/* ---------- rendering: lists ---------- */
function renderEmergencies() {
  const open = state.emergencies.filter((e) => e.status !== "resolved")
    .sort((a, b) => b.severity - a.severity || b.age_minutes - a.age_minutes);
  $("em-count").textContent = `${open.length} open`;
  const box = $("emergencies");
  if (!open.length) { box.replaceChildren(el("div", { class: "empty" }, "No open emergencies. Load the demo scenario or report one.")); return; }
  box.replaceChildren(...open.map((e) => {
    const lvl = severityOf(e.severity);
    const needs = Object.entries(e.requirements).map(([t, n]) => el("span", { class: "chip" }, `${n}× ${UNITS[t].label.toLowerCase()}`));
    const canResolve = e.status === "assigned" || e.status === "partial";
    return el("div", { class: "row" },
      el("div", { class: "row-top" },
        el("span", { class: `badge ${lvl.cls}` }, `${lvl.label} ${fmt(e.severity)}`),
        el("strong", {}, `E${e.id} · ${EM_LABEL[e.type]}`),
        el("span", { class: `chip ${e.status}` }, e.status),
        canResolve && el("button", { class: "btn", onclick: () => resolveEmergency(e.id) }, "Resolve")),
      el("div", { class: "row-top" }, ...(needs.length ? needs : [el("span", { class: "chip assigned" }, "fully staffed")])),
      el("div", { class: "sub" }, `${nodeLabel(e.location)} · waiting ${fmt(e.age_minutes)} min · ${e.victims} victim(s)` +
        (e.description ? ` · “${e.description}”` : "")));
  }));
}

function renderUnits() {
  const list = state.resources;
  $("un-count").textContent = `${list.filter((r) => r.status === "available").length} of ${list.length} available`;
  const box = $("units");
  if (!list.length) { box.replaceChildren(el("div", { class: "empty" }, "No units registered yet.")); return; }
  box.replaceChildren(...list.map((u) => {
    const t = UNITS[u.type];
    return el("div", { class: "row" },
      el("div", { class: "row-top" },
        el("span", { class: "letter", style: `background:${t.color}` }, t.letter),
        el("strong", {}, `${t.label} #${u.id}`),
        el("span", { class: `chip ${u.status === "available" ? "assigned" : "pending"}` }, u.status)),
      el("div", { class: "sub" }, `Base at ${nodeLabel(u.location)}`));
  }));
}

/* ---------- rendering: comparison ---------- */
const COMPARE_ROWS = [
  ["Average ETA (min)", "avg_eta", "low", (v) => fmt(v, 2)],
  ["Slowest ETA (min)", "max_eta", "low", (v) => fmt(v, 2)],
  ["Slots served", "served_slots", "high", (v) => String(v)],
  ["Slots unserved", "unserved_slots", "low", (v) => String(v)],
  ["Service rate", "service_rate", "high", pct],
  ["Fleet utilization", "utilization", "none", pct],
  ["Weighted objective cost", "objective_cost", "low", (v) => fmt(v, 1)],
];

function strategyDetail(title, data) {
  const lines = [];
  for (const a of data.assignments) {
    lines.push(el("li", {}, `E${a.emergency_id} ← ${UNITS[a.resource_type].label} #${a.resource_id} · ${fmt(a.eta_minutes)} min`));
  }
  for (const u of data.unserved) {
    lines.push(el("li", { class: "bad" }, `E${u.emergency_id} still needs a ${UNITS[u.resource_type].label.toLowerCase()} (unserved)`));
  }
  for (const c of data.conflicts) {
    lines.push(el("li", { class: "warn" }, `${c.kind.replace(/_/g, " ")}: ${c.detail}`));
  }
  return el("div", {}, el("h3", {}, title), lines.length ? el("ul", {}, ...lines) : el("p", { class: "muted" }, "Nothing to assign."));
}

function renderCompare() {
  const box = $("compare-body");
  const c = state.compare;
  if (!c) {
    box.replaceChildren(el("p", { class: "muted" },
      "Press “Compare strategies” to preview greedy and optimal allocation on the current pending emergencies. " +
      "Nothing is dispatched until you press a Dispatch button."));
    return;
  }
  if (c.pending_emergencies === 0) {
    box.replaceChildren(el("p", { class: "muted" }, "There are no pending emergencies to allocate."));
    return;
  }
  const g = c.strategies.greedy, o = c.strategies.optimal;
  const head = el("div", { class: "headline" },
    c.objective_improvement_pct > 0.05
      ? `Optimal lowers the weighted objective by ${c.objective_improvement_pct}% compared with greedy ` +
        `(priority × ETA, with unserved calls penalized).`
      : "Greedy and optimal reach the same cost here. They only diverge when units are contested between emergencies.");

  const better = (key, dir, a, b) => (dir === "none" || Math.abs(a - b) < 1e-9 ? 0 : (dir === "low" ? (a < b ? 1 : 2) : (a > b ? 1 : 2)));
  const rows = COMPARE_ROWS.map(([label, key, dir, f]) => {
    const w = better(key, dir, g.metrics[key], o.metrics[key]);
    return el("tr", {}, el("td", {}, label),
      el("td", { class: w === 1 ? "win" : "" }, f(g.metrics[key]) + (w === 1 ? " ✓" : "")),
      el("td", { class: w === 2 ? "win" : "" }, f(o.metrics[key]) + (w === 2 ? " ✓" : "")));
  });
  const table = el("table", {}, el("thead", {}, el("tr", {}, el("th", {}, "Metric"), el("th", {}, "Greedy"), el("th", {}, "Optimal"))), el("tbody", {}, ...rows));

  const notes = [];
  if (o.metrics.avg_eta > g.metrics.avg_eta + 1e-9) {
    notes.push(el("p", { class: "note" }, "Optimal minimizes priority-weighted ETA, so its plain average ETA can be slightly higher while critical calls are served faster."));
  }
  box.replaceChildren(head, table, el("div", { class: "detail" }, strategyDetail("Greedy plan", g), strategyDetail("Optimal plan", o)), ...notes);
}

/* ---------- rendering: analytics ---------- */
function barList(container, rows, max) {
  if (!rows.length) { container.replaceChildren(el("p", { class: "muted" }, "No data yet.")); return; }
  const top = max || Math.max(...rows.map((r) => r.value), 1);
  container.replaceChildren(el("div", { class: "bars" }, ...rows.map((r) =>
    el("div", { class: "bar" },
      el("span", {}, r.label),
      el("div", { class: "track" }, el("div", { class: "fill", style: `width:${Math.max(2, (r.value / top) * 100)}%;background:${r.color}` })),
      el("span", { class: "val" }, r.text)))));
}

function renderAnalytics() {
  barList($("an-eta"), state.assignments.map((a) => ({
    label: `E${a.emergency_id} ← ${UNITS[a.resource_type].letter}${a.resource_id}`,
    value: a.eta, text: `${fmt(a.eta)} min`, color: UNITS[a.resource_type].color })));

  const by = (state.metrics && state.metrics.emergencies_by_status) || {};
  const total = Object.values(by).reduce((s, n) => s + n, 0);
  const statusBox = $("an-status");
  if (!total) statusBox.replaceChildren(el("p", { class: "muted" }, "No emergencies yet."));
  else statusBox.replaceChildren(
    el("div", { class: "stack" }, ...Object.entries(by).map(([s, n]) =>
      el("div", { style: `width:${(n / total) * 100}%;background:${STATUS_COLOR[s] || "#64748b"}`, title: `${s}: ${n}` }))),
    el("div", { class: "key" }, ...Object.entries(by).map(([s, n]) =>
      el("span", {}, el("i", { style: `background:${STATUS_COLOR[s] || "#64748b"}` }), `${s} ${n}`))));

  const fleet = Object.entries(UNITS).map(([type, t]) => {
    const all = state.resources.filter((r) => r.type === type);
    const busy = all.filter((r) => r.status !== "available").length;
    return { label: t.label, value: busy, text: `${busy}/${all.length} busy`, color: t.color, total: all.length };
  }).filter((r) => r.total > 0);
  barList($("an-fleet"), fleet, Math.max(1, ...fleet.map((r) => r.total)));
}

function renderAll() {
  renderKpis(); renderMap(); renderEmergencies(); renderUnits(); renderCompare(); renderAnalytics(); syncRouteButtons();
}

/* ---------- actions ---------- */
function selectNode(id) {
  state.selectedNode = id;
  for (const input of document.querySelectorAll('input[name="location"]')) input.value = String(id);
  renderMap();
}

async function cycleTraffic(edge) {
  const previous = edge.multiplier;
  const next = TRAFFIC_STEPS.find((x) => x > previous + 1e-9) ?? TRAFFIC_STEPS[0];   // next step up, wrapping to free flow
  edge.multiplier = next;                 // apply locally first so rapid clicks keep cycling
  try {
    await api("/traffic", { method: "POST", body: { node_a: edge.a, node_b: edge.b, multiplier: next } });
    state.compare = null;
    if (state.routeMode === "greedy" || state.routeMode === "optimal") state.routeMode = "active";
    await loadCity();
    await refresh();
    toast(`Road ${edge.a}–${edge.b} is now ${next === 1 ? "free flowing" : `×${next} slower`}. New comparisons and dispatches use the new travel times.`);
  } catch (err) {
    edge.multiplier = previous;
    toast(err.message, "error");
  }
}

async function applyTrafficChange(request, message) {
  try {
    const out = await request();
    state.compare = null;
    if (state.routeMode === "greedy" || state.routeMode === "optimal") state.routeMode = "active";
    await loadCity();
    await refresh();
    toast(typeof message === "function" ? message(out) : message, "ok");
  } catch (err) { toast(err.message, "error"); }
}

function rushHour() {
  const seed = Math.floor(Math.random() * 9999);
  return applyTrafficChange(
    () => api(`/traffic/rush-hour?fraction=0.3&seed=${seed}`, { method: "POST" }),
    (out) => `Rush hour: ${out.congested_roads} roads congested (seed ${seed}). New comparisons and dispatches use the slower times.`);
}

function clearTraffic() {
  return applyTrafficChange(() => api("/traffic", { method: "DELETE" }), "Traffic cleared: all roads free flowing.");
}

async function runCompare() {
  try {
    state.compare = await api("/compare", { method: "POST" });
    renderAll();
    toast(state.compare.pending_emergencies
      ? "Comparison ready. Nothing has been dispatched."
      : "No pending emergencies to compare.");
    $("compare-body").scrollIntoView({ behavior: "smooth", block: "nearest" });
  } catch (err) { toast(err.message, "error"); }
}

async function dispatch(strategy) {
  try {
    const out = await api(`/allocate?strategy=${strategy}`, { method: "POST" });
    state.compare = null;
    state.routeMode = "active";
    await refresh();
    const issues = out.conflicts.length ? ` Conflicts: ${out.conflicts.map((c) => c.kind.replace(/_/g, " ")).join(", ")}.` : "";
    toast(`${strategy}: dispatched ${out.assignments.length} unit(s), ${out.unserved.length} request(s) unserved.${issues}`,
      out.unserved.length ? "info" : "ok");
  } catch (err) { toast(err.message, "error"); }
}

async function resolveEmergency(id) {
  try {
    await api(`/emergencies/${id}/resolve`, { method: "POST" });
    state.compare = null;
    await refresh();
    toast(`Emergency E${id} resolved; its units are available again.`, "ok");
  } catch (err) { toast(err.message, "error"); }
}

async function loadDemo() {
  const seed = Number($("seed").value) || 0;
  try {
    await api(`/demo/scenario?seed=${seed}&emergencies=5&units=10`, { method: "POST" });
    state.compare = null;
    state.routeMode = "active";
    await loadCity();
    await refresh();
    toast(`Loaded demo scenario with seed ${seed}: 5 emergencies, 10 units.`, "ok");
  } catch (err) { toast(err.message, "error"); }
}

async function resetAll() {
  if (!window.confirm("Delete all emergencies, units and assignments, and clear traffic?")) return;
  try {
    await api("/reset", { method: "POST" });
    state.compare = null;
    state.routeMode = "active";
    await loadCity();
    await refresh();
    toast("All data cleared.", "ok");
  } catch (err) { toast(err.message, "error"); }
}

function syncRouteButtons() {
  for (const b of document.querySelectorAll(".seg button")) {
    const mode = b.dataset.route;
    b.classList.toggle("on", mode === state.routeMode);
    if (mode === "greedy" || mode === "optimal") b.disabled = !(state.compare && state.compare.pending_emergencies);
  }
}

function wireUi() {
  $("btn-demo").addEventListener("click", loadDemo);
  $("btn-compare").addEventListener("click", runCompare);
  $("btn-dispatch-optimal").addEventListener("click", () => dispatch("optimal"));
  $("btn-dispatch-greedy").addEventListener("click", () => dispatch("greedy"));
  $("btn-reset").addEventListener("click", resetAll);
  $("btn-rush").addEventListener("click", rushHour);
  $("btn-clear-traffic").addEventListener("click", clearTraffic);
  for (const b of document.querySelectorAll(".seg button")) {
    b.addEventListener("click", () => { state.routeMode = b.dataset.route; renderMap(); syncRouteButtons(); });
  }
  $("form-emergency").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const f = new FormData(ev.target);
    try {
      const out = await api("/emergencies", { method: "POST", body: {
        type: f.get("type"), victims: Number(f.get("victims")) || 0,
        location: Number(f.get("location")), description: String(f.get("description") || "") } });
      state.compare = null;
      await refresh();
      const needs = Object.entries(out.requirements).map(([t, n]) => `${n}× ${UNITS[t].label.toLowerCase()}`).join(", ");
      toast(`Emergency E${out.id} reported: severity ${fmt(out.severity)} (${out.severity_source}), needs ${needs}.`, "ok");
      ev.target.elements.description.value = "";
    } catch (err) { toast(err.message, "error"); }
  });
  $("form-unit").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const f = new FormData(ev.target);
    try {
      const out = await api("/resources", { method: "POST", body: { type: f.get("type"), location: Number(f.get("location")) } });
      await refresh();
      toast(`${UNITS[out.type].label} #${out.id} added at ${nodeLabel(out.location)}.`, "ok");
    } catch (err) { toast(err.message, "error"); }
  });
  setInterval(() => { if ($("auto").checked && !document.hidden) refresh(); }, 5000);
}

wireUi();
renderLegend();
renderCompare();
refresh();
