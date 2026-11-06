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
  if (name === "compare") {
    loadCompareTab().catch(console.error);
  }
  if (name === "film") {
    loadFilmTab().catch(console.error);
  }
}

let activeFilmProjectId = null;

document.querySelectorAll(".tab").forEach((btn) => {
  btn.addEventListener("click", () => setTab(btn.dataset.tab));
});

async function fillPromptingVariantSelects() {
  const data = await fetchJson("/api/prompting-variants");
  const defaultId = data.default_variant || "";
  for (const selId of [
    "prompting_variant",
    "film-prompting-variant",
    "compare-prompting-variant",
  ]) {
    const sel = document.getElementById(selId);
    if (!sel) continue;
    const prev = sel.value;
    const emptyLabel = selId === "compare-prompting-variant" ? "— none —" : "— default —";
    sel.innerHTML = `<option value="">${emptyLabel}</option>`;
    for (const v of data.variants || []) {
      const opt = document.createElement("option");
      opt.value = v.id;
      opt.textContent = v.label || v.id;
      if (v.id === defaultId && (selId === "prompting_variant" || selId === "film-prompting-variant")) {
        opt.selected = true;
      }
      sel.appendChild(opt);
    }
    if (prev && [...sel.options].some((o) => o.value === prev)) sel.value = prev;
  }
}

