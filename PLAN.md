\# Project: Aavanam (ஆவணம்) — v1.0.0

> \*Aavanam (ஆவணம் — Tamil for "record / archive")\* is a local-first, cross-platform (Windows, macOS, Linux) open-source file organiser for \*\*photos, videos, and documents\*\* that organises files by \*\*date, time, location, and semantic context\*\* (e.g., mortgages, bank statements, utility bills, receipts, holiday media).



Part of the open-source utility trio alongside \*\*Thooimai\*\* (cleanup) and \*\*Meetchi\*\* (data recovery).



\## 1. Non-Negotiable Principles

\- \*\*Local-First \& Private:\*\* Zero cloud uploads. All metadata extraction, OCR, reverse geocoding, and classification happen locally.

\- \*\*Safety First (Dry Run + Undo):\*\* Never move or rename files silently. Stage every proposed move in SQLite (`PENDING\_REVIEW`) and write every executed move/rename to an `action\_log` table so any batch can be undone cleanly.

\- \*\*Cross-Platform Safe:\*\* Use `pathlib.Path` everywhere in Python. Sanitize all generated filenames against Windows rules (ban `< > : " / \\ | ? \*`, reserved names `CON`, `PRN`, `AUX`, `NUL`, `COM1-9`, `LPT1-9`, and trailing dots/spaces) on all three OSes so folders remain portable across Windows, macOS, and Linux.

\- \*\*Zero-Crash Fallbacks:\*\* If external tools (ExifTool, Tesseract, Ollama) are not installed on the user's machine, degrade gracefully using built-in/pure-Python fallbacks (`Pillow`, `pypdf`/`PyMuPDF`, regex/keyword classifier) rather than crashing.



\## 2. Tech Stack \& Architecture

Use a modular repository layout:

\- `engine/` — Python 3.10+ processing core (works standalone as the `aavanam` CLI \*and\* as a JSON API/sidecar for the desktop app)

&#x20; - `db.py`: SQLite database with FTS5 full-text search + tables: `files`, `metadata`, `staged\_actions`, `action\_log`

&#x20; - `sanitizer.py`: Cross-platform filename/path sanitizer + collision resolver (`\_1`, `\_2`, etc.)

&#x20; - `scanner.py`: Recursive folder walker + partial/SHA-256 hashing for duplicate detection

&#x20; - `media.py`: EXIF date/time \& GPS extraction (via `ExifTool` if present, fallback to `Pillow` / file mtime) + offline reverse geocoding (via `reverse\_geocoder` or offline lookup fallback)

&#x20; - `documents.py`: Text extraction (`PyMuPDF` / `pypdf`), optional OCR (`pytesseract` if Tesseract is available), receipt/document-photo detection

&#x20; - `classifier.py`: Hybrid classifier returning strict JSON `{ category, provider, document\_date, confidence }`:

&#x20;   1. Fast regex/keyword rules for common entities (`Mortgage`, `Bank Statement`, `Utility Bill`, `Tax`, `Insurance`, `ID/Passport`, `Receipt`, `Medical`, `Other`) and providers (e.g., Nationwide, Barclays, HSBC, Lloyds, HMRC, NHS, etc.)

&#x20;   2. Optional local \*\*Ollama\*\* enhancement (`http://localhost:11434/api/generate`) when running and enabled via `--use-ollama`

&#x20; - `planner.py`: Generates clean destination paths:

&#x20;   - Media: `Media/{YYYY}/{MM}\_{Location\_Or\_Unsorted}/{YYYY-MM-DD\_HHMM}\_{Location}.{ext}`

&#x20;   - Documents: `Documents/{Category}/{YYYY}/{YYYY-MM-DD}\_{Provider}\_{Category}.{ext}`

&#x20; - `executor.py`: Atomic move/rename executor supporting cross-device moves (copy + verify hash + delete), dry-run preview, batch IDs, and full `undo` rollback

&#x20; - `cli.py`: Clean CLI (`typer` or `argparse`) with entry point `aavanam` exposing: `scan`, `plan`, `apply`, `undo`, `search`, `ui`, `serve`

\- `ui/` — Lightweight cross-platform desktop UI (use Tauri + React/TypeScript if Rust/Cargo + Node are installed in this environment; otherwise provide a clean local Web UI served by FastAPI/Flask or built-in `http.server` + modern HTML/CSS/JS that launches automatically via `aavanam ui`)

\- `tests/` — Complete `pytest` suite covering all modules and edge cases

\- `.github/workflows/ci.yml` — GitHub Actions CI matrix running `pytest` on `ubuntu-latest`, `windows-latest`, and `macos-latest`

\- `README.md`, `LICENSE` (MIT), `CHANGELOG.md`, `pyproject.toml`, `.gitignore`



\## 3. Autonomous Execution Plan (Execute All Phases Without Stopping)



\### Phase 1: Environment Check \& Scaffolding

