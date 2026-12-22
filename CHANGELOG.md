# Changelog

All notable changes to **Aavanam (ஆவணம்)** will be documented in this file.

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