document.getElementById("btn-ab-apply")?.addEventListener("click", () => {
  const base = document.getElementById("ab_scene_base").value.trim();
  if (base) document.getElementById("scene_id").value = base;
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
    `Events: ${summary.total_events} | LLM tokens: ${summary.llm_total_tokens} | GPU s (video + compare): ${summary.video_gpu_seconds.toFixed(1)}`;
  const tbody = document.getElementById("ledger-body");
  tbody.innerHTML = "";
  for (const e of events.events || []) {
    const m = eventMeta(e);
    const extra = e.extra && typeof e.extra === "object" ? e.extra : {};
    const candidate =
      m.model_candidate || extra.model_candidate || e.model || "";
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td>${e.recorded_at || e.client_timestamp || ""}</td>
      <td>${e.event_type || ""}</td>
      <td>${e.host_profile || ""}</td>
      <td>${e.tier || ""}</td>
      <td>${e.total_tokens ?? ""}</td>
      <td>${e.gpu_seconds != null ? Number(e.gpu_seconds).toFixed(1) : ""}</td>
      <td>${m.condition || ""}</td>
      <td>${m.scene_id || ""}</td>
      <td>${candidate}</td>
      <td>${m.prompting_variant || ""}</td>
    `;
    tbody.appendChild(tr);
  }
}

function metadataFields() {
  const attemptRaw = document.getElementById("attempt").value;
  const candidate = document.getElementById("model_candidate").value;
  const variant = document.getElementById("prompting_variant").value;
  const meta = {
    condition: document.getElementById("condition").value.trim() || null,
    scene_id: document.getElementById("scene_id").value.trim() || null,
    attempt: attemptRaw === "" ? null : Number(attemptRaw),
    prompting_variant: variant || null,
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

async function loadComparePromptSets() {
  const data = await fetchJson("/api/comparison/prompt-sets");
  const sel = document.getElementById("compare-prompt-set");
  sel.innerHTML = "";
  for (const s of data.sets || []) {
    const opt = document.createElement("option");
    opt.value = s.id;
    opt.textContent = `${s.label} (${s.runs_per_candidate} run(s)/candidate)`;
    if (s.id === data.default_set_id) opt.selected = true;
    sel.appendChild(opt);
  }
}

async function loadCompareExecutionHint() {
  const profile = document.getElementById("compare-profile")?.value;
  const el = document.getElementById("compare-parallel-hint");
  if (!profile || !el) return;
  try {
    const data = await fetchJson(`/api/comparison/execution?profile=${encodeURIComponent(profile)}`);
    const ex = data.execution || {};
    const n = ex.comparison_parallelism || 1;
    const inst = ex.comfy_instances || [];
    const labels = inst
      .map((i) => `${(i.candidates || []).join("/") || "?"} @ ${i.url}`)
      .join("; ");
    el.textContent = labels
      ? `Parallel Compare: up to ${n} concurrent job(s). Pool: ${labels}`
      : `Parallel Compare: sequential (single COMFYUI_URL).`;
  } catch (err) {
    el.textContent = `Parallelism config unavailable: ${err}`;
  }
}

async function loadSegmentCandidates() {
  const profile = document.getElementById("compare-profile")?.value;
  const sel = document.getElementById("segment-candidate");
  if (!profile || !sel) return;
  const data = await fetchJson(`/api/candidates?profile=${encodeURIComponent(profile)}`);
  sel.innerHTML = "";
  for (const c of data.candidates || []) {
    const opt = document.createElement("option");
    opt.value = c.id;
    opt.textContent = `${c.label} (~${c.vram_hint_gb} GB)`;
    if (c.id === "wan22_14b") opt.selected = true;
    sel.appendChild(opt);
  }
}

async function loadCompareCandidates() {
  const profile = document.getElementById("compare-profile").value;
  const data = await fetchJson(`/api/candidates?profile=${encodeURIComponent(profile)}`);
  const box = document.getElementById("compare-candidates");
  box.innerHTML = "";
  if (!(data.candidates || []).length) {
    box.textContent = "No candidates for this profile.";
    await loadSegmentCandidates();
    await loadCompareExecutionHint();
    return;
  }
  for (const c of data.candidates) {
    const label = document.createElement("label");
    const cb = document.createElement("input");
    cb.type = "checkbox";
    cb.name = "compare_candidate";
    cb.value = c.id;
    if (c.id === "wan22" || c.id === "wan21") cb.checked = true;
    label.appendChild(cb);
    label.appendChild(document.createTextNode(`${c.label} (~${c.vram_hint_gb} GB)`));
    box.appendChild(label);
  }
  await loadSegmentCandidates();
  await loadCompareExecutionHint();
}

let compareRubricDimensions = [];

async function fillCompareRubricForm(row) {
  document.getElementById("compare-rubric-event-id").value = row.event_id || "";
  document.getElementById("compare-rubric-scene-id").value = row.scene_id || row.prompt_id || "";
  document.getElementById("compare-rubric-out").textContent = "";
  clearCompareRubricScoreInputs();
  await refreshCompareSubmittedReviewers();
  const reviewer = String(document.getElementById("compare-rubric-reviewer").value || "").trim();
  if (reviewer) {
    document.getElementById("btn-compare-rubric-retrieve").click();
  }
}

function clearCompareRubricScoreInputs() {
  for (const input of document.querySelectorAll(".compare-rubric-score-input")) {
    input.value = "";
  }
}

function renderCompareRubricReference(data) {
  const scaleEl = document.getElementById("compare-rubric-scale");
  const listEl = document.getElementById("compare-rubric-dimensions");
  const grid = document.getElementById("compare-rubric-score-grid");
  if (!grid || !scaleEl || !listEl) return;
  compareRubricDimensions = data.dimensions || [];
  const scale = data.scale || {};
  scaleEl.textContent =
    scale.label ||
    `Score each dimension from ${scale.min ?? 1} to ${scale.max ?? 5}.`;
  listEl.innerHTML = "";
  grid.innerHTML = "";
  for (const d of compareRubricDimensions) {
    const li = document.createElement("li");
    const desc = d.description ? ` — ${d.description}` : "";
    li.textContent = `${d.label || d.id} (${d.id})${desc}`;
    listEl.appendChild(li);
    const label = document.createElement("label");
    label.textContent = d.label || d.id;
    const input = document.createElement("input");
    input.type = "number";
    input.min = String(scale.min ?? 1);
    input.max = String(scale.max ?? 5);
    input.step = "0.1";
    input.required = true;
    input.dataset.dimension = d.id;
    input.className = "compare-rubric-score-input";
    label.appendChild(input);
    grid.appendChild(label);
  }
}

async function loadCompareRubricConfig() {
  const data = await fetchJson("/api/rubric/config");
  renderCompareRubricReference(data);
}

async function refreshCompareSubmittedReviewers() {
  const el = document.getElementById("compare-rubric-submitted");
  const eventId = String(document.getElementById("compare-rubric-event-id")?.value || "").trim();
  if (!el) return;
  if (!eventId) {
    el.textContent = "Submitted reviews: —";
    return;
  }
  try {
    const data = await fetchJson(
      `/api/rubric/reviewers?comparison_event_id=${encodeURIComponent(eventId)}`,
    );
    const names = data.reviewers || [];
    el.textContent = names.length
      ? `Submitted reviews: ${names.join(", ")}`
      : "Submitted reviews: (none yet)";
  } catch (err) {
    el.textContent = `Submitted reviews: (could not load — ${err})`;
  }
}

async function loadCompareResults() {
  const data = await fetchJson("/api/comparison/results");
  const tbody = document.getElementById("compare-results-body");
  tbody.innerHTML = "";
  for (const row of data.rows || []) {
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td>${row.recorded_at || ""}</td>
      <td>${row.candidate_id || ""}</td>
      <td>${row.prompting_variant || ""}</td>
      <td>${row.prompt_id || ""}</td>
      <td>${row.seed ?? ""}</td>
      <td>${row.wall_seconds != null ? Number(row.wall_seconds).toFixed(1) : ""}</td>
      <td>${row.vram_peak_mb != null ? Math.round(Number(row.vram_peak_mb)) : ""}</td>
      <td>${row.clip_length_s != null ? Number(row.clip_length_s).toFixed(2) : ""}</td>
      <td>${row.resolution || ""}</td>
      <td>${row.outcome || ""}</td>
      <td>${row.mean_rubric != null ? row.mean_rubric : ""}</td>
      <td><button type="button" class="btn-score-clip">Score</button></td>
    `;
    tr.querySelector(".btn-score-clip").addEventListener("click", () => {
      fillCompareRubricForm(row).catch(console.error);
    });
    tbody.appendChild(tr);
  }
}

async function loadCompareTab() {
  const mainProfile = document.getElementById("profile");
  const compareProfile = document.getElementById("compare-profile");
  if (compareProfile.options.length === 0) {
    const data = await fetchJson("/api/profiles");
    compareProfile.innerHTML = "";
    for (const p of data.profiles) {
      const opt = document.createElement("option");
      opt.value = p.id;
      opt.textContent = p.label;
      compareProfile.appendChild(opt);
    }
    compareProfile.addEventListener("change", () => {
      loadCompareCandidates().catch(console.error);
      loadCompareExecutionHint().catch(console.error);
    });
  }
  if (mainProfile && mainProfile.value) {
    compareProfile.value = mainProfile.value;
  }
  await Promise.all([
    loadComparePromptSets(),
    loadCompareCandidates(),
    loadCompareResults(),
    loadCompareRubricConfig(),
  ]);
}

function selectedCompareCandidates() {
  return [...document.querySelectorAll('input[name="compare_candidate"]:checked')].map((el) => el.value);
}

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

async function pollJobUntilDone(jobId, onProgress) {
  for (;;) {
    const job = await fetchJson(`/api/jobs/${encodeURIComponent(jobId)}`);
    if (onProgress) onProgress(job);
    if (job.status === "completed" || job.status === "failed") {
      return job;
    }
    await sleep(2000);
  }
}

document.getElementById("btn-comparison-run").addEventListener("click", async () => {
  const out = document.getElementById("compare-run-out");
  const candidateIds = selectedCompareCandidates();
  if (!candidateIds.length) {
    out.textContent = "Select at least one candidate.";
    return;
  }
  out.textContent = "Starting comparison job (ComfyUI must be up)…";
  try {
    const data = await fetchJson("/api/comparison/run", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        profile: document.getElementById("compare-profile").value,
        candidate_ids: candidateIds,
        prompt_set_id: document.getElementById("compare-prompt-set").value || null,
        prompting_variant: document.getElementById("compare-prompting-variant").value || null,
        async_job: true,
      }),
    });
    let finalPayload = data;
    if (data.status === "running" && data.job_id) {
      const job = await pollJobUntilDone(data.job_id, (j) => {
        const prog = j.progress;
        if (prog && prog.total) {
          out.textContent = `Job ${data.job_id}: run ${prog.current}/${prog.total} (${j.status})…`;
        } else {
          out.textContent = `Job ${data.job_id}: ${j.status}…`;
        }
      });
      finalPayload = { job_id: data.job_id, status: job.status, summary: job.result, error: job.error };
    }
    out.textContent = JSON.stringify(finalPayload, null, 2);
    await Promise.all([loadCompareResults(), loadLedger()]);
  } catch (err) {
    out.textContent = String(err);
  }
});