1\. Detect installed runtimes (`python3`, `pip`, `node`, `npm`, `cargo`/`rustc`, `gh`, `git`, `tesseract`, `exiftool`).

2\. Create the full project directory structure, `pyproject.toml` (with `aavanam` console script entry point), `requirements.txt`, MIT `LICENSE`, and comprehensive `.gitignore`.

3\. Create a Python virtual environment (`.venv`) and install dependencies.



\### Phase 2: Build Core Engine (`engine/`)

1\. Implement `sanitizer.py`, `db.py` (with FTS5), `scanner.py`, `media.py`, `documents.py`, `classifier.py`, `planner.py`, `executor.py`, and `cli.py`.

2\. Ensure every module has clean docstrings, type hints, and structured error handling.



\### Phase 3: Build User Interface (`ui/`)

1\. Build a clean, responsive Review Queue \& Search UI branded \*\*Aavanam (ஆவணம்)\*\*:

&#x20;  - Folder selector \& "Scan \& Plan" trigger

&#x20;  - Review table showing Original Path → Proposed Path, Category, Provider, Extracted Date, Location, Confidence

&#x20;  - One-click \*\*Approve \& Apply\*\*, \*\*Undo Last Batch\*\*, and \*\*Search\*\* across media \& documents

2\. Connect the UI to the engine cleanly so users can run the whole app with `aavanam ui`.



\### Phase 4: Comprehensive Automated Testing \& Self-Healing Bug Fixes

1\. Build a synthetic fixture generator in `tests/conftest.py` that creates:

&#x20;  - Sample JPEG images with mock EXIF DateTimeOriginal \& GPS coordinates

&#x20;  - Sample PDFs containing realistic mock text for: a Mortgage Statement, a Bank Statement, a Utility Bill, and a Receipt

&#x20;  - Edge cases: duplicate files, illegal Windows characters (`:\*?"<>|`), filename collisions, scanned/empty PDFs, cross-folder moves

2\. Write `pytest` tests verifying:

&#x20;  - Scanning \& duplicate detection

&#x20;  - Metadata extraction \& offline geocoding fallback

&#x20;  - Document classification \& date extraction (inside document text, not file mtime)

&#x20;  - Path sanitization for Windows/macOS/Linux

&#x20;  - Dry-run staging (verifies NO files move during `plan`)

&#x20;  - Atomic `apply` execution \& exact `undo` rollback (verifies original directory tree is restored byte-for-byte)

&#x20;  - Full-text search (`FTS5`)

&#x20;  - UI / API endpoint smoke tests

3\. Run `pytest -v`. \*\*If ANY test fails, diagnose the root cause, fix the code, and re-run `pytest -v` until all tests pass.\*\*



\### Phase 5: Documentation \& Packaging

1\. Write a clear, polished `README.md` with:

&#x20;  - Project title \*\*Aavanam (ஆவணம்)\*\*, meaning, and connection to \*\*Thooimai\*\* \& \*\*Meetchi\*\*

&#x20;  - Overview \& key features

&#x20;  - Privacy commitment (local-first, offline-capable)

&#x20;  - Quickstart installation for Windows, macOS, and Linux

&#x20;  - CLI (`aavanam`) \& UI (`aavanam ui`) usage examples

&#x20;  - Optional Ollama / ExifTool / Tesseract setup

&#x20;  - Contributing guide

2\. Write `CHANGELOG.md` for `v1.0.0`.

3\. Create `.github/workflows/ci.yml` for cross-platform testing (Windows, macOS, Linux).

4\. Verify the package builds cleanly (`pip install -e .` and smoke-test `aavanam --help`).



\### Phase 6: Git, GitHub Repository Creation \& v1.0.0 Release

1\. Initialize Git repository (`git init -b main`), stage all clean project files (excluding `.venv`, caches, temp DBs), and commit: `"feat: initial v1.0.0 release of Aavanam"`.

2\. Create a public GitHub repository using:

&#x20;  `gh repo create aavanam --public --source=. --remote=origin --push --description "Aavanam (ஆவணம்) — Local-first, cross-platform file organiser for photos, videos, and documents by date, location, and context"`

&#x20;  (If the name already exists on the account, append `-app` or a short suffix.)

3\. Tag `v1.0.0` (`git tag -a v1.0.0 -m "Aavanam v1.0.0"`) and push the tag (`git push origin v1.0.0`).

4\. Create the official GitHub Release using `gh release create v1.0.0 --title "Aavanam v1.0.0 — Initial Release" --notes-file CHANGELOG.md`.

5\. Run a final `gh repo view` and print a clean summary of:

&#x20;  - What was built

&#x20;  - Exact test count passed

&#x20;  - GitHub repository URL and v1.0.0 release URL

&#x20;  - Any optional tools the user can install later (e.g., Ollama, ExifTool, Tesseract)

