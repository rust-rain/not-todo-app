"use strict";
// Explore (any dimensions, 2D/3D) and Insights (learning loop). Loaded before app.js;
// uses its globals (state, api, esc, human, toast, openTask, render) at call time.

const ENUM_ORDER = {
  status: ["inbox", "backlog", "next", "in_progress", "waiting", "done", "dropped"],
  decision: ["undecided", "do", "schedule", "delegate", "drop"],
  suggested_decision: ["do", "schedule", "delegate", "drop"],
  quadrant: ["do", "schedule", "delegate", "drop"],
  energy: ["low", "medium", "high"],
  hard_deadline: ["false", "true"],
};
const PALETTE = ["#b4432f", "#2f6db4", "#2f7a4b", "#c98a12", "#7a4bb4", "#1f8a8a", "#b43f7f", "#6f685d", "#5c7a1f", "#d06a2a", "#3f4fb4", "#8a5a12"];
const DECISION_COLORS = { do: "#b4432f", schedule: "#2f6db4", delegate: "#c98a12", drop: "#7b7468", undecided: "#b9b1a3" };
const DEFAULT_EXPLORE = { x: "effective_urgency", y: "importance", z: null, color: "decision", size: "score", scope: "open" };

let plotlyPromise = null;
function loadPlotly() {
  if (window.Plotly) return Promise.resolve(window.Plotly);
  if (!plotlyPromise) {
    plotlyPromise = new Promise((resolve, reject) => {
      const s = document.createElement("script");
      s.src = "/static/vendor/plotly.min.js";
      s.onload = () => resolve(window.Plotly);
      s.onerror = () => { plotlyPromise = null; reject(new Error("Could not load the plotting library")); };
      document.head.appendChild(s);
    });
  }
  return plotlyPromise;
}

function exploreState() {
  if (!state.explore) {
    let saved = null;
    try { saved = JSON.parse(localStorage.getItem("nottodo_explore") || "null"); } catch (_) { /* ignore */ }
    state.explore = { config: { ...DEFAULT_EXPLORE, ...(saved?.config || {}) }, viewName: saved?.viewName || "Eisenhower" };
  }
  return state.explore;
}
// Deep link: #explore?view=<name> or #explore?x=..&y=..&z=..&color=..&size=..&scope=..
function applyExploreParams(params) {
  const ex = exploreState();
  if (params.get("view")) {
    // views load asynchronously; resolved in renderExplore once they are there
    ex.pendingView = params.get("view");
    return;
  }
  const config = { ...DEFAULT_EXPLORE };
  for (const k of Object.keys(DEFAULT_EXPLORE)) if (params.has(k)) config[k] = params.get(k) || null;
  ex.config = config; ex.viewName = ""; persistExplore();
}
function persistExplore() {
  localStorage.setItem("nottodo_explore", JSON.stringify({ config: state.explore.config, viewName: state.explore.viewName }));
}

const dimLabel = (d) => (state.dims && (state.dims.numeric[d] || state.dims.categorical[d])) || human(d);
const isNumeric = (d) => !!(state.dims && d in state.dims.numeric);
const isRating = (d) => !!(state.dims && state.dims.ratings_1_to_5.includes(d));
const isMultiValue = (d) => !!(state.dims && (state.dims.multi_value || []).includes(d));
const catDisplay = (d, v) => (v === "(none)" ? v : d === "doable_in" ? doableLabel(v) : human(v));

function jitter(id, salt) {
  // deterministic pseudo-random in [-1, 1] so points don't jump on refresh
  let h = (id * 2654435761 + salt.length * 97 + salt.charCodeAt(0) * 31) >>> 0;
  h = (h ^ (h >>> 15)) >>> 0; h = Math.imul(h, 2246822507) >>> 0; h = (h ^ (h >>> 13)) >>> 0;
  return ((h % 2001) / 1000) - 1;
}