document.getElementById("btn-comparison-refresh").addEventListener("click", () => {
  loadCompareResults().catch(console.error);
});

document.getElementById("btn-comparison-export").addEventListener("click", () => {
  window.location.href = "/api/comparison/export.csv";
});

document.getElementById("btn-comparison-queue-run").addEventListener("click", async () => {
  const out = document.getElementById("compare-run-out");
  const banner = document.getElementById("compare-queue-banner");
  const candidateIds = selectedCompareCandidates();
  const raw = String(document.getElementById("compare-queue-prompts")?.value || "");
  const prompts = raw
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean);
  if (!candidateIds.length) {
    out.textContent = "Select at least one candidate.";
    return;
  }
  if (!prompts.length) {
    out.textContent = "Enter at least one prompt line.";
    return;
  }
  if (banner) banner.hidden = false;
  out.textContent = "Starting prompt queue (ComfyUI must be up)…";
  try {
    const data = await fetchJson("/api/comparison/queue-run", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        profile: document.getElementById("compare-profile").value,
        candidate_ids: candidateIds,
        prompts,
        iterations: Number(document.getElementById("compare-queue-iterations")?.value || 1),
        base_seed: Number(document.getElementById("compare-queue-base-seed")?.value || 101),
        prompting_variant: document.getElementById("compare-prompting-variant").value || null,
        async_job: true,
      }),
    });
    let finalPayload = data;
    if (data.status === "running" && data.job_id) {
      const job = await pollJobUntilDone(data.job_id, (j) => {
        const prog = j.progress;
        if (prog && prog.total) {
          out.textContent = `Queue ${data.job_id}: run ${prog.current}/${prog.total} (${j.status})…`;
        } else {
          out.textContent = `Queue ${data.job_id}: ${j.status}…`;
        }
      });
      finalPayload = { job_id: data.job_id, status: job.status, summary: job.result, error: job.error };
    }
    out.textContent = JSON.stringify(finalPayload, null, 2);
    await Promise.all([loadCompareResults(), loadLedger()]);
  } catch (err) {
    out.textContent = String(err);
  } finally {
    if (banner) banner.hidden = true;
  }
});

