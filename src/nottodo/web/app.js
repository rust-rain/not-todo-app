"use strict";

const ACTOR = "human:web";
const STATUSES = ["inbox", "backlog", "next", "in_progress", "waiting", "done", "dropped"];
const STATUS_LABEL = { inbox: "Inbox", backlog: "Backlog", next: "Next", in_progress: "In progress", waiting: "Waiting", done: "Done", dropped: "Dropped" };
const QUADS = {
  do: { title: "Do", hint: "Important & urgent" },
  schedule: { title: "Schedule", hint: "Important, not urgent" },
  delegate: { title: "Delegate", hint: "Urgent, not important" },
  drop: { title: "Drop", hint: "Neither — candidates for the not-to-do list" },
};

const state = {
  view: "next",
  tasks: [],
  next: [],
  meta: null,
  activity: [],
  filters: { q: "", project: "", area: "", assignee: "", tag: "", doable_in: [], doable_in_unset: false },
  openId: null,
  optionsModalOpen: false,
};

// ---------- utils ----------
const $ = (sel) => document.querySelector(sel);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const human = (s) => String(s ?? "").replace(/_/g, " ");
const doableOptions = () => state.meta?.options?.doable_in || [];
const doableLabel = (key) => doableOptions().find((o) => o.key === key)?.label || human(key);
const slugKey = (s) => String(s ?? "").trim().toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "");

function toast(msg, isError = false) {
  const t = $("#toast");
  t.textContent = msg;
  t.className = "toast show" + (isError ? " error" : "");
  clearTimeout(toast._t);
  toast._t = setTimeout(() => (t.className = "toast"), isError ? 5000 : 2200);
}

async function api(path, opts = {}) {
  const headers = { "Content-Type": "application/json", ...(opts.headers || {}) };
  const token = localStorage.getItem("nottodo_token");
  if (token) headers.Authorization = "Bearer " + token;
  if (opts.method && opts.method !== "GET") headers["X-Actor"] = ACTOR;
  const res = await fetch(path, { ...opts, headers, body: opts.body ? JSON.stringify(opts.body) : undefined });
  if (res.status === 401) {
    const tok = prompt("This server needs an access token (NOTTODO_API_TOKEN):");
    if (tok) { localStorage.setItem("nottodo_token", tok); return api(path, opts); }
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const msg = data.message || (typeof data.detail === "string" ? data.detail : "Request failed");
    const details = (data.details || []).map((d) => `${d.field}: ${d.problem}`).join("; ");
    throw new Error(details ? `${msg} ${details}` : msg);
  }
  return data;
}

function dueInfo(t) {
  if (!t.due_date) return null;
  const d = t.days_until_due;
  let label;
  if (d < 0) label = `${-d}d overdue`;
  else if (d === 0) label = "today";
  else if (d === 1) label = "tomorrow";
  else if (d < 7) label = `in ${d}d`;
  else label = new Date(t.due_date + "T00:00").toLocaleDateString(undefined, { day: "numeric", month: "short" });
  const cls = d < 0 ? "overdue" : d <= 2 ? "soon" : "";
  return { label: (t.hard_deadline ? "⚑ " : "") + "due " + label, cls };
}