function catValue(t, d) {
  const v = t[d];
  if (Array.isArray(v)) return v.length ? v[0] : "(none)";
  if (v === null || v === undefined || v === "") return "(none)";
  return String(v);
}

function categoriesFor(d, tasks) {
  const present = [...new Set(tasks.map((t) => catValue(t, d)))];
  if (d === "doable_in") {
    const order = doableOptions().map((o) => o.key);
    return [...order.filter((x) => present.includes(x)), ...present.filter((x) => !order.includes(x) && x !== "(none)").sort(), ...(present.includes("(none)") ? ["(none)"] : [])];
  }
  const order = ENUM_ORDER[d];
  if (order) return [...order.filter((x) => present.includes(x)), ...present.filter((x) => !order.includes(x))];
  return present.sort((a, b) => (a === "(none)") - (b === "(none)") || a.localeCompare(b));
}

function expandMultiValue(tasks, dims) {
  if (!dims.length) return tasks;
  let rows = tasks.map((t) => ({ ...t, _orig: t, _salt: "" }));
  for (const d of dims) {
    rows = rows.flatMap((row) => {
      const vals = Array.isArray(row[d]) && row[d].length ? row[d] : ["(none)"];
      return vals.map((val) => ({ ...row, [d]: val, _salt: `${row._salt}|${d}:${val}` }));
    });
  }
  return rows;
}

function axis(d, tasks, salt) {
  if (isNumeric(d)) {
    const values = tasks.map((t) => {
      const v = t[d];
      if (v === null || v === undefined) return null;
      return isRating(d) ? v + jitter(t.id, salt + (t._salt || "")) * 0.2 : v;
    });
    const spec = { title: dimLabel(d), zeroline: false };
    if (isRating(d)) Object.assign(spec, { range: [0.5, 5.5], tickvals: [1, 2, 3, 4, 5] });
    return { values, spec };
  }
  const cats = categoriesFor(d, tasks);
  const values = tasks.map((t) => cats.indexOf(catValue(t, d)) + jitter(t.id, salt + (t._salt || "")) * 0.22);
  return { values, spec: { title: dimLabel(d), tickvals: cats.map((_, i) => i), ticktext: cats.map((v) => catDisplay(d, v)), range: [-0.6, cats.length - 0.4], zeroline: false } };
}

function fmtVal(t, d) {
  if (!d) return "";
  const v = t[d];
  if (Array.isArray(v)) return v.length ? v.map((x) => catDisplay(d, x)).join(", ") : "—";
  return v === null || v === undefined || v === "" ? "—" : catDisplay(d, String(v));
}

function scopedTasks(scope) {
  return state.tasks.filter((t) => {
    const closed = t.status === "done" || t.status === "dropped";
    return scope === "all" || (scope === "closed" ? closed : !closed);
  });
}