document.getElementById("btn-segment-run")?.addEventListener("click", async () => {
  const out = document.getElementById("segment-run-out");
  const profile = document.getElementById("compare-profile")?.value;
  const candidateId = document.getElementById("segment-candidate")?.value;
  const basePrompt = String(document.getElementById("segment-base-prompt")?.value || "").trim();
  const extraRaw = String(document.getElementById("segment-extra-prompts")?.value || "");
  const extraLines = extraRaw
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean);
  if (!basePrompt && !extraLines.length) {
    out.textContent = "Enter a base prompt or per-segment prompts.";
    return;
  }
  out.textContent = "Starting segment batch…";
  try {
    const body = {
      profile,
      candidate_id: candidateId,
      base_prompt: basePrompt || extraLines[0],
      execution_mode: document.getElementById("segment-execution-mode")?.value || "concurrent",
      segment_duration_s: Number(document.getElementById("segment-duration-s")?.value || 4),
      target_duration_s: Number(document.getElementById("segment-target-s")?.value || 60),
      seed: Number(document.getElementById("segment-base-seed")?.value || 101),
      stitch: true,
      async_job: true,
    };
    if (extraLines.length) body.segment_prompts = extraLines;
    const data = await fetchJson("/api/film/segment-run", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    let finalPayload = data;
    if (data.status === "running" && data.job_id) {
      const job = await pollJobUntilDone(data.job_id, (j) => {
        out.textContent = `Segment job ${data.job_id}: ${j.status}…`;
      });
      finalPayload = { job_id: data.job_id, status: job.status, summary: job.result, error: job.error };
    }
    out.textContent = JSON.stringify(finalPayload, null, 2);
  } catch (err) {
    out.textContent = String(err);
  }
});

