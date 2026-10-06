async function fetchJson(url, options) {
  const res = await fetch(url, options);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(data.detail || res.statusText);
  }
  return data;
}

function eventMeta(e) {
  const extra = e.extra && typeof e.extra === "object" ? e.extra : {};
  return {
    scene_id: e.scene_id ?? extra.scene_id,
    condition: e.condition ?? extra.condition,
    attempt: e.attempt ?? extra.attempt,
    prompting_variant: e.prompting_variant ?? extra.prompting_variant,
    model_candidate: e.model_candidate ?? extra.model_candidate,
  };
}

function formatMeta(e) {
  const m = eventMeta(e);
  const parts = [];
  if (m.scene_id) parts.push(`scene=${m.scene_id}`);
  if (m.condition) parts.push(`cond=${m.condition}`);
  if (m.attempt != null) parts.push(`try=${m.attempt}`);
  if (m.prompting_variant) parts.push(`var=${m.prompting_variant}`);
  if (m.model_candidate) parts.push(`cand=${m.model_candidate}`);
  return parts.join(" · ") || "";
}

const chartInstances = {};

function setTab(name) {
  document.querySelectorAll(".tab").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.tab === name);
  });
  document.querySelectorAll(".tab-panel").forEach((panel) => {
    const active = panel.id === `panel-${name}`;
    panel.hidden = !active;
    panel.classList.toggle("active", active);
  });
  if (name === "results") {
    loadResults().catch(console.error);
  }
  if (name === "usage") {
    loadLedger().catch(console.error);
  }
}

document.querySelectorAll(".tab").forEach((btn) => {
  btn.addEventListener("click", () => setTab(btn.dataset.tab));
});

async function loadProfiles() {
  const data = await fetchJson("/api/profiles");
  const sel = document.getElementById("profile");
  sel.innerHTML = "";
  for (const p of data.profiles) {
    const opt = document.createElement("option");
    opt.value = p.id;
    opt.textContent = p.label;
    if (p.id === data.default_profile) opt.selected = true;
    sel.appendChild(opt);
  }
  sel.addEventListener("change", loadTiers);
  await loadTiers();
}

async function loadTiers() {
  const profile = document.getElementById("profile").value;
  const data = await fetchJson(`/api/models?profile=${encodeURIComponent(profile)}`);
  const sel = document.getElementById("tier");
  sel.innerHTML = "";
  for (const t of data.tiers) {
    const opt = document.createElement("option");
    opt.value = t.id;
    opt.textContent = `${t.label} (~${t.vram_hint_gb} GB VRAM hint)`;
    sel.appendChild(opt);
  }
  const candSel = document.getElementById("model_candidate");
  const prev = candSel.value;
  candSel.innerHTML = '<option value="">— none —</option>';
  for (const c of data.candidates || []) {
    const opt = document.createElement("option");
    opt.value = c.id;
    opt.textContent = `${c.label} (~${c.vram_hint_gb} GB)`;
    candSel.appendChild(opt);
  }
  if (prev && [...candSel.options].some((o) => o.value === prev)) {
    candSel.value = prev;
  }
}

async function loadHealth() {
  const data = await fetchJson("/api/health");
  document.getElementById("health-out").textContent = JSON.stringify(data, null, 2);
}

