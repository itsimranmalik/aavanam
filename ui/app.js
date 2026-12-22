const $ = (id) => document.getElementById(id);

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

function renderStaged(items) {
  const tbody = $("reviewBody");
  if (!items || items.length === 0) {
    tbody.innerHTML = '<tr><td colspan="7" class="empty">No pending actions.</td></tr>';
    return;
  }
  tbody.innerHTML = items.map((row) => {
    const conf = row.confidence != null ? `${Math.round(row.confidence * 100)}%` : "—";
    const dateVal = row.document_date || (row.captured_at ? row.captured_at.slice(0, 10) : "—");
    return `<tr>
      <td>${escapeHtml(row.source_path)}</td>
      <td>${escapeHtml(row.dest_path)}</td>
      <td>${escapeHtml(row.category || (row.file_type === "media" ? "Media" : "—"))}</td>
      <td>${escapeHtml(row.provider || "—")}</td>
      <td>${escapeHtml(dateVal)}</td>
      <td>${escapeHtml(row.location || "—")}</td>
      <td>${conf}</td>
    </tr>`;
  }).join("");
}

function renderSearch(results) {
  const tbody = $("searchBody");
  if (!results || results.length === 0) {
    tbody.innerHTML = '<tr><td colspan="6" class="empty">No matching files found.</td></tr>';
    return;
  }
  tbody.innerHTML = results.map((row) => {
    const dateOrLoc = row.document_date || row.location || (row.captured_at ? row.captured_at.slice(0, 10) : "—");
    return `<tr>
      <td>${escapeHtml(row.file_type)}</td>
      <td>${escapeHtml(row.name)}</td>
      <td>${escapeHtml(row.path)}</td>
      <td>${escapeHtml(row.category || "—")}</td>
      <td>${escapeHtml(row.provider || "—")}</td>
      <td>${escapeHtml(dateOrLoc)}</td>
    </tr>`;
  }).join("");
}

function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

async function loadInitial() {
  const res = await fetch("/api/status");
  const status = await res.json();
  if (status.default_root && !$("folderPath").value) {
    $("folderPath").value = status.default_root;
  }
  updateStats(status);
  const stagedRes = await fetch("/api/staged");
  const stagedData = await stagedRes.json();
  renderStaged(stagedData.staged);
}

$("scanPlanBtn").addEventListener("click", async () => {
  const path = $("folderPath").value.trim();
  if (!path) return showBanner("Please enter a folder path.");
  showBanner("Scanning and planning (dry run)...");
  const res = await fetch("/api/scan-plan", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ path, use_ollama: $("useOllama").checked }),
  });
  const data = await res.json();
  if (!res.ok) return showBanner(`Error: ${data.detail || "Scan failed"}`);
  updateStats(data.stats);
  renderStaged(data.staged);
  showBanner(`Scanned ${data.scanned_count} files and staged ${data.staged.length} actions (no files moved yet).`);
});

$("approveApplyBtn").addEventListener("click", async () => {
  showBanner("Applying staged moves...");
  const res = await fetch("/api/apply", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ dry_run: false }),
  });
  const data = await res.json();
  updateStats(data.stats);
  renderStaged([]);
  showBanner(`Applied ${data.applied_count} moves (batch: ${data.batch_id || "none"}).`);
});

$("undoBtn").addEventListener("click", async () => {
  showBanner("Undoing last batch...");
  const res = await fetch("/api/undo", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({}),
  });
  const data = await res.json();
  updateStats(data.stats);
  showBanner(data.batch_id ? `Undid batch ${data.batch_id}: restored ${data.restored_count} files.` : "No active batch to undo.");
});

$("searchBtn").addEventListener("click", async () => {
  const q = $("searchInput").value.trim();
  const res = await fetch(`/api/search?q=${encodeURIComponent(q)}`);
  const data = await res.json();
  renderSearch(data.results);
});

loadInitial();
