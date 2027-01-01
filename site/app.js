"use strict";

// PR Review Mailbox page. Reads data.json (written by scripts/sync.py) and
// renders stat cards, group-by, tag filters and search. View state lives in
// the URL hash. All GitHub text is inserted with textContent.

const DEFAULT_GROUP = "status";
const MERGED_PAGE = 50; // merged rows shown per group, then "Show more"
const DAY = 86400000;

const state = { data: null, groupBy: DEFAULT_GROUP, filters: new Map(), q: "" };
const $ = (id) => document.getElementById(id);

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") node.className = v;
    else if (k === "style") node.setAttribute("style", v);
    else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else node.setAttribute(k, v === true ? "" : v);
  }
  for (const c of children) {
    if (c === null || c === undefined || c === false) continue;
    node.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return node;
}

function ago(iso) {
  if (!iso) return "";
  const ms = Date.now() - Date.parse(iso);
  const min = Math.round(ms / 60000);
  if (min < 60) return `${Math.max(min, 1)} min`;
  const h = Math.round(min / 60);
  if (h < 48) return `${h} h`;
  return `${Math.round(ms / DAY)} d`;
}

// ---- theme -----------------------------------------------------------------

function initTheme() {
  $("theme-toggle").addEventListener("click", () => {
    const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    try { localStorage.setItem("theme", next); } catch (e) { /* private mode */ }
  });
}

// ---- URL hash state --------------------------------------------------------

function readHash() {
  const params = new URLSearchParams(location.hash.slice(1));
  const dims = new Set(state.data.dimensions.map((d) => d.id));
  state.groupBy = dims.has(params.get("group")) ? params.get("group") : DEFAULT_GROUP;
  state.q = params.get("q") || "";
  state.filters = new Map();
  for (const [k, v] of params) {
    if (dims.has(k) && v) state.filters.set(k, new Set(v.split(",")));
  }
}

function writeHash() {
  const params = new URLSearchParams();
  if (state.groupBy !== DEFAULT_GROUP) params.set("group", state.groupBy);
  for (const [k, set] of state.filters) if (set.size) params.set(k, [...set].join(","));
  if (state.q) params.set("q", state.q);
  const hash = params.toString();
  history.replaceState(null, "", hash ? `#${hash}` : location.pathname + location.search);
}

// ---- helpers ---------------------------------------------------------------

function dim(id) { return state.data.dimensions.find((d) => d.id === id); }
function groupName(dimId, groupId) {
  const g = (dim(dimId)?.groups || []).find((x) => x.id === groupId);
  return g ? g.name : groupId;
}
function shortRepo(repo) { return repo.split("/")[1]; }

function matches(pr) {
  for (const [k, set] of state.filters) {
    if (set.size && !(pr.tags[k] || []).some((g) => set.has(g))) return false;
  }
  if (state.q) {
    const q = state.q.toLowerCase();
    const hay = [pr.title, `#${pr.number}`, String(pr.number), pr.author, pr.repo,
      ...pr.requests.map((r) => r.requester)].join(" ").toLowerCase();
    if (!hay.includes(q)) return false;
  }
  return true;
}

function toggleFilter(dimId, groupId, only = false) {
  const set = state.filters.get(dimId) || new Set();
  if (only) {
    const same = set.size === 1 && set.has(groupId);
    state.filters.set(dimId, same ? new Set() : new Set([groupId]));
  } else {
    set.has(groupId) ? set.delete(groupId) : set.add(groupId);
    state.filters.set(dimId, set);
  }
  render();
}

// ---- rendering -------------------------------------------------------------

function renderHeader() {
  const d = state.data;
  const repoUrl = `https://github.com/${d.mailbox_repo}`;
  const reviewer = $("reviewer-link");
  reviewer.textContent = `@${d.reviewer}`;
  reviewer.href = `https://github.com/${d.reviewer}`;
  $("request-btn").href = `${repoUrl}/issues/new?template=review-request.yml`;
  $("source-link").href = repoUrl;
  $("sync-link").href = `${repoUrl}/actions/workflows/update.yml`;
  $("updated").textContent = `Updated ${ago(d.generated_at)} ago · ${new Date(d.generated_at).toLocaleString()}`;
}