async function loadLedger() {
  const [events, summary] = await Promise.all([
    fetchJson("/api/ledger?limit=30"),
    fetchJson("/api/summary"),
  ]);
  document.getElementById("summary").textContent =
    `Events: ${summary.total_events} | LLM tokens: ${summary.llm_total_tokens} | Video GPU s: ${summary.video_gpu_seconds.toFixed(1)}`;
  const tbody = document.getElementById("ledger-body");
  tbody.innerHTML = "";
  for (const e of events.events || []) {
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td>${e.recorded_at || e.client_timestamp || ""}</td>
      <td>${e.event_type || ""}</td>
      <td>${e.host_profile || ""}</td>
      <td>${e.tier || ""}</td>
      <td>${e.total_tokens ?? ""}</td>
      <td>${e.gpu_seconds != null ? Number(e.gpu_seconds).toFixed(1) : ""}</td>
      <td>${formatMeta(e)}</td>
    `;
    tbody.appendChild(tr);
  }
}

function metadataFields() {
  const attemptRaw = document.getElementById("attempt").value;
  const candidate = document.getElementById("model_candidate").value;
  const meta = {
    condition: document.getElementById("condition").value.trim() || null,
    scene_id: document.getElementById("scene_id").value.trim() || null,
    attempt: attemptRaw === "" ? null : Number(attemptRaw),
    prompting_variant: document.getElementById("prompting_variant").value.trim() || null,
    model_candidate: candidate || null,
  };
  return Object.fromEntries(Object.entries(meta).filter(([, v]) => v != null && v !== ""));
}

function bodyBase() {
  const seedRaw = document.getElementById("seed").value;
  return {
    profile: document.getElementById("profile").value,
    tier: document.getElementById("tier").value,
    seed: seedRaw === "" ? null : Number(seedRaw),
    ...metadataFields(),
  };
}

document.getElementById("btn-smoke").addEventListener("click", async () => {
  const out = document.getElementById("gen-out");
  out.textContent = "Running…";
  try {
    const data = await fetchJson("/api/generate/smoke", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        ...bodyBase(),
        prompt: document.getElementById("prompt").value,
      }),
    });
    out.textContent = JSON.stringify(data, null, 2);
    await loadLedger();
  } catch (err) {
    out.textContent = String(err);
  }
});

document.getElementById("btn-agent").addEventListener("click", async () => {
  const out = document.getElementById("gen-out");
  out.textContent = "Planning…";
  try {
    const data = await fetchJson("/api/generate/agent", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        ...bodyBase(),
        idea: document.getElementById("prompt").value,
      }),
    });
    out.textContent = JSON.stringify(data, null, 2);
    await loadLedger();
  } catch (err) {
    out.textContent = String(err);
  }
});

function renderChart(chartId, series) {
  const emptyEl = document.getElementById(`empty-${chartId}`);
  const canvas = document.getElementById(`chart-${chartId}`);
  if (chartInstances[chartId]) {
    chartInstances[chartId].destroy();
    delete chartInstances[chartId];
  }
  if (series.empty) {
    emptyEl.hidden = false;
    emptyEl.textContent = series.message || "No data yet.";
    canvas.hidden = true;
    return;
  }
  emptyEl.hidden = true;
  canvas.hidden = false;
  const borderColors = ["#3d6cf5", "#6bcf7a", "#f5a623"];
  const fillColors = ["rgba(61, 108, 245, 0.45)", "rgba(107, 207, 122, 0.45)", "rgba(245, 166, 35, 0.45)"];
  const datasets = (series.datasets || []).map((ds, i) => ({
    label: ds.label,
    data: ds.data,
    borderColor: borderColors[i % borderColors.length],
    backgroundColor: fillColors[i % fillColors.length],
  }));
  chartInstances[chartId] = new Chart(canvas, {
    type: chartId === "agentic_vs_direct" ? "bar" : "line",
    data: {
      labels: series.labels,
      datasets: datasets.length ? datasets : [{ label: "No data", data: [] }],
    },
    options: {
      responsive: true,
      plugins: { legend: { labels: { color: "#e8e8e8" } } },
      scales: {
        x: { ticks: { color: "#9aa3b2" } },
        y: { ticks: { color: "#9aa3b2" }, beginAtZero: true },
      },
    },
  });
}

async function loadCharts() {
  const charts = ["rubric_by_iteration", "agentic_vs_direct", "quality_cost_per_minute"];
  for (const chart of charts) {
    const series = await fetchJson(`/api/reports/series?chart=${encodeURIComponent(chart)}`);
    renderChart(chart, series);
  }
}

function renderProposalTable(key, block) {
  if (!block || !block.columns) return "";
  const thead = block.columns.map((c) => `<th>${c}</th>`).join("");
  const rows = (block.rows || [])
    .map((row) => `<tr>${row.map((cell) => `<td>${cell}</td>`).join("")}</tr>`)
    .join("");
  return `<div class="proposal-table"><h3>${block.title || key}</h3><table><thead><tr>${thead}</tr></thead><tbody>${rows}</tbody></table></div>`;
}

async function loadProposalTables() {
  const data = await fetchJson("/api/proposal/tables");
  const tables = data.tables || {};
  const container = document.getElementById("proposal-tables");
  container.innerHTML = "";
  const fig = tables.figure_1;
  const figWrap = document.getElementById("proposal-figure");
  if (fig && fig.image) {
    figWrap.hidden = false;
    document.getElementById("proposal-figure-img").src = `/${fig.image.replace(/^\//, "")}`;
    document.getElementById("proposal-figure-caption").textContent =
      fig.caption || fig.title || "Workflow figure (placeholder until team PDF export)";
  }
  for (const key of ["table_1", "timeline", "work_delegation"]) {
    if (tables[key]) {
      container.insertAdjacentHTML("beforeend", renderProposalTable(key, tables[key]));
    }
  }
}

async function loadRubricConfig() {
  const data = await fetchJson("/api/rubric/config");
  const sel = document.getElementById("rubric-dimension");
  sel.innerHTML = "";
  for (const d of data.dimensions || []) {
    const opt = document.createElement("option");
    opt.value = d.id;
    opt.textContent = d.label || d.id;
    sel.appendChild(opt);
  }
}

async function loadResults() {
  await Promise.all([loadRubricConfig(), loadCharts(), loadProposalTables()]);
}

document.getElementById("btn-refresh-results").addEventListener("click", () => {
  loadResults().catch(console.error);
});

document.getElementById("btn-export-csv").addEventListener("click", () => {
  window.location.href = "/api/reports/export.csv";
});

document.getElementById("rubric-form").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const out = document.getElementById("rubric-out");
  const fd = new FormData(ev.target);
  const body = {
    scene_id: fd.get("scene_id"),
    dimension: fd.get("dimension"),
    score: Number(fd.get("score")),
    iteration: Number(fd.get("iteration") || 1),
    condition: fd.get("condition") || null,
    notes: fd.get("notes") || null,
  };
  out.textContent = "Saving…";
  try {
    const data = await fetchJson("/api/rubric", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    out.textContent = JSON.stringify(data, null, 2);
    await loadCharts();
  } catch (err) {
    out.textContent = String(err);
  }
});

loadProfiles().then(loadHealth).catch(console.error);
