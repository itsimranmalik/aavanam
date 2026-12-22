# Changelog

All notable changes to **Aavanam (ஆவணம்)** will be documented in this file.

## [2.0.0] - 2026-12-22

### Added
- **Native Desktop Shell & Enhanced UI (`src-tauri/`, `ui/`):**
  - Tauri v2 desktop shell scaffolding + PyInstaller sidecar spec (`aavanam.spec`).
  - Guided 3-step Setup Wizard (watched folder, naming schema `Standard`/`Flat`/`Compact`, tool detection).
  - Split-pane inline image preview, keyboard review shortcuts (`A` approve, `S` skip, `E` edit), and Low Confidence filter.
  - View tabs: Review Queue, Media Grid, Chronological Timeline, and FTS5 Search.
  - Drag-and-drop folder/file staging, Dark/Light mode toggle, and persistent Undo toast.
- **Smarter Engine (`engine/`, `rules/`):**
  - `engine/clustering.py`: Automatic trip & life-event clustering by time-gap and GPS distance.
  - `engine/watcher.py`: Live background folder watcher (`watchdog`) that stages new files without moving them.
  - `rules/*.yaml`: Community-editable YAML country rule packs (`uk-finance.yaml`, `us-taxes.yaml`, `general-docs.yaml`).
  - `engine/documents.py`: Enhanced receipt/document-photo detection (aspect ratio + OCR keywords) routing to `Documents/Finance/Receipts/`.
  - `engine/executor.py`: NAS-safe copy-verify-delete with retry backoff and partial+full hash verification.
  - `engine/classifier.py`: Optional `llama-cpp-python` adapter hook alongside Ollama.
- **Security & Privacy Hardening (`engine/security.py`, `ui/server.py`):**
  - Strict loopback binding (`127.0.0.1` / `localhost` / `::1`) and per-session bearer/CSRF token authentication on all `/api/*` endpoints.
  - Path-traversal guard (`validate_safe_path`) rejecting `..` escapes and outside-root access.
  - `--strict-offline` flag blocking non-loopback outbound URLs.
  - Automatic SQLite v1.0 -> v2.0 schema migration and optional `sqlcipher3` encryption hook.

## [1.0.0] - 2026-12-22

### Added
- **Core Engine (`engine/`):**
  - `sanitizer.py`: Cross-platform filename/path sanitizer (Windows reserved names, illegal characters, trailing dots/spaces) and collision resolver (`_1`, `_2`, ...).
  - `db.py`: SQLite persistence layer with `files`, `metadata`, `staged_actions`, `action_log`, and FTS5 full-text search (`files_fts`).
  - `scanner.py`: Recursive folder walker with partial-hash + SHA-256 duplicate detection.
  - `media.py`: EXIF `DateTimeOriginal` and GPS extraction (ExifTool + Pillow + mtime fallback) and offline reverse geocoding.
  - `documents.py`: PDF text extraction (`pypdf` / `PyMuPDF`), plain-text support, and optional OCR (`pytesseract`).
  - `classifier.py`: Hybrid regex/keyword + optional local Ollama document classifier returning `{category, provider, document_date, confidence}`.
  - `planner.py`: Dry-run staging planner for `Media/` and `Documents/` hierarchies.
  - `executor.py`: Atomic move executor with cross-device SHA-256 verification and full `undo` batch rollback.
  - `cli.py`: `aavanam` CLI exposing `scan`, `plan`, `apply`, `undo`, `search`, `ui`, and `serve`.
- **Web UI (`ui/`):**
  - FastAPI server + responsive HTML/CSS/JS Review Queue, Approve & Apply, Undo Last Batch, and FTS5 Search UI.
- **Tests & CI:**
  - Comprehensive `pytest` suite (`15` tests) with synthetic EXIF JPEG and PDF fixture generators.
  - GitHub Actions CI matrix across Ubuntu, Windows, and macOS.