document.getElementById("compare-rubric-event-id")?.addEventListener("change", () => {
  refreshCompareSubmittedReviewers().catch(console.error);
});

document.getElementById("btn-compare-rubric-retrieve").addEventListener("click", async () => {
  const out = document.getElementById("compare-rubric-out");
  const eventId = String(document.getElementById("compare-rubric-event-id").value || "").trim();
  const reviewer = String(document.getElementById("compare-rubric-reviewer").value || "").trim();
  if (!eventId || !reviewer) {
    out.textContent = "Enter comparison event id and reviewer name.";
    return;
  }
  out.textContent = "Loading…";
  try {
    const data = await fetchJson(
      `/api/rubric/for-reviewer?comparison_event_id=${encodeURIComponent(eventId)}&reviewer_name=${encodeURIComponent(reviewer)}`,
    );
    if (!data.found) {
      out.textContent = "No saved scores for this reviewer on this clip.";
      clearCompareRubricScoreInputs();
      return;
    }
    for (const input of document.querySelectorAll(".compare-rubric-score-input")) {
      const dim = input.dataset.dimension;
      if (dim && data.scores[dim] != null) {
        input.value = String(data.scores[dim]);
      }
    }
    out.textContent = "Loaded saved scores — edit and Save all to overwrite.";
  } catch (err) {
    out.textContent = String(err);
  }
});

document.getElementById("btn-compare-rubric-delete").addEventListener("click", async () => {
  const out = document.getElementById("compare-rubric-out");
  const eventId = String(document.getElementById("compare-rubric-event-id").value || "").trim();
  const reviewer = String(document.getElementById("compare-rubric-reviewer").value || "").trim();
  if (!eventId || !reviewer) {
    out.textContent = "Enter comparison event id and reviewer name.";
    return;
  }
  if (!window.confirm(`Delete all rubric rows for ${reviewer} on this clip?`)) {
    return;
  }
  out.textContent = "Deleting…";
  try {
    const data = await fetchJson(
      `/api/rubric/for-reviewer?comparison_event_id=${encodeURIComponent(eventId)}&reviewer_name=${encodeURIComponent(reviewer)}`,
      { method: "DELETE" },
    );
    clearCompareRubricScoreInputs();
    out.textContent = JSON.stringify(data, null, 2);
    await Promise.all([loadCompareResults(), refreshCompareSubmittedReviewers()]);
  } catch (err) {
    out.textContent = String(err);
  }
});