function renderStats() {
  const prs = state.data.prs;
  const active = state.filters.get("status") || new Set();
  const box = $("stats");
  box.replaceChildren();
  for (const g of dim("status").groups) {
    const n = prs.filter((p) => p.status === g.id).length;
    const label = g.name;
    box.append(el("button", {
      class: "stat", type: "button", style: `--c: var(--${g.id})`,
      "aria-pressed": active.size === 1 && active.has(g.id) ? "true" : "false",
      title: `Show only: ${g.name}`,
      onclick: () => toggleFilter("status", g.id, true),
    }, el("span", { class: "stat-value" }, n), el("span", { class: "stat-label" }, label)));
  }

  const open = prs.filter((p) => p.state === "open");
  const perRepo = state.data.repos.map((r) => `${shortRepo(r)} ${open.filter((p) => p.repo === r).length}`);
  const waits = prs.filter((p) => p.status === "queued")
    .map((p) => Date.now() - Date.parse(p.requested_at)).sort((a, b) => a - b);
  const parts = [`${open.length} open`, ...perRepo];
  if (waits.length) {
    const mid = waits[Math.floor((waits.length - 1) / 2)];
    parts.push(`median wait in queue ${ago(new Date(Date.now() - mid).toISOString())}`);
  }
  $("substats").textContent = parts.join(" · ");
}

function renderGroupBy() {
  const box = $("groupby");
  box.replaceChildren();
  for (const d of state.data.dimensions) {
    box.append(el("button", {
      type: "button", role: "radio", "aria-checked": String(d.id === state.groupBy),
      onclick: () => { state.groupBy = d.id; render(); },
    }, d.name));
  }
}

function renderFilters() {
  const box = $("filters");
  box.replaceChildren();
  let any = false;
  for (const [k, set] of state.filters) {
    for (const g of set) {
      any = true;
      box.append(el("button", {
        class: "badge badge-active", type: "button", title: "Remove filter",
        onclick: () => toggleFilter(k, g),
      }, el("span", { class: "dim" }, `${dim(k)?.name || k}:`), groupName(k, g), " ✕"));
    }
  }
  if (any) {
    box.append(el("button", {
      class: "clear", type: "button",
      onclick: () => { state.filters = new Map(); render(); },
    }, "Clear filters"));
  }
  box.hidden = !any;
}

// Meta line parts; each part is a string or an array of strings / nodes.
function metaFor(pr) {
  const parts = [`by ${pr.author}`];
  if (pr.requests.length) {
    const who = ["requested by "];
    pr.requests.forEach((r, i) => {
      if (i) who.push(", ");
      who.push(`@${r.requester} (#${r.issue})`);
      if (r.vip) who.push(" ", el("span", { class: "badge badge-vip", title: "VIP requester: queued first" }, "VIP"));
    });
    parts.push(who);
  }
  const r = pr.last_review;
  switch (pr.status) {
    case "queued":
      parts.push(`waiting ${ago(pr.requested_at)}`);
      if (pr.queue_position) parts.push(`#${pr.queue_position} in queue`);
      break;
    case "needs_rereview":
      parts.push(`updated ${ago(pr.last_push_at)} ago, last reviewed ${ago(r?.submitted_at)} ago`);
      break;
    case "waiting_on_author":
      parts.push(`reviewed ${ago(r?.submitted_at)} ago`);
      break;
    case "waiting_on_ci":
      parts.push(`approved ${ago(r?.submitted_at)} ago`);
      for (const n of pr.needs_team_approval || []) {
        parts.push(`needs @${n.team} (${n.paths.join(", ")})`);
      }
      break;
    case "approved":
      parts.push(`approved ${ago(r?.submitted_at)} ago`);
      break;
    case "merged":
      parts.push(`merged ${ago(pr.closed_at)} ago`);
      break;
  }
  return parts;
}

function renderRow(pr) {
  const row = $("row-template").content.firstElementChild.cloneNode(true);
  const ref = row.querySelector(".pr-ref");
  ref.textContent = `${shortRepo(pr.repo)}#${pr.number}`;
  ref.href = pr.url;
  const title = row.querySelector(".pr-title");
  title.textContent = pr.title;
  title.href = pr.url;
  row.querySelector(".badge-draft").hidden = !pr.draft;
  metaFor(pr).forEach((part, i) => {
    row.querySelector(".pr-meta").append(...(i ? ["  ·  "] : []), ...[part].flat());
  });

  const tags = row.querySelector(".pr-tags");
  for (const d of state.data.dimensions) {
    for (const g of pr.tags[d.id] || []) {
      if (g === "other") continue;
      const isStatus = d.id === "status";
      tags.append(el("button", {
        class: isStatus ? "badge badge-status" : "badge", type: "button",
        style: isStatus ? `--c: var(--${g})` : null,
        title: `Filter ${d.name}: ${groupName(d.id, g)}`,
        onclick: () => toggleFilter(d.id, g),
      }, groupName(d.id, g)));
    }
  }

  const notes = [pr.note, ...pr.requests.filter((r) => r.notes).map((r) => `@${r.requester}: ${r.notes}`)]
    .filter(Boolean);
  if (notes.length) {
    const p = row.querySelector(".pr-note");
    p.textContent = notes.join("  |  ");
    p.hidden = false;
  }
  return row;
}

