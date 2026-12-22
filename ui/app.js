const $ = (id) => document.getElementById(id);
const TOKEN = document.querySelector('meta[name="aavanam-token"]')?.content || "";

let stagedCache = [];
let selectedId = null;

async function apiFetch(url, options = {}) {
  const headers = { ...(options.headers || {}), "X-Aavanam-Token": TOKEN };
  return fetch(url, { ...options, headers });
}

function showBanner(msg) {
  const el = $("statusBanner");
  el.textContent = msg;
  el.classList.remove("hidden");
}

function updateStats(stats) {
  if (!stats) return;
  $("statTotal").textContent = stats.total_files ?? 0;
  $("statDups").textContent = stats.duplicates ?? 0;
  $("statPending").textContent = stats.pending_actions ?? 0;
  $("statBatches").textContent = stats.active_batches ?? 0;
}

function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function renderStaged(items) {
  stagedCache = items || [];
  const lowOnly = $("lowConfOnly").checked;
  const filtered = lowOnly
    ? stagedCache.filter((r) => r.confidence != null && r.confidence < 0.7)
    : stagedCache;

  const tbody = $("reviewBody");
  if (!filtered.length) {
    tbody.innerHTML = '<tr><td colspan="6" class="empty">No matching pending actions.</td></tr>';
    return;
  }
  tbody.innerHTML = filtered.map((row) => {
    const conf = row.confidence != null ? `${Math.round(row.confidence * 100)}%` : "—";
    const dateVal = row.document_date || (row.captured_at ? row.captured_at.slice(0, 10) : "—");
    const sel = row.id === selectedId ? "selected" : "";
    return `<tr data-id="${row.id}" class="${sel}">
      <td>${escapeHtml(row.source_path)}</td>
      <td>${escapeHtml(row.dest_path)}</td>
      <td>${escapeHtml(row.category || (row.file_type === "media" ? "Media" : "—"))}</td>
      <td>${escapeHtml(row.provider || "—")}</td>
      <td>${escapeHtml(dateVal)}</td>
      <td>${conf}</td>
    </tr>`;
  }).join("");

  tbody.querySelectorAll("tr[data-id]").forEach((tr) => {
    tr.addEventListener("click", () => selectRow(Number(tr.dataset.id)));
  });
}

function selectRow(id) {
  selectedId = id;
  renderStaged(stagedCache);
  const item = stagedCache.find((r) => r.id === id);
  if (!item) return;
  $("previewMeta").textContent = `${item.source_path} → ${item.dest_path}`;
  const img = $("previewImg");
  if (/\.(jpg|jpeg|png|webp|gif)$/i.test(item.source_path)) {
    img.src = `/api/preview?path=${encodeURIComponent(item.source_path)}&token=${encodeURIComponent(TOKEN)}`;
    img.classList.remove("hidden");
  } else {
    img.classList.add("hidden");
  }
}

async function loadTimelineAndGrid() {
  const res = await apiFetch("/api/timeline");
  const data = await res.json();
  const items = data.items || [];
  $("timelineList").innerHTML = items.length
    ? items.map((it) => `<div class="timeline-item">
        <div><strong>${escapeHtml(it.name)}</strong><div class="muted">${escapeHtml(it.category || it.location || it.file_type)}</div></div>
        <span class="muted">${escapeHtml((it.sort_date || "").slice(0, 10) || "Undated")}</span>
      </div>`).join("")
    : '<p class="muted">No indexed items yet.</p>';

  const media = items.filter((it) => it.file_type === "media");
  $("mediaGrid").innerHTML = media.length
    ? media.map((m) => `<div class="media-card">
        <strong>${escapeHtml(m.name)}</strong>
        <div class="muted">${escapeHtml(m.location || "Unsorted")}</div>
      </div>`).join("")
    : '<p class="muted">No media items indexed yet.</p>';
}

document.querySelectorAll(".tab").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".tab, .tab-panel").forEach((el) => el.classList.remove("active"));
    btn.classList.add("active");
    $(`tab-${btn.dataset.tab}`).classList.add("active");
    if (btn.dataset.tab === "timeline" || btn.dataset.tab === "grid") loadTimelineAndGrid();
  });
});

$("themeToggleBtn").addEventListener("click", () => {
  const root = document.documentElement;
  const next = root.getAttribute("data-theme") === "dark" ? "light" : "dark";
  root.setAttribute("data-theme", next);
  $("themeToggleBtn").textContent = next === "dark" ? "Light Mode" : "Dark Mode";
});

$("lowConfOnly").addEventListener("change", () => renderStaged(stagedCache));