// ---------- Explore view ----------
function renderExplore() {
  const ex = exploreState();
  if (!state.dims || !state.views) return `<div class="empty">Loading…</div>`;
  if (ex.pendingView) {
    const v = state.views.find((x) => x.name.toLowerCase() === ex.pendingView.toLowerCase());
    if (v) { ex.config = { ...DEFAULT_EXPLORE, ...v.config }; ex.viewName = v.name; persistExplore(); }
    ex.pendingView = null;
  }
  const c = ex.config;
  const dimOptions = (sel, { allowNone = false, numericOnly = false } = {}) => {
    const groups = [["Numeric", state.dims.numeric], ...(numericOnly ? [] : [["Categorical", state.dims.categorical]])];
    return (allowNone ? `<option value="">— none —</option>` : "") + groups.map(([label, dims]) =>
      `<optgroup label="${label}">${Object.entries(dims).map(([k, v]) => `<option value="${k}" ${k === sel ? "selected" : ""}>${esc(v)}</option>`).join("")}</optgroup>`).join("");
  };
  const builtins = state.views.filter((v) => v.builtin), saved = state.views.filter((v) => !v.builtin);
  const opt = (v) => `<option value="${esc(v.name)}" ${v.name === ex.viewName ? "selected" : ""}>${esc(v.name)}</option>`;
  const current = state.views.find((v) => v.name === ex.viewName);
  const desc = current ? esc(current.description) + (current.builtin ? "" : ` <span class="key">· saved by ${esc(current.created_by)}</span>`) : "Custom view — save it to reuse it (agents can save views too).";
  return `<h2>Explore</h2>
    <p class="sub">Plot tasks on any two or three dimensions. Colour and size add more. Click a point to open the task.</p>
    <div class="explore-controls">
      <label>View<select id="ex-view"><option value="">Custom…</option><optgroup label="Built-in">${builtins.map(opt).join("")}</optgroup>${saved.length ? `<optgroup label="Saved">${saved.map(opt).join("")}</optgroup>` : ""}</select></label>
      <label>X<select id="ex-x">${dimOptions(c.x)}</select></label>
      <button class="ghost" id="ex-swap" title="Swap X and Y">⇄</button>
      <label>Y<select id="ex-y">${dimOptions(c.y)}</select></label>
      <label>Z <span class="key">(3D)</span><select id="ex-z">${dimOptions(c.z, { allowNone: true })}</select></label>
      <label>Colour<select id="ex-color">${dimOptions(c.color, { allowNone: true })}</select></label>
      <label>Size<select id="ex-size">${dimOptions(c.size, { allowNone: true, numericOnly: true })}</select></label>
      <label>Tasks<select id="ex-scope">${["open", "closed", "all"].map((s) => `<option ${s === c.scope ? "selected" : ""}>${s}</option>`).join("")}</select></label>
      <button class="btn" id="ex-save">Save view</button>
      ${current && !current.builtin ? `<button class="ghost" id="ex-delete">Delete</button>` : ""}
    </div>
    <p class="sub" id="ex-desc">${desc}</p>
    <div id="plot" class="plot"></div>
    <p class="sub" id="ex-note"></p>`;
}

async function afterRenderExplore() {
  const ex = exploreState();
  if (!state.dims) return;
  const set = (k) => (e) => { ex.config[k] = e.target.value || null; ex.viewName = ""; persistExplore(); render(); };
  for (const k of ["x", "y", "z", "color", "size", "scope"]) document.getElementById("ex-" + k).onchange = set(k);
  document.getElementById("ex-swap").onclick = () => { [ex.config.x, ex.config.y] = [ex.config.y, ex.config.x]; ex.viewName = ""; persistExplore(); render(); };
  document.getElementById("ex-view").onchange = (e) => {
    const v = state.views.find((x) => x.name === e.target.value);
    if (v) { ex.config = { ...DEFAULT_EXPLORE, ...v.config }; ex.viewName = v.name; } else ex.viewName = "";
    persistExplore(); render();
  };
  document.getElementById("ex-save").onclick = async () => {
    const name = prompt("Name for this view:", ex.viewName && !state.views.find((v) => v.name === ex.viewName)?.builtin ? ex.viewName : "");
    if (!name) return;
    const description = prompt("What is it for? (optional)", "") || "";
    try {
      await api("/api/views", { method: "PUT", body: { name, config: ex.config, description } });
      state.views = await api("/api/views"); ex.viewName = name; persistExplore(); render(); toast("View saved");
    } catch (err) { toast(err.message, true); }
  };
  const del = document.getElementById("ex-delete");
  if (del) del.onclick = async () => {
    if (!confirm(`Delete the view “${ex.viewName}”?`)) return;
    try {
      await api("/api/views?name=" + encodeURIComponent(ex.viewName), { method: "DELETE" });
      state.views = await api("/api/views"); ex.viewName = ""; persistExplore(); render(); toast("View deleted");
    } catch (err) { toast(err.message, true); }
  };
  try { await drawPlot(); } catch (err) { document.getElementById("plot").innerHTML = `<div class="empty">${esc(err.message)}</div>`; }
}