function sortPrs(prs, groupId) {
  if (groupId === "merged") {
    return prs.sort((a, b) => (b.closed_at || "").localeCompare(a.closed_at || ""));
  }
  // Queue order: VIP requests first, then by request time.
  return prs.sort((a, b) => (b.vip - a.vip) || a.requested_at.localeCompare(b.requested_at) || a.number - b.number);
}

// Rows of one group: open PRs, then at most MERGED_PAGE merged PRs and a
// "Show more" row that appends the next page in place (a full re-render
// would collapse the <details> the user just opened).
function groupList(items) {
  const open = items.filter((p) => p.status !== "merged");
  const merged = sortPrs(items.filter((p) => p.status === "merged"), "merged");
  const ul = el("ul", { class: "prs" }, ...open.map(renderRow));
  let shown = 0;
  const more = el("li", { class: "more" });
  const showNext = () => {
    const next = merged.slice(shown, shown + MERGED_PAGE);
    shown += next.length;
    more.before(...next.map(renderRow));
    const left = merged.length - shown;
    more.replaceChildren(left > 0 ? el("button", { type: "button", onclick: showNext },
      `Show ${Math.min(left, MERGED_PAGE)} more (${left} left)`) : "");
    more.hidden = left <= 0;
  };
  ul.append(more);
  showNext();
  return ul;
}

function renderGroups() {
  const by = dim(state.groupBy);
  let prs = state.data.prs.filter(matches);
  // Merged PRs appear in the Status view, or elsewhere only when the
  // Merged status is selected.
  if (by.id !== "status" && !(state.filters.get("status") || new Set()).has("merged")) {
    prs = prs.filter((p) => p.status !== "merged");
  }
  const box = $("groups");
  box.replaceChildren();
  for (const g of by.groups) {
    // Each PR is listed once per view: under its first tag in this
    // dimension (tags follow the group order of config/categories.yaml).
    let items = prs.filter((p) => (p.tags[by.id] || [])[0] === g.id);
    if (!items.length) continue;
    items = sortPrs(items, null);
    const open = !(by.id === "status" && g.id === "merged");
    box.append(el("details", { class: "group", open },
      el("summary", {},
        el("span", { class: "dot", style: by.id === "status" ? `--c: var(--${g.id})` : null }),
        g.name, el("span", { class: "count" }, `(${items.length})`)),
      groupList(items)));
  }
  $("empty").hidden = box.childElementCount > 0;
}

function render() {
  writeHash();
  renderStats();
  renderGroupBy();
  renderFilters();
  renderGroups();
}

// ---- boot ------------------------------------------------------------------

async function fetchData() {
  // The query string bypasses any cached copy (Pages caches for 10 min).
  const resp = await fetch(`data.json?t=${Date.now()}`, { cache: "no-store" });
  if (!resp.ok) throw new Error(`data.json: HTTP ${resp.status}`);
  return resp.json();
}

// Reload: fetch the latest data.json and re-render, keeping the current
// view (group-by, filters, search). It does not start a sync.
async function reload() {
  const btn = $("reload");
  const note = $("reload-status");
  btn.disabled = true;
  note.textContent = "Loading…";
  try {
    const data = await fetchData();
    const changed = data.generated_at !== state.data.generated_at;
    state.data = data;
    renderHeader();
    render();
    note.textContent = changed ? "New data loaded." : "Already the latest sync.";
  } catch (e) {
    note.textContent = `Reload failed (${e.message}).`;
  } finally {
    btn.disabled = false;
    setTimeout(() => { note.textContent = ""; }, 4000);
  }
}

async function main() {
  initTheme();
  try {
    state.data = await fetchData();
  } catch (e) {
    $("error").textContent = `Could not load the review queue (${e.message}).`;
    $("error").hidden = false;
    return;
  }
  readHash();
  renderHeader();
  $("reload").addEventListener("click", reload);
  const search = $("search");
  search.value = state.q;
  search.addEventListener("input", () => { state.q = search.value.trim(); render(); });
  window.addEventListener("hashchange", () => { readHash(); search.value = state.q; render(); });
  render();
}

main();