document.addEventListener("keydown", async (e) => {
  if (!selectedId || ["INPUT", "SELECT", "TEXTAREA"].includes(document.activeElement?.tagName)) return;
  const key = e.key.toLowerCase();
  if (key === "a") {
    await apiFetch(`/api/staged/${selectedId}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ status: "APPROVED" }) });
    showBanner(`Approved action #${selectedId}`);
  } else if (key === "s") {
    await apiFetch(`/api/staged/${selectedId}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ status: "SKIPPED" }) });
    renderStaged(stagedCache.filter((r) => r.id !== selectedId));
  } else if (key === "e") {
    const item = stagedCache.find((r) => r.id === selectedId);
    const updated = prompt("Edit destination path:", item?.dest_path || "");
    if (updated) {
      await apiFetch(`/api/staged/${selectedId}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ dest_path: updated }) });
      if (item) item.dest_path = updated;
      renderStaged(stagedCache);
    }
  }
});

$("scanPlanBtn").addEventListener("click", async () => {
  const path = $("folderPath").value.trim();
  if (!path) return showBanner("Please enter a folder path.");
  showBanner("Scanning and planning (dry run)...");
  const res = await apiFetch("/api/scan-plan", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      path,
      use_ollama: $("useOllama").checked,
      schema_style: $("schemaSelect").value,
      cluster_events: $("clusterEvents").checked,
    }),
  });
  const data = await res.json();
  if (!res.ok) return showBanner(`Error: ${data.detail || "Scan failed"}`);
  updateStats(data.stats);
  renderStaged(data.staged);
  showBanner(`Scanned ${data.scanned_count} files and staged ${data.staged.length} actions.`);
});

async function runUndo() {
  const res = await apiFetch("/api/undo", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({}) });
  const data = await res.json();
  updateStats(data.stats);
  $("undoToast").classList.add("hidden");
  showBanner(data.batch_id ? `Undid batch ${data.batch_id}: restored ${data.restored_count} files.` : "No active batch to undo.");
}

$("approveApplyBtn").addEventListener("click", async () => {
  const res = await apiFetch("/api/apply", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ dry_run: false }) });
  const data = await res.json();
  updateStats(data.stats);
  renderStaged([]);
  $("toastMsg").textContent = `Applied ${data.applied_count} moves.`;
  $("undoToast").classList.remove("hidden");
});

$("undoBtn").addEventListener("click", runUndo);
$("toastUndoBtn").addEventListener("click", runUndo);

$("searchBtn").addEventListener("click", async () => {
  const q = $("searchInput").value.trim();
  const res = await apiFetch(`/api/search?q=${encodeURIComponent(q)}`);
  const data = await res.json();
  const tbody = $("searchBody");
  tbody.innerHTML = (data.results || []).length
    ? data.results.map((r) => `<tr>
        <td>${escapeHtml(r.file_type)}</td><td>${escapeHtml(r.name)}</td><td>${escapeHtml(r.path)}</td>
        <td>${escapeHtml(r.category || "—")}</td><td>${escapeHtml(r.provider || "—")}</td>
        <td>${escapeHtml(r.document_date || r.location || "—")}</td>
      </tr>`).join("")
    : '<tr><td colspan="6" class="empty">No matching files found.</td></tr>';
});

$("openWizardBtn").addEventListener("click", async () => {
  $("wizardModal").classList.remove("hidden");
  const tools = await (await apiFetch("/api/tools")).json();
  $("wizTools").innerHTML = [
    `ExifTool: ${tools.exiftool ? "Detected" : "Not installed (using Pillow fallback)"}`,
    `Tesseract OCR: ${tools.tesseract ? "Detected" : "Not installed (OCR disabled)"}`,
    `Ollama: ${tools.ollama ? "Detected" : "Not installed (using YAML rules)"}`,
  ].map((t) => `<li>${t}</li>`).join("");
});

$("wizCloseBtn").addEventListener("click", () => $("wizardModal").classList.add("hidden"));
$("wizSaveBtn").addEventListener("click", async () => {
  const folder = $("wizFolder").value.trim();
  const schema = $("wizSchema").value;
  if (folder) $("folderPath").value = folder;
  $("schemaSelect").value = schema;
  await apiFetch("/api/settings", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ naming_schema: schema, watched_folders: folder ? [folder] : [], onboarding_complete: true }),
  });
  $("wizardModal").classList.add("hidden");
});

const dropZone = $("dropZone");
dropZone.addEventListener("dragover", (e) => { e.preventDefault(); dropZone.classList.add("drag-over"); });
dropZone.addEventListener("dragleave", () => dropZone.classList.remove("drag-over"));
dropZone.addEventListener("drop", (e) => {
  e.preventDefault();
  dropZone.classList.remove("drag-over");
  const dropped = e.dataTransfer?.files?.[0]?.path || e.dataTransfer?.getData("text/plain");
  if (dropped) $("folderPath").value = dropped;
});

(async function init() {
  const status = await (await apiFetch("/api/status")).json();
  if (status.default_root && !$("folderPath").value) $("folderPath").value = status.default_root;
  updateStats(status);
  const stagedData = await (await apiFetch("/api/staged")).json();
  renderStaged(stagedData.staged);
})();