document.getElementById("compare-rubric-form").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const out = document.getElementById("compare-rubric-out");
  const fd = new FormData(ev.target);
  const scores = {};
  for (const input of document.querySelectorAll(".compare-rubric-score-input")) {
    const dim = input.dataset.dimension;
    if (!dim) continue;
    scores[dim] = Number(input.value);
  }
  const body = {
    scene_id: fd.get("scene_id"),
    comparison_event_id: fd.get("comparison_event_id"),
    reviewer_name: String(fd.get("reviewer_name") || "").trim(),
    scores,
    condition: "comparison",
    upsert: true,
  };
  out.textContent = "Saving…";
  try {
    const data = await fetchJson("/api/rubric/batch", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    out.textContent = JSON.stringify(data, null, 2);
    await Promise.all([loadCompareResults(), refreshCompareSubmittedReviewers()]);
  } catch (err) {
    out.textContent = String(err);
  }
});

async function filmRunStep(url, asyncJob = true) {
  const out = document.getElementById("film-status-out");
  const data = await fetchJson(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ async_job: asyncJob }),
  });
  if (data.status === "running" && data.job_id) {
    out.textContent = `Job ${data.job_id} (${data.step || "run"})…`;
    const job = await pollJobUntilDone(data.job_id, (j) => {
      out.textContent = `Job ${data.job_id}: ${j.status}…`;
    });
    if (job.status === "failed") {
      throw new Error(job.error || "Job failed");
    }
    return job.result || job;
  }
  return data.result || data;
}

async function loadFilmTab() {
  const filmProfile = document.getElementById("film-profile");
  if (filmProfile.options.length === 0) {
    const data = await fetchJson("/api/profiles");
    filmProfile.innerHTML = "";
    for (const p of data.profiles) {
      const opt = document.createElement("option");
      opt.value = p.id;
      opt.textContent = p.label;
      if (p.id === data.default_profile) opt.selected = true;
      filmProfile.appendChild(opt);
    }
    filmProfile.addEventListener("change", loadFilmTiers);
    await loadFilmTiers();
  }
  if (activeFilmProjectId) {
    await refreshFilmProject();
  }
}

async function loadFilmTiers() {
  const profile = document.getElementById("film-profile").value;
  const data = await fetchJson(`/api/models?profile=${encodeURIComponent(profile)}`);
  const sel = document.getElementById("film-tier");
  sel.innerHTML = "";
  for (const t of data.tiers) {
    const opt = document.createElement("option");
    opt.value = t.id;
    opt.textContent = t.label;
    sel.appendChild(opt);
  }
}

function renderFilmScenes(project) {
  const box = document.getElementById("film-scenes");
  box.innerHTML = "";
  for (const scene of project.scenes || []) {
    const div = document.createElement("div");
    div.className = "scene-card";
    div.innerHTML = `<strong>${scene.scene_id}</strong> — ${scene.title || ""} 
      <span class="tag">${scene.status}</span> try ${scene.attempt}`;
    const actions = document.createElement("div");
    actions.className = "actions";
    for (const [label, decision] of [
      ["Generate", "generate"],
      ["Evaluate", "evaluate"],
      ["Accept", "accept"],
      ["Retry", "retry"],
      ["Flag", "flag"],
    ]) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.textContent = label;
      btn.addEventListener("click", () => filmSceneAction(scene.scene_id, decision));
      actions.appendChild(btn);
    }
    div.appendChild(actions);
    if (scene.last_error) {
      const err = document.createElement("pre");
      err.textContent = scene.last_error;
      div.appendChild(err);
    }
    box.appendChild(div);
  }
}

async function refreshFilmProject() {
  if (!activeFilmProjectId) return;
  const data = await fetchJson(`/api/film/projects/${encodeURIComponent(activeFilmProjectId)}`);
  const project = data.project;
  document.getElementById("film-status-out").textContent = JSON.stringify(
    {
      project_id: project.project_id,
      status: project.status,
      plan_approved: project.plan_approved,
      scenes: project.scenes?.length,
    },
    null,
    2,
  );
  document.getElementById("film-bible-logline").value = project.story_bible?.logline || "";
  document.getElementById("film-bible-style").value = project.story_bible?.visual_style || "";
  renderFilmScenes(project);
}

