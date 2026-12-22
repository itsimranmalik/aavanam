\# Project: Aavanam (ஆவணம்) — v2.0.0

> Major release transitioning \*\*Aavanam\*\* from a local-first Python CLI/Web utility into a \*\*native cross-platform desktop application\*\* (Windows, macOS, Linux) with intelligent media clustering, zero-setup local AI, and hardened privacy/security.



\## 1. Prerequisites \& Compatibility

\- Built directly on top of the existing `v1.0.0` repository (`engine/`, `tests/`, `pyproject.toml`).

\- Preserve backward compatibility with the existing `aavanam` CLI commands (`scan`, `plan`, `apply`, `undo`, `search`, `ui`, `serve`) and existing SQLite schema (use automatic schema migrations on startup).

\- Keep all existing `v1.0.0` tests passing alongside new `v2.0.0` tests.

\- Ensure UTF-8 stdout/stderr reconfiguration on Windows (`sys.stdout.reconfigure(encoding="utf-8", errors="replace")`) so Tamil characters (`ஆவணம்`) never trigger `cp1252` `UnicodeEncodeError`.



\## 2. v2.0.0 Feature Scope



\### A. Native Desktop Shell \& UX (`src-tauri/` + `src/`)

\- Wrap the Python engine as a Tauri sidecar binary (using PyInstaller/Nuitka configuration + fallback to local Python venv in dev mode) communicating over `127.0.0.1` JSON API with per-session auth token.

\- \*\*Guided 3-Step Onboarding Wizard:\*\* First-run flow to (1) choose folders to watch/organise, (2) pick naming schema (`Standard`, `Flat`, `Compact`), and (3) auto-detect optional tools (`ExifTool`, `Tesseract`, `Ollama`).

\- \*\*System Tray \& Status Popover:\*\* Show background watcher status, active scan progress, and a quick \*"Review N staged files"\* action.

\- \*\*Split-Pane Preview \& Keyboard Review:\*\* Clicking a row previews the image, video thumbnail, or PDF first page inline; support `A` (approve), `S` (skip), `E` (edit name/category), and a \*\*"Low Confidence Only"\*\* filter.

\- \*\*Interactive Timeline View:\*\* Switch between \*\*Review Queue\*\*, \*\*Media Grid\*\*, and a \*\*Chronological Timeline\*\* mixing family photos, trips, and key financial documents by month/year.

\- \*\*Drag-and-Drop Drop Zone:\*\* Drop messy folders or PDF batches directly into the app window to stage immediately.

\- \*\*Dark/Light Mode \& One-Click Undo Toast:\*\* System-aware theme with a persistent post-apply undo banner.



\### B. Smarter Engine \& Media Intelligence (`engine/`)

\- \*\*Automatic Trip \& Life-Event Clustering (`engine/clustering.py`):\*\* Group photos/videos by time-gap and GPS-distance thresholds into named event folders (e.g., `2026-07\_Cornwall\_Trip`).

\- \*\*Document-Photo / Receipt Detection (`engine/documents.py`):\*\* Detect photos of receipts, parking tickets, whiteboards, and letters inside camera rolls (aspect ratio + OCR text-density heuristics) and route them to `Documents/Finance/Receipts/`.

\- \*\*Live Background Folder Watcher (`engine/watcher.py`):\*\* Use `watchdog` to monitor configured inbox folders (e.g., `Downloads`) and stage new files automatically without moving them.

\- \*\*YAML Country Rule Packs (`rules/`):\*\* Externalize regex/keyword classifiers into community-editable YAML files. Ship defaults: `uk-finance.yaml`, `us-taxes.yaml`, `general-docs.yaml`.

\- \*\*NAS-Safe Transfer Mode:\*\* Support SMB/NFS/network-mounted destinations with retry logic, partial-hash + full-hash verification before deleting source files, and clear locking error handling.