async function drawPlot() {
  const el = document.getElementById("plot");
  if (!el) return;
  const Plotly = await loadPlotly();
  const c = exploreState().config;
  let tasks = scopedTasks(c.scope);
  const needed = [c.x, c.y, c.z, c.size].filter((d) => d && isNumeric(d));
  const before = tasks.length;
  tasks = tasks.filter((t) => needed.every((d) => t[d] !== null && t[d] !== undefined));
  const hidden = before - tasks.length;
  const mvDims = [...new Set([c.x, c.y, c.z, c.color].filter((d) => d && isMultiValue(d)))];
  const taskCount = tasks.length;
  tasks = expandMultiValue(tasks, mvDims);
  const note = document.getElementById("ex-note");
  const placedNote = tasks.length > taskCount ? ` (${tasks.length} placements across multi-value settings)` : "";
  note.textContent = `${taskCount} task(s) plotted${placedNote}` + (hidden ? ` · ${hidden} hidden because they have no value for ${needed.filter((d) => state.tasks.some((t) => t[d] === null)).map(dimLabel).join(" / ")}` : "");
  if (!tasks.length) { Plotly.purge(el); el.innerHTML = '<div class="empty">No tasks to plot with these settings.</div>'; return; }

  const css = getComputedStyle(document.documentElement);
  const ink = css.getPropertyValue("--ink").trim(), line = css.getPropertyValue("--line").trim(), muted = css.getPropertyValue("--muted").trim();
  const is3d = !!c.z;
  const ax = axis(c.x, tasks, "x"), ay = axis(c.y, tasks, "y"), az = is3d ? axis(c.z, tasks, "z") : null;

  // marker sizes
  let sizes = tasks.map(() => (is3d ? 11 : 13));
  if (c.size) {
    const vals = tasks.map((t) => t[c.size]);
    const lo = Math.min(...vals), hi = Math.max(...vals);
    sizes = vals.map((v) => (hi === lo ? 14 : 8 + ((v - lo) / (hi - lo)) * 24) * (is3d ? 0.9 : 1));
  }
  const hover = tasks.map((t) => {
    const orig = t._orig || t;
    return [
      `<b>${esc(orig.key)}</b> ${esc(orig.title)}`,
      `${esc(dimLabel(c.x))}: ${esc(fmtVal(orig, c.x))}`, `${esc(dimLabel(c.y))}: ${esc(fmtVal(orig, c.y))}`,
      c.z ? `${esc(dimLabel(c.z))}: ${esc(fmtVal(orig, c.z))}` : "", c.color ? `${esc(dimLabel(c.color))}: ${esc(fmtVal(orig, c.color))}` : "",
      c.size ? `${esc(dimLabel(c.size))}: ${esc(fmtVal(orig, c.size))}` : "", `score ${orig.score} · ${esc(orig.decision)}`,
    ].filter(Boolean).join("<br>");
  });

  const base = (idx) => {
    const tr = {
      x: idx.map((i) => ax.values[i]), y: idx.map((i) => ay.values[i]),
      text: idx.map((i) => hover[i]), customdata: idx.map((i) => tasks[i].id),
      hovertemplate: "%{text}<extra></extra>", mode: "markers",
      type: is3d ? "scatter3d" : "scatter",
      marker: { size: idx.map((i) => sizes[i]), line: { width: 1, color: "rgba(255,255,255,.7)" }, opacity: 0.85 },
    };
    if (is3d) tr.z = idx.map((i) => az.values[i]);
    return tr;
  };
  const all = tasks.map((_, i) => i);
  let traces;
  if (c.color && !isNumeric(c.color)) {
    const cats = categoriesFor(c.color, tasks);
    traces = cats.map((cat, k) => {
      const idx = all.filter((i) => catValue(tasks[i], c.color) === cat);
      const tr = base(idx);
      tr.name = catDisplay(c.color, cat);
      tr.marker.color = (c.color === "decision" || c.color === "suggested_decision" || c.color === "quadrant") && DECISION_COLORS[cat] ? DECISION_COLORS[cat] : PALETTE[k % PALETTE.length];
      return tr;
    });
  } else {
    const tr = base(all);
    tr.name = "tasks";
    if (c.color) {
      Object.assign(tr.marker, { color: tasks.map((t) => t[c.color] ?? 0), colorscale: [[0, "#e9dfcf"], [0.5, "#d08a5a"], [1, "#b4432f"]], showscale: true, colorbar: { title: { text: dimLabel(c.color) }, thickness: 12 } });
    } else tr.marker.color = "#b4432f";
    traces = [tr];
  }

  const axisStyle = (spec) => ({ ...spec, title: { text: spec.title, font: { color: muted } }, gridcolor: line, linecolor: line, tickfont: { color: ink }, automargin: true });
  const layout = {
    paper_bgcolor: "rgba(0,0,0,0)", plot_bgcolor: "rgba(0,0,0,0)", font: { family: "ui-sans-serif, system-ui, Segoe UI, sans-serif", color: ink },
    margin: { l: 10, r: 10, t: 10, b: 10 }, showlegend: traces.length > 1, legend: { orientation: "h", y: -0.12 },
    hoverlabel: { bgcolor: css.getPropertyValue("--card").trim(), bordercolor: line, font: { color: ink } },
  };
  if (is3d) {
    layout.scene = { xaxis: axisStyle(ax.spec), yaxis: axisStyle(ay.spec), zaxis: axisStyle(az.spec), camera: { eye: { x: 1.25, y: -1.35, z: 0.75 } } };
  } else {
    layout.xaxis = axisStyle(ax.spec); layout.yaxis = axisStyle(ay.spec);
    // "≥ 4" thresholds on rating axes: the Eisenhower cut lines
    layout.shapes = [];
    if (isRating(c.x)) layout.shapes.push({ type: "line", x0: 3.5, x1: 3.5, yref: "paper", y0: 0, y1: 1, line: { color: muted, dash: "dot", width: 1 } });
    if (isRating(c.y)) layout.shapes.push({ type: "line", y0: 3.5, y1: 3.5, xref: "paper", x0: 0, x1: 1, line: { color: muted, dash: "dot", width: 1 } });
  }
  el.innerHTML = "";
  await Plotly.react(el, traces, layout, { displaylogo: false, responsive: true, modeBarButtonsToRemove: ["select2d", "lasso2d"] });
  el.removeAllListeners?.("plotly_click");
  el.on("plotly_click", (ev) => { const id = ev.points?.[0]?.customdata; if (id) openTask(Number(id)); });
}