const fmtDateTime = (iso) => iso ? new Date(iso).toLocaleString(undefined, { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "";
const fmtWhen = (iso) => new Date(iso).toLocaleString(undefined, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

// ---------- data ----------
function filterParams() {
  const p = new URLSearchParams();
  for (const k of ["q", "project", "area", "assignee", "tag"]) if (state.filters[k]) p.set(k, state.filters[k]);
  for (const k of state.filters.doable_in) p.append("doable_in", k);
  if (state.filters.doable_in_unset) p.set("doable_in_unset", "true");
  return p;
}

async function load() {
  try {
    const p = filterParams();
    const all = new URLSearchParams(p); all.set("include_closed", "true");
    const nextP = new URLSearchParams(); nextP.set("limit", "12");
    for (const k of ["project", "area", "tag", "q"]) if (state.filters[k]) nextP.set(k, state.filters[k]);
    for (const k of state.filters.doable_in) nextP.append("doable_in", k);
    if (state.filters.doable_in_unset) nextP.set("doable_in_unset", "true");
    const [tasks, next, meta, activity, views, dims] = await Promise.all([
      api("/api/tasks?" + all), api("/api/next?" + nextP), api("/api/meta"), api("/api/activity?limit=12"),
      api("/api/views"), state.dims ? Promise.resolve(state.dims) : api("/api/dimensions"),
    ]);
    Object.assign(state, { tasks, next, meta, activity, views, dims });
    fillFilters();
    render();
    if (state.openId) openTask(state.openId, false);
    if (state.optionsModalOpen) renderOptionsModal();
  } catch (e) { toast(e.message, true); }
}

function fillFilters() {
  const m = state.meta;
  const fill = (id, values, label) => {
    const el = $(id), cur = el.value;
    el.innerHTML = `<option value="">${label}</option>` + values.map((v) => `<option value="${esc(v)}">${esc(human(v))}</option>`).join("");
    el.value = values.includes(cur) ? cur : "";
  };
  fill("#f-project", m.projects, "All projects");
  fill("#f-area", m.enums.area, "All areas");
  fill("#f-assignee", m.assignees, "Anyone");
  fill("#f-tag", m.tags, "Any tag");
  const opts = doableOptions();
  const validKeys = new Set(opts.map((o) => o.key));
  state.filters.doable_in = state.filters.doable_in.filter((k) => validKeys.has(k));
  const chips = opts.map((o) => {
    const on = state.filters.doable_in.includes(o.key);
    return `<button type="button" class="pill" data-doable="${esc(o.key)}" aria-pressed="${on}">${esc(o.label)}</button>`;
  }).join("");
  const unsetBtn = `<button type="button" class="pill unset" data-doable-unset="true" aria-pressed="${state.filters.doable_in_unset}">Unset</button>`;
  $("#f-doable-in").innerHTML = chips + (chips ? `<span class="where-sep" aria-hidden="true"></span>` : "") + unsetBtn;
}

// ---------- components ----------
function card(t, { draggable = false, showStatus = false } = {}) {
  const due = dueInfo(t);
  const chips = [];
  if (t.focus_rank) chips.push(`<span class="chip focus">focus #${t.focus_rank}</span>`);
  if (showStatus) chips.push(`<span class="chip">${esc(STATUS_LABEL[t.status])}</span>`);
  if (due) chips.push(`<span class="chip ${due.cls}">${esc(due.label)}</span>`);
  if (t.scheduled_start) chips.push(`<span class="chip">◷ ${esc(fmtDateTime(t.scheduled_start))}</span>`);
  if (t.project) chips.push(`<span class="chip">${esc(t.project)}</span>`);
  if (t.assignee && t.assignee.toLowerCase() !== "me") chips.push(`<span class="chip">→ ${esc(t.assignee)}</span>`);
  if (t.waiting_on_me.length) chips.push(`<span class="chip waiting" title="${esc(t.waiting_on_me.join(", "))}">${t.waiting_on_me.length} waiting on you</span>`);
  if (t.estimate_minutes) chips.push(`<span class="chip">~${t.estimate_minutes < 60 ? t.estimate_minutes + "m" : (t.estimate_minutes / 60).toFixed(1).replace(".0", "") + "h"}</span>`);
  (t.doable_in || []).slice(0, 3).forEach((d) => chips.push(`<span class="chip where">${esc(doableLabel(d))}</span>`));
  t.tags.slice(0, 3).forEach((tag) => chips.push(`<span class="chip tag">${esc(tag)}</span>`));
  const closed = t.status === "done" || t.status === "dropped";
  return `<div class="card ${closed ? "closed" : ""} ${t.status === "dropped" ? "dropped" : ""}" data-id="${t.id}" ${draggable ? 'draggable="true"' : ""}>
    <div class="row"><span class="key">${esc(t.key)}</span><span class="dec ${t.decision}">${t.decision === "undecided" ? "undecided" : esc(t.decision)}</span><span style="flex:1"></span><span class="score" title="priority score">${Math.round(t.score)}</span></div>
    <div class="row" style="margin-top:3px"><span class="title">${esc(t.title)}</span></div>
    <div class="chips">${chips.join("")}</div>
    <div class="scorebar"><i style="width:${t.score}%"></i></div>
  </div>`;
}

const visible = () => state.tasks;
const openTasks = () => state.tasks.filter((t) => t.status !== "done" && t.status !== "dropped");

// ---------- views ----------
function renderNext() {
  const counts = state.meta.counts_by_status || {};
  const open = openTasks();
  const overdue = open.filter((t) => t.days_until_due !== null && t.days_until_due < 0).length;
  const undecided = open.filter((t) => t.decision === "undecided").length;
  const waiting = open.reduce((n, t) => n + (t.waiting_on_me.length ? 1 : 0), 0);
  const items = state.next.map((t) => `
    <div class="next-item ${t.focus_rank ? "focused" : ""}">
      <div class="rank">${t.rank}</div>
      <div>${card(t, { showStatus: true })}<div class="why">${t.focus_rank ? "★ " : ""}${esc(t.why_next)}${t.decision_rationale ? " — " + esc(t.decision_rationale) : ""}</div></div>
    </div>`).join("");
  const act = state.activity.map((e) => `<li><span class="who">${esc(e.actor)} · ${esc(fmtWhen(e.at))}</span><br>${esc(e.action)} <a href="#" data-open="${e.task_id}">T-${e.task_id}</a>${e.rationale ? ": " + esc(e.rationale.slice(0, 110)) : ""}</li>`).join("");
  return `<div class="next-layout">
    <div>
      <h2>Do these next</h2>
      <p class="sub">Agent-selected focus first (★), then ranked by score. Everything else can wait — or be dropped.</p>
      <div class="next-list">${items || '<div class="empty">Nothing to do. Enjoy it.</div>'}</div>
    </div>
    <div>
      <div class="panel"><h3>At a glance</h3><div class="stat-grid">
        <div class="stat"><b>${open.length}</b><span>open</span></div>
        <div class="stat"><b style="color:var(--do)">${overdue}</b><span>overdue</span></div>
        <div class="stat"><b>${undecided}</b><span>undecided</span></div>
        <div class="stat"><b>${waiting}</b><span>someone waiting</span></div>
        <div class="stat"><b>${counts.done || 0}</b><span>done</span></div>
        <div class="stat"><b style="color:var(--drop)">${counts.dropped || 0}</b><span>not doing</span></div>
      </div></div>
      <div class="panel"><h3>Recent agent activity</h3><ul class="activity">${act || "<li>No activity yet.</li>"}</ul></div>
    </div>
  </div>`;
}

function renderBoard() {
  const cols = STATUSES.map((s) => {
    let list = visible().filter((t) => t.status === s);
    if (s === "done" || s === "dropped") list = list.sort((a, b) => b.updated_at.localeCompare(a.updated_at)).slice(0, 15);
    else list = list.sort((a, b) => (a.focus_rank ?? 99) - (b.focus_rank ?? 99) || b.score - a.score);
    return `<div class="col ${s === "done" || s === "dropped" ? "closed" : ""}" data-status="${s}">
      <div class="col-head"><span>${STATUS_LABEL[s]}</span><span class="n">${list.length}</span></div>
      ${list.map((t) => card(t, { draggable: true })).join("")}
    </div>`;
  }).join("");
  return `<h2>Board</h2><p class="sub">Drag cards between columns. Dropping a card on “Dropped” puts it on the not-to-do list.</p><div class="board">${cols}</div>`;
}

function renderMatrix() {
  const open = openTasks();
  const quad = (q) => {
    const list = open.filter((t) => t.quadrant === q).sort((a, b) => b.score - a.score);
    return `<div class="quad ${q}"><h3>${QUADS[q].title}<span class="key">${list.length}</span></h3><p>${QUADS[q].hint}</p>
      ${list.map((t) => card(t) + (t.decision !== "undecided" && t.decision !== q ? `<div class="mismatch">Decided “${esc(t.decision)}” — matrix suggests “${q}”</div>` : "")).join("") || '<p>—</p>'}</div>`;
  };
  return `<h2>Eisenhower matrix</h2><p class="sub">Important = importance or impact ≥ 4. Urgent = effective urgency ≥ 4 (includes due date).</p>
    <div class="matrix">
      <div></div><div class="axis">Urgent</div><div class="axis">Not urgent</div>
      <div class="axis y">Important</div>${quad("do")}${quad("schedule")}
      <div class="axis y">Not important</div>${quad("delegate")}${quad("drop")}
    </div>`;
}

// Calendar apps can't send our Authorization header, so the link itself has to carry the token.
const calendarFeedUrl = (origin, token) => origin + "/calendar.ics" + (token ? "?token=" + encodeURIComponent(token) : "");

async function copyCalendarLink() {
  const url = calendarFeedUrl(location.origin, localStorage.getItem("nottodo_token"));
  try { await navigator.clipboard.writeText(url); toast("Calendar link copied"); }
  catch { prompt("Copy this calendar link:", url); } // the clipboard needs https or localhost
}

function renderUpcoming() {
  const open = openTasks();
  const groups = [
    ["overdue", "Overdue", (d) => d < 0],
    ["today", "Today", (d) => d === 0],
    ["tomorrow", "Tomorrow", (d) => d === 1],
    ["week", "Next 7 days", (d) => d >= 2 && d <= 7],
    ["month", "Next 30 days", (d) => d > 7 && d <= 30],
    ["later", "Later", (d) => d > 30],
  ];
  const sections = groups.map(([cls, label, fn]) => {
    const list = open.filter((t) => t.days_until_due !== null && fn(t.days_until_due)).sort((a, b) => a.due_date.localeCompare(b.due_date) || b.score - a.score);
    if (!list.length) return "";
    return `<section class="${cls}"><h3>${label}<span class="key">${list.length}</span></h3><div class="list">${list.map((t) => card(t, { showStatus: true })).join("")}</div></section>`;
  }).join("");
  const scheduled = open.filter((t) => t.scheduled_start).sort((a, b) => new Date(a.scheduled_start) - new Date(b.scheduled_start));
  const sched = scheduled.length ? `<section><h3>Scheduled slots<span class="key">${scheduled.length}</span></h3><div class="list">${scheduled.map((t) => card(t)).join("")}</div></section>` : "";
  const noDate = open.filter((t) => !t.due_date && !t.scheduled_start).length;
  const hasToken = !!localStorage.getItem("nottodo_token");
  const feed = location.origin + "/calendar.ics" + (hasToken ? "?token=…" : "");
  return `<h2>Upcoming</h2>
    <p class="ics-hint">Calendar sync: subscribe to <code>${esc(feed)}</code> in Google Calendar (“From URL”) to see due dates and scheduled slots. <button class="btn" id="copy-feed">Copy link</button>${hasToken ? " The copied link contains your access token: anyone who has it can use this server, so keep it private." : ""} ${noDate} open task(s) have no date.</p>
    <div class="agenda">${sched}${sections || '<div class="empty">No dated tasks.</div>'}</div>`;
}

function renderDropped() {
  const list = visible().filter((t) => t.status === "dropped").sort((a, b) => b.updated_at.localeCompare(a.updated_at));
  return `<h2>Not-to-do list</h2><p class="sub">Consciously dropped. Each one is time you got back.</p>
    <div class="dropped-list">${list.map((t) => `<div class="dropped-item">${card(t)}<div class="rationale">${esc(t.decision_rationale || "No reason given")}</div><div class="why">by ${esc(t.updated_by)} · ${esc(fmtWhen(t.updated_at))} · <a href="#" data-revive="${t.id}">bring back</a></div></div>`).join("") || '<div class="empty">Nothing dropped yet. Be brave.</div>'}</div>`;
}

const VIEWS = { next: renderNext, board: renderBoard, matrix: renderMatrix, upcoming: renderUpcoming, dropped: renderDropped, explore: renderExplore, insights: renderInsights };
const AFTER_RENDER = { board: wireBoard, upcoming: () => { $("#copy-feed").onclick = copyCalendarLink; }, explore: afterRenderExplore, insights: afterRenderInsights };

function render() {
  document.querySelectorAll(".tabs button").forEach((b) => b.classList.toggle("active", b.dataset.view === state.view));
  $("#view").innerHTML = VIEWS[state.view]();
  if (AFTER_RENDER[state.view]) AFTER_RENDER[state.view]();
}

// ---------- board drag & drop ----------
function wireBoard() {
  document.querySelectorAll('.card[draggable="true"]').forEach((c) => {
    c.addEventListener("dragstart", (e) => { e.dataTransfer.setData("text/plain", c.dataset.id); c.classList.add("dragging"); });
    c.addEventListener("dragend", () => c.classList.remove("dragging"));
  });
  document.querySelectorAll(".col").forEach((col) => {
    col.addEventListener("dragover", (e) => { e.preventDefault(); col.classList.add("drop-target"); });
    col.addEventListener("dragleave", () => col.classList.remove("drop-target"));
    col.addEventListener("drop", async (e) => {
      e.preventDefault(); col.classList.remove("drop-target");
      const id = Number(e.dataTransfer.getData("text/plain"));
      const status = col.dataset.status;
      const t = state.tasks.find((x) => x.id === id);
      if (!t || t.status === status) return;
      let rationale = "";
      if (status === "dropped") {
        rationale = prompt(`Why drop “${t.title}”?`, "Not worth my time right now.");
        if (rationale === null) return;
      }
      try {
        await api(`/api/tasks/${id}`, { method: "PATCH", body: { fields: { status }, rationale } });
        toast(`${t.key} → ${STATUS_LABEL[status]}`);
        load();
      } catch (err) { toast(err.message, true); }
    });
  });
}

// ---------- drawer ----------
const dots = (n) => `<span class="dots">${"●".repeat(n)}<span class="off">${"●".repeat(5 - n)}</span></span>`;
const list = (a) => (a && a.length ? a.map(esc).join(", ") : "—");
const kv = (rows) => `<dl class="kv">${rows.filter(([, v]) => v !== null && v !== undefined && v !== "").map(([k, v]) => `<dt>${k}</dt><dd>${v}</dd>`).join("")}</dl>`;

function describeChange(field, [a, b]) {
  const f = (v) => (v === null || v === "" ? "∅" : Array.isArray(v) ? `[${v.join(", ")}]` : typeof v === "object" ? JSON.stringify(v) : v);
  return `${esc(field)}: ${esc(f(a))} → ${esc(f(b))}`;
}

async function openTask(id, animate = true) {
  state.openId = id;
  window.history.replaceState(null, "", `#${state.view}/${id}`);
  let t, events;
  try { [t, events] = await Promise.all([api(`/api/tasks/${id}`), api(`/api/tasks/${id}/events`)]); }
  catch (e) { toast(e.message, true); return; }
  const maxPts = { importance: 22, urgency: 22, impact: 16, cost_of_inaction: 16, quick_win: 8, people_waiting: 8, hard_deadline: 8 };
  const breakdown = t.score_breakdown.map((b) => `<span>${esc(human(b.factor))}</span><span class="bar"><i style="width:${(b.points / maxPts[b.factor]) * 100}%"></i></span><span class="score">${b.points}</span><span class="why-cell">${esc(b.why)}</span>`).join("");
  const history = events.slice().reverse().map((e) => {
    const changes = e.action === "create" ? "" : Object.entries(e.changes || {}).map(([k, v]) => `<div class="change">${describeChange(k, v)}</div>`).join("");
    return `<li><div class="meta">${esc(fmtWhen(e.at))} · ${esc(e.actor)} · ${esc(e.action)}</div>${changes}${e.rationale ? `<div class="note">${esc(e.rationale)}</div>` : ""}</li>`;
  }).join("");
  const due = dueInfo(t);
  const decBtns = ["do", "schedule", "delegate", "drop"].map((d) => `<button class="${d} ${t.decision === d ? "current" : ""}" data-decide="${d}">${d}</button>`).join("");
  $("#drawer-body").innerHTML = `
    <button class="ghost close" id="close-drawer" aria-label="Close">✕</button>
    <div class="key">${esc(t.key)} · ${esc(STATUS_LABEL[t.status])} · score ${t.score} · created by ${esc(t.created_by)}</div>
    <h2 style="margin-top:6px">${esc(t.title)}</h2>
    ${t.description ? `<p class="desc">${esc(t.description)}</p>` : ""}
    ${t.outcome ? `<p><b>Done when:</b> ${esc(t.outcome)}</p>` : ""}

    <div class="section"><h4>Decision</h4>
      ${t.decision !== "undecided" ? `<div class="decision-box"><span class="dec ${t.decision}">${esc(t.decision)}</span> — ${esc(t.decision_rationale)}</div>` : `<p class="sub" style="margin:0 0 8px">Undecided. The matrix suggests <b>${esc(t.suggested_decision)}</b>.</p>`}
      <div class="decide">${decBtns}
        <select id="move-status" aria-label="Status">${STATUSES.map((s) => `<option value="${s}" ${s === t.status ? "selected" : ""}>${STATUS_LABEL[s]}</option>`).join("")}</select>
      </div>
    </div>

    <div class="section"><h4>Why it scores ${t.score}</h4><div class="breakdown">${breakdown}</div></div>

    <div class="section"><h4>Time</h4>${kv([
      ["Due", due ? `${esc(t.due_date)} <span class="chip ${due.cls}">${esc(due.label)}</span>` : "—"],
      ["Scheduled", t.scheduled_start ? esc(fmtDateTime(t.scheduled_start)) + (t.scheduled_end ? " – " + esc(new Date(t.scheduled_end).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" })) : "") : null],
      ["Estimate", t.estimate_minutes ? `${t.estimate_minutes} min` : null],
      ["Completed", t.completed_at ? esc(fmtWhen(t.completed_at)) : null],
    ])}</div>

    <div class="section"><h4>Where can I do this?</h4>
      <div class="drawer-pills">${doableOptions().map((o) => {
        const on = (t.doable_in || []).includes(o.key);
        return `<button type="button" class="pill" data-task-doable="${esc(o.key)}" aria-pressed="${on}">${esc(o.label)}</button>`;
      }).join("") || '<span class="key">No settings configured yet.</span>'}</div>
      <p class="sub" style="margin:6px 0 0;font-size:12px">Tap to toggle one or more settings. Separate from Context (the kind of work).</p>
    </div>

    <div class="section"><h4>Judgement</h4>${kv([
      ["Importance", dots(t.importance)], ["Urgency", `${dots(t.urgency)} <span class="key">effective ${t.effective_urgency}</span>`],
      ["Impact", dots(t.impact)], ["Effort", dots(t.effort)], ["Cost of not doing", dots(t.cost_of_inaction)],
      ["If never done", esc(t.cost_of_inaction_note)], ["Energy", esc(t.energy)], ["Context", esc(human(t.context))],
      ["Quadrant", esc(t.quadrant)],
    ])}</div>

    <div class="section"><h4>People</h4>${kv([
      ["Assignee", esc(t.assignee)], ["Requested by", esc(t.requested_by)], ["Waiting on me", list(t.waiting_on_me)],
      ["I'm waiting for", list(t.waiting_for)], ["Stakeholders", list(t.stakeholders)],
    ])}</div>

    <div class="section"><h4>Why it matters</h4>${kv([
      ["Project", esc(t.project)], ["Area", esc(t.area)], ["Goals", list(t.goals)], ["Helps with", esc(t.helps_with)],
      ["Tags", t.tags.length ? t.tags.map((x) => `<span class="chip tag">${esc(x)}</span>`).join(" ") : "—"],
      ["Depends on", t.depends_on.length ? t.depends_on.map((d) => `<a href="#" data-open="${d}">T-${d}</a>`).join(", ") : null],
      ["Source", `${esc(t.source.kind)}${t.source.ref ? " · " + esc(t.source.ref) : ""}${t.source.url ? ` · <a href="${esc(t.source.url)}" target="_blank" rel="noopener">open</a>` : ""}`],
      ["External key", t.external_key ? `<span class="key">${esc(t.external_key)}</span>` : null],
      ["Links", t.links.length ? t.links.map((l) => `<a href="${esc(l.url)}" target="_blank" rel="noopener">${esc(l.label)}</a>`).join(", ") : null],
    ])}</div>

    ${t.status === "done" || t.status === "dropped" ? `<div class="section"><h4>Hindsight — teaches your agents what matters</h4>
      <p class="sub" style="margin:0 0 8px">${t.status === "done" ? "Now that it's done: how much did it really matter?" : "You dropped it. Looking back, how much did it matter?"}</p>
      <div class="decide hindsight">${[1, 2, 3, 4, 5].map((n) => `<button data-hv="${n}" class="${t.hindsight_value === n ? "current" : ""}" title="${["", "not at all", "a little", "somewhat", "a lot", "hugely"][n]}">${n}</button>`).join("")}
        ${t.status === "dropped" ? `<span class="spacer"></span><span class="sub" style="margin:0">Regret dropping it?</span>
          <button data-regret="true" class="${t.drop_regretted === true ? "current" : ""}">yes</button><button data-regret="false" class="${t.drop_regretted === false ? "current" : ""}">no</button>` : ""}
      </div>
      ${t.hindsight_note ? `<p class="desc" style="margin:8px 0 0">${esc(t.hindsight_note)}</p>` : ""}
    </div>` : ""}

    <div class="section"><h4>Comment</h4>
      <textarea id="comment-text" placeholder="Note for your agents…"></textarea>
      <div style="margin-top:6px"><button class="btn" id="comment-send">Add comment</button></div>
    </div>

    <div class="section"><h4>History</h4><ul class="history">${history}</ul></div>`;
  if (animate) { $("#drawer").classList.add("open"); $("#scrim").classList.add("open"); $("#drawer").setAttribute("aria-hidden", "false"); }

  $("#close-drawer").onclick = closeDrawer;
  $("#move-status").onchange = async (e) => {
    const status = e.target.value;
    let rationale = "";
    if (status === "dropped") { rationale = prompt("Why drop it?", ""); if (rationale === null) { e.target.value = t.status; return; } }
    try { await api(`/api/tasks/${t.id}`, { method: "PATCH", body: { fields: { status }, rationale } }); toast("Moved"); load(); }
    catch (err) { toast(err.message, true); }
  };
  document.querySelectorAll("[data-decide]").forEach((b) => b.onclick = async () => {
    const decision = b.dataset.decide;
    const rationale = prompt(`Why “${decision}”?`, t.decision === decision ? t.decision_rationale : "");
    if (!rationale) return;
    try { await api(`/api/tasks/${t.id}/decision`, { method: "POST", body: { decision, rationale } }); toast(`Decided: ${decision}`); load(); }
    catch (err) { toast(err.message, true); }
  });
  const feedback = async (fields, msg) => {
    try { await api(`/api/tasks/${t.id}`, { method: "PATCH", body: { fields, rationale: "Hindsight feedback" } }); toast(msg); load(); }
    catch (err) { toast(err.message, true); }
  };
  document.querySelectorAll("[data-hv]").forEach((b) => b.onclick = () => feedback({ hindsight_value: Number(b.dataset.hv) }, `Hindsight value ${b.dataset.hv}/5 saved`));
  document.querySelectorAll("[data-regret]").forEach((b) => b.onclick = () => feedback({ drop_regretted: b.dataset.regret === "true" }, "Saved"));
  let currentDoable = [...(t.doable_in || [])];
  let doableQueue = Promise.resolve();
  let doablePending = 0;
  document.querySelectorAll("[data-task-doable]").forEach((b) => b.onclick = () => {
    const key = b.dataset.taskDoable;
    currentDoable = currentDoable.includes(key) ? currentDoable.filter((x) => x !== key) : [...currentDoable, key];
    b.setAttribute("aria-pressed", String(currentDoable.includes(key)));
    const snapshot = [...currentDoable];
    doablePending += 1;
    doableQueue = doableQueue.then(async () => {
      try {
        await api(`/api/tasks/${t.id}`, {
          method: "PATCH",
          body: { fields: { doable_in: snapshot }, rationale: "Updated where to do it" },
        });
        toast(snapshot.length ? `Where: ${snapshot.map(doableLabel).join(", ")}` : "Cleared where-to-do-it");
      } catch (err) {
        toast(err.message, true);
      } finally {
        doablePending -= 1;
        if (doablePending === 0) await load();
      }
    });
  });
  $("#comment-send").onclick = async () => {
    const text = $("#comment-text").value.trim();
    if (!text) return;
    try { await api(`/api/tasks/${t.id}/comments`, { method: "POST", body: { text } }); toast("Comment added"); openTask(t.id, false); }
    catch (err) { toast(err.message, true); }
  };
}

function closeDrawer() {
  if (state.openId !== null) window.history.replaceState(null, "", `#${state.view}`);
  state.openId = null;
  $("#drawer").classList.remove("open"); $("#scrim").classList.remove("open"); $("#drawer").setAttribute("aria-hidden", "true");
}

// ---------- manage doable_in options modal ----------
function openOptionsModal() {
  state.optionsModalOpen = true;
  $("#options-modal").hidden = false;
  renderOptionsModal();
}

function closeOptionsModal() {
  state.optionsModalOpen = false;
  $("#options-modal").hidden = true;
}

function renderOptionsModal() {
  const modal = $("#options-modal");
  const rows = doableOptions().map((o) => `
    <div class="opt-row" data-opt-key="${esc(o.key)}">
      <input class="opt-label" type="text" value="${esc(o.label)}" aria-label="Label for ${esc(o.key)}" placeholder="Label">
      <input class="opt-key" type="text" value="${esc(o.key)}" aria-label="Key for ${esc(o.label)}" placeholder="snake_case_key">
      <span class="key opt-count">${o.task_count || 0} task${o.task_count === 1 ? "" : "s"}</span>
      <button type="button" class="btn opt-save">Save</button>
      <button type="button" class="ghost opt-del" ${o.task_count > 0 ? 'disabled title="Remove from tasks or rename instead"' : 'title="Delete unused setting"'}>Delete</button>
    </div>`).join("");
  modal.innerHTML = `<div class="modal-card">
    <button type="button" class="ghost close" id="opt-close" aria-label="Close">✕</button>
    <h2>Where can I do this?</h2>
    <p class="sub" style="margin-bottom:12px">Add, rename, or remove unused settings. Renaming a key updates every task that uses it.</p>
    <div class="opt-list">${rows || '<p class="sub">No settings configured yet.</p>'}</div>
    <form class="opt-add" id="opt-add-form" autocomplete="off">
      <input id="opt-new-label" type="text" placeholder="New label (e.g. On the train)" aria-label="New label" required>
      <input id="opt-new-key" type="text" placeholder="key (e.g. on_the_train)" aria-label="New key" required>
      <button type="submit" class="btn">Add</button>
    </form>
  </div>`;
  $("#opt-close").onclick = closeOptionsModal;
  modal.onclick = (e) => { if (e.target === modal) closeOptionsModal(); };
  let keyTouched = false;
  $("#opt-new-key").addEventListener("input", () => { keyTouched = true; });
  $("#opt-new-label").addEventListener("input", (e) => {
    if (!keyTouched) $("#opt-new-key").value = slugKey(e.target.value);
  });
  $("#opt-add-form").onsubmit = async (e) => {
    e.preventDefault();
    const label = $("#opt-new-label").value.trim();
    const key = $("#opt-new-key").value.trim();
    if (!key) return;
    try {
      await api("/api/options/doable_in", { method: "POST", body: { key, label } });
      toast(`Added “${label || key}”`);
      load();
    } catch (err) { toast(err.message, true); }
  };
  modal.querySelectorAll(".opt-row").forEach((row) => {
    const oldKey = row.dataset.optKey;
    row.querySelector(".opt-save").onclick = async () => {
      const label = row.querySelector(".opt-label").value.trim();
      const newKey = row.querySelector(".opt-key").value.trim();
      try {
        const res = await api(`/api/options/doable_in/${encodeURIComponent(oldKey)}`, {
          method: "PATCH",
          body: { new_key: newKey, label },
        });
        if (newKey !== oldKey) {
          state.filters.doable_in = state.filters.doable_in.map((k) => (k === oldKey ? newKey : k));
        }
        toast(res.migrated_tasks ? `Saved & migrated ${res.migrated_tasks} task(s)` : "Saved");
        load();
      } catch (err) { toast(err.message, true); }
    };
    row.querySelector(".opt-del").onclick = async () => {
      if (!confirm(`Delete unused setting “${oldKey}”?`)) return;
      try {
        await api(`/api/options/doable_in/${encodeURIComponent(oldKey)}`, { method: "DELETE" });
        state.filters.doable_in = state.filters.doable_in.filter((k) => k !== oldKey);
        toast("Deleted");
        load();
      } catch (err) { toast(err.message, true); }
    };
  });
}

// ---------- wiring ----------
document.querySelectorAll(".tabs button").forEach((b) => b.addEventListener("click", () => {
  state.view = b.dataset.view; location.hash = state.view; render();
}));
$("#view").addEventListener("click", async (e) => {
  const revive = e.target.closest("[data-revive]");
  if (revive) {
    e.preventDefault();
    try { await api(`/api/tasks/${revive.dataset.revive}`, { method: "PATCH", body: { fields: { status: "backlog" }, rationale: "Brought back from the not-to-do list" } }); toast("Back in backlog"); load(); }
    catch (err) { toast(err.message, true); }
    return;
  }
  const link = e.target.closest("[data-open]");
  if (link) { e.preventDefault(); openTask(Number(link.dataset.open)); return; }
  const c = e.target.closest(".card");
  if (c) openTask(Number(c.dataset.id));
});
$("#drawer").addEventListener("click", (e) => {
  const link = e.target.closest("[data-open]");
  if (link) { e.preventDefault(); openTask(Number(link.dataset.open), false); }
});
$("#scrim").onclick = closeDrawer;
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") {
    if (state.optionsModalOpen) closeOptionsModal();
    else closeDrawer();
  }
});