\- \*\*Optional Embedded Local LLM Adapter:\*\* Keep `Ollama` support and add an optional `llama-cpp-python` adapter hook so users can run a small quantized model without installing Ollama.



\### C. Security \& Privacy Hardening

\- \*\*Local API Hardening:\*\* Bind `aavanam serve` strictly to `127.0.0.1` (never `0.0.0.0`). Require a randomly generated per-session bearer/CSRF token on all endpoints.

\- \*\*Path-Traversal Guard:\*\* Restrict all read/preview/move API calls strictly to user-approved root directories (resolve symlinks and reject `..` escapes).

\- \*\*Optional At-Rest DB Encryption:\*\* Support optional passphrase-encrypted SQLite (`sqlcipher3` if installed, graceful warning/fallback if unavailable) with OS keychain integration hook.

\- \*\*Secure Temp File Cleanup:\*\* Process OCR/PDF scratch buffers in memory when possible, or use restricted temp directories cleaned up immediately in `finally` blocks.

\- \*\*Strict Offline Flag:\*\* Add `--strict-offline` to block outbound/non-loopback network calls.



\## 3. Autonomous Execution Plan



\### Phase 1: Environment Check \& Engine Upgrades

1\. Check installed runtimes (`python3`, `node`, `npm`, `cargo`/`rustc`, `gh`, `git`).

2\. Implement SQLite schema migration helper in `engine/db.py` (preserving existing v1.0 tables).

3\. Build `engine/clustering.py`, `engine/watcher.py`, `rules/\*.yaml`, and update `engine/classifier.py`, `engine/documents.py`, and `engine/executor.py` (NAS-safe copy-verify-delete).

4\. Implement local API security hardening (loopback binding, per-session token, path-traversal guard, `--strict-offline`).



\### Phase 2: Desktop UI (`src-tauri/` + `src/` or Enhanced Web UI Fallback)

1\. If `cargo`/`rustc` and `node` are available, scaffold Tauri + React/TypeScript frontend in `src-tauri/` and `src/`. Otherwise, upgrade the local Web UI (`ui/`) with the full v2.0 UX (onboarding wizard, split-pane preview, keyboard shortcuts, timeline view, drag-and-drop, dark mode, undo toast) and include the Tauri config scaffolding ready for CI builds.

2\. Wire all UI actions cleanly to the authenticated local API.



\### Phase 3: Testing \& Self-Healing Fix Loop

1\. Add comprehensive `pytest` tests in `tests/test\_v2.py` covering:

&#x20;  - Trip/event clustering accuracy with synthetic GPS + timestamp sequences

&#x20;  - Document-photo/receipt routing vs regular photo routing

&#x20;  - YAML rule pack loading and custom rule overrides

&#x20;  - Live watcher event staging (no silent moves)

&#x20;  - Security tests: reject unauthorized API requests (missing/bad token), reject `../` path-traversal attempts, reject non-loopback bind defaults

&#x20;  - Schema migration from v1.0 DB to v2.0 DB

2\. Run `pytest -v`. Fix any failing tests and re-run until all pass.



\### Phase 4: CI/CD, Docs \& GitHub Release

1\. Update `.github/workflows/ci.yml` to run `pytest` on `ubuntu-latest`, `windows-latest`, and `macos-latest` with `PYTHONUTF8=1`, plus add dependency audit (`pip-audit`).

2\. Add `.github/workflows/release.yml` for cross-platform build artifacts (PyInstaller sidecar / Tauri installers when tagged `v\*`).

3\. Update `README.md`, `CHANGELOG.md` (add `v2.0.0` section), and bump version to `2.0.0` in `pyproject.toml`.

4\. Commit changes (`"feat: release Aavanam v2.0.0"`), tag `v2.0.0`, push branch \& tag, and publish the GitHub release via `gh release create v2.0.0 --title "Aavanam v2.0.0 — Desktop \& Security" --notes-file CHANGELOG.md`.