// ---------- Insights view ----------
function renderInsights() {
  return `<h2>Insights</h2><p class="sub">What your history says about what really matters to you. Gets better as you rate finished tasks (open a done task → Hindsight).</p><div id="insights-body"><div class="empty">Loading…</div></div>`;
}

async function afterRenderInsights() {
  let ins;
  try { ins = await api("/api/insights"); } catch (err) { toast(err.message, true); return; }
  const body = document.getElementById("insights-body");
  if (!body) return;
  const o = ins.outcomes;
  const pct = (v) => (v === null ? "—" : Math.round(v * 100) + "%");
  const num = (v) => (v === null || v === undefined ? "—" : v);
  const bar = (r) => r === null ? '<span class="key">not enough data</span>'
    : `<span class="rbar"><i class="${r < 0 ? "neg" : ""}" style="width:${Math.abs(r) * 50}%;${r < 0 ? "right:50%" : "left:50%"}"></i></span> <b class="score">${r}</b>`;
  const table = (rows, cols) => `<table class="tbl"><thead><tr>${cols.map(([, h]) => `<th>${h}</th>`).join("")}</tr></thead><tbody>${rows.map((r) => `<tr>${cols.map(([k]) => `<td>${typeof k === "function" ? k(r) : esc(num(r[k]))}</td>`).join("")}</tr>`).join("")}</tbody></table>`;
  const weights = Object.keys(ins.current_weights).map((f) => ({ factor: human(f), current: ins.current_weights[f], suggested: ins.suggested_weights ? ins.suggested_weights[f] : null }));
  body.innerHTML = `
    <div class="insights-grid">
      <div class="panel wide"><h3>What we learned</h3><ul class="findings">${ins.findings.map((f) => `<li>${esc(f)}</li>`).join("")}</ul></div>
      <div class="panel"><h3>Outcomes</h3><div class="stat-grid">
        <div class="stat"><b>${o.done}</b><span>done</span></div>
        <div class="stat"><b style="color:var(--drop)">${o.dropped}</b><span>dropped</span></div>
        <div class="stat"><b>${pct(o.drop_rate)}</b><span>drop rate</span></div>
        <div class="stat"><b>${num(o.median_days_to_done)}</b><span>median days to done</span></div>
        <div class="stat"><b>${o.done_late}</b><span>done late</span></div>
        <div class="stat"><b>${ins.rated_tasks}</b><span>rated in hindsight</span></div>
      </div></div>
      <div class="panel"><h3>What predicts real value?</h3>
        <p class="sub" style="margin:0 0 8px">Correlation with your hindsight rating (−1 … +1).</p>
        <div class="predictors">${ins.predictors.map((p) => `<span>${esc(human(p.dimension))} <span class="key">n=${p.n}</span></span><span>${bar(p.r)}</span>`).join("")}</div>
        <p style="margin:10px 0 0"><a href="#" id="ins-plot">Plot importance vs hindsight value →</a></p>
      </div>
      <div class="panel"><h3>Done vs dropped</h3><p class="sub" style="margin:0 0 8px">Average rating of tasks you finished vs dropped.</p>
        ${table(ins.done_vs_dropped, [[(r) => esc(human(r.dimension)), "dimension"], ["done", "done"], ["dropped", "dropped"]])}</div>
      <div class="panel"><h3>Score weights</h3><p class="sub" style="margin:0 0 8px">${esc(ins.suggested_weights_note)}</p>
        ${table(weights, [["factor", "factor"], ["current", "current"], ["suggested", "from your data"]])}</div>
      <div class="panel"><h3>By area</h3>${table(ins.by_area, [[(r) => esc(human(r.name)), "area"], ["done", "done"], ["dropped", "dropped"], ["open", "open"], ["mean_hindsight", "value"]])}</div>
      <div class="panel"><h3>By project</h3>${table(ins.by_project, [["name", "project"], ["done", "done"], ["dropped", "dropped"], ["open", "open"], ["mean_hindsight", "value"]])}</div>
      <div class="panel"><h3>You overrode an agent</h3>${ins.overrides.length ? `<ul class="activity">${ins.overrides.map((x) => `<li><a href="#" data-open="${x.task_id}">T-${x.task_id}</a> <span class="dec ${esc(x.agent_decision)}">${esc(x.agent_decision)}</span> → <span class="dec ${esc(x.human_decision)}">${esc(x.human_decision)}</span><br><span class="who">${esc(x.agent)}</span>${x.why ? " — " + esc(x.why) : ""}</li>`).join("")}</ul>` : '<p class="sub">None yet.</p>'}</div>
      <div class="panel"><h3>Regretted drops</h3>${ins.regretted_drops.length ? `<ul class="activity">${ins.regretted_drops.map((x) => `<li><a href="#" data-open="${x.id}">${esc(x.key)}</a> ${esc(x.title)}${x.note ? "<br>" + esc(x.note) : ""}</li>`).join("")}</ul>` : '<p class="sub">None — good calls so far.</p>'}</div>
    </div>`;
  document.getElementById("ins-plot").onclick = (e) => {
    e.preventDefault();
    const v = state.views.find((x) => x.name.startsWith("Hindsight"));
    const ex = exploreState();
    if (v) { ex.config = { ...DEFAULT_EXPLORE, ...v.config }; ex.viewName = v.name; persistExplore(); }
    state.view = "explore"; location.hash = "explore"; render();
  };
}