let qTimer;
$("#f-q").addEventListener("input", (e) => { clearTimeout(qTimer); qTimer = setTimeout(() => { state.filters.q = e.target.value.trim(); load(); }, 250); });
for (const k of ["project", "area", "assignee", "tag"]) $("#f-" + k).addEventListener("change", (e) => { state.filters[k] = e.target.value; load(); });
$("#f-doable-in").addEventListener("click", (e) => {
  const unsetBtn = e.target.closest("[data-doable-unset]");
  if (unsetBtn) {
    state.filters.doable_in_unset = !state.filters.doable_in_unset;
    if (state.filters.doable_in_unset) state.filters.doable_in = [];
    load();
    return;
  }
  const btn = e.target.closest("[data-doable]");
  if (!btn) return;
  const key = btn.dataset.doable;
  state.filters.doable_in_unset = false;
  state.filters.doable_in = state.filters.doable_in.includes(key)
    ? state.filters.doable_in.filter((x) => x !== key)
    : [...state.filters.doable_in, key];
  load();
});
$("#manage-doable-in").onclick = openOptionsModal;
$("#f-clear").onclick = () => {
  state.filters = { q: "", project: "", area: "", assignee: "", tag: "", doable_in: [], doable_in_unset: false };
  $("#f-q").value = "";
  load();
};
$("#capture").addEventListener("submit", async (e) => {
  e.preventDefault();
  const title = $("#capture-title").value.trim();
  if (!title) return;
  try {
    const t = await api("/api/tasks", { method: "POST", body: { fields: { title, source: { kind: "manual" } }, rationale: "Quick capture" } });
    $("#capture-title").value = "";
    toast(`${t.key} added to Inbox — your agents will enrich it`);
    load();
  } catch (err) { toast(err.message, true); }
});

// Deep links: #board, #board/12 (task T-12 open), #explore?x=importance&y=effort, #explore?view=<name>
function parseHash() {
  // split before decoding: values may contain an encoded "?", "&" or "+" (URLSearchParams decodes them)
  const [path, ...query] = location.hash.slice(1).split("?");
  const [view, id] = path.split("/");
  return { view: VIEWS[view] ? view : null, id: Number(id) || null, params: new URLSearchParams(query.join("?")) };
}
function applyHash(initial = false) {
  const h = parseHash();
  if (h.view === "explore" && [...h.params.keys()].length) applyExploreParams(h.params);
  const viewChanged = h.view && (h.view !== state.view || h.view === "explore");
  if (h.view) state.view = h.view;
  if (!initial && viewChanged) render();
  if (h.id && h.id !== state.openId) openTask(h.id);
  else if (!h.id && state.openId !== null && !initial) closeDrawer();
}
window.addEventListener("hashchange", () => applyHash());
applyHash(true);
load();
// auto-refresh, except on views where a refresh would reset what you're looking at
setInterval(() => { if (!document.hidden && !state.openId && !state.optionsModalOpen && !["explore", "insights"].includes(state.view)) load(); }, 30000);