async function filmSceneAction(sceneId, action) {
  const out = document.getElementById("film-status-out");
  if (!activeFilmProjectId) {
    out.textContent = "Create a project first.";
    return;
  }
  try {
    if (action === "generate") {
      await filmRunStep(
        `/api/film/projects/${encodeURIComponent(activeFilmProjectId)}/scenes/${encodeURIComponent(sceneId)}/generate`,
      );
    } else if (action === "evaluate") {
      await filmRunStep(
        `/api/film/projects/${encodeURIComponent(activeFilmProjectId)}/scenes/${encodeURIComponent(sceneId)}/evaluate`,
      );
    } else {
      await fetchJson(
        `/api/film/projects/${encodeURIComponent(activeFilmProjectId)}/scenes/${encodeURIComponent(sceneId)}/decision`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ decision: action }),
        },
      );
    }
    await refreshFilmProject();
  } catch (err) {
    out.textContent = String(err);
  }
}

document.getElementById("btn-film-create").addEventListener("click", async () => {
  const out = document.getElementById("film-status-out");
  try {
    const data = await fetchJson("/api/film/projects", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        title: document.getElementById("film-title").value || "Untitled",
        concept: document.getElementById("film-concept").value,
        profile: document.getElementById("film-profile").value,
        tier: document.getElementById("film-tier").value,
        condition: document.getElementById("film-condition").value,
        prompting_variant: document.getElementById("film-prompting-variant").value || null,
      }),
    });
    activeFilmProjectId = data.project.project_id;
    out.textContent = `Created ${activeFilmProjectId}`;
    await refreshFilmProject();
  } catch (err) {
    out.textContent = String(err);
  }
});

document.getElementById("btn-film-plan").addEventListener("click", async () => {
  const out = document.getElementById("film-status-out");
  if (!activeFilmProjectId) {
    out.textContent = "Create a project first.";
    return;
  }
  try {
    await filmRunStep(`/api/film/projects/${encodeURIComponent(activeFilmProjectId)}/plan`);
    await refreshFilmProject();
  } catch (err) {
    out.textContent = String(err);
  }
});

document.getElementById("btn-film-approve").addEventListener("click", async () => {
  const out = document.getElementById("film-status-out");
  if (!activeFilmProjectId) return;
  try {
    await fetchJson(`/api/film/projects/${encodeURIComponent(activeFilmProjectId)}/approve-plan`, {
      method: "POST",
    });
    await refreshFilmProject();
  } catch (err) {
    out.textContent = String(err);
  }
});

document.getElementById("btn-film-bible-save").addEventListener("click", async () => {
  if (!activeFilmProjectId) return;
  await fetchJson(`/api/film/projects/${encodeURIComponent(activeFilmProjectId)}/story-bible`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      logline: document.getElementById("film-bible-logline").value,
      visual_style: document.getElementById("film-bible-style").value,
    }),
  });
});

document.getElementById("btn-film-refresh").addEventListener("click", () => {
  refreshFilmProject().catch(console.error);
});

document.getElementById("human-effort-form")?.addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const out = document.getElementById("human-effort-out");
  const fd = new FormData(ev.target);
  try {
    const data = await fetchJson("/api/human-effort", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        scene_id: fd.get("scene_id"),
        effort_minutes: Number(fd.get("effort_minutes")),
        task: fd.get("task"),
        condition: fd.get("condition") || null,
        notes: fd.get("notes") || null,
      }),
    });
    out.textContent = JSON.stringify(data, null, 2);
    await loadLedger();
  } catch (err) {
    out.textContent = String(err);
  }
});

document.getElementById("btn-smoke").addEventListener("click", () => {
  document.getElementById("condition").value = "direct";
}, { capture: true });

document.getElementById("btn-agent").addEventListener("click", () => {
  document.getElementById("condition").value = "agentic";
}, { capture: true });

loadProfiles()
  .then(() => Promise.all([loadHealth(), fillPromptingVariantSelects()]))
  .catch(console.error);
