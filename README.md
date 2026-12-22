# Aavanam (ஆவணம்) — v2.0.0

> **Aavanam** (*ஆவணம்* — Tamil for *"record / archive"*) is a local-first, cross-platform (Windows, macOS, Linux) open-source desktop & CLI file organiser for **photos, videos, and documents** that organises files by **date, time, location, and semantic context** (mortgages, bank statements, utility bills, receipts, tax records, trips, and holiday media).

Part of the open-source utility trio alongside **Thooimai** (cleanup) and **Meetchi** (data recovery).

---

## Key Features

- **100% Local-First & Private:** Zero cloud uploads. All metadata extraction, OCR, reverse geocoding, and classification happen locally on your machine.
- **Safety First (Dry Run + Undo):** Every proposed move is staged in SQLite (`PENDING_REVIEW`) before touching a single file. Every executed batch is recorded in `action_log` with SHA-256 verification so you can roll back cleanly at any time (`aavanam undo`).
- **Smart Media Organisation:** Extracts EXIF `DateTimeOriginal` and GPS coordinates (using ExifTool if installed, or pure-Python Pillow + file mtime fallback) and performs offline reverse geocoding into clean folders:
  - `Media/{YYYY}/{MM}_{Location_Or_Unsorted}/{YYYY-MM-DD_HHMM}_{Location}.{ext}`
- **Semantic Document Classification:** Extracts text from PDFs (`pypdf` / `PyMuPDF`) and optional OCR (`pytesseract`), detects document dates from text (not file mtime), and classifies into:
  - `Documents/{Category}/{YYYY}/{YYYY-MM-DD}_{Provider}_{Category}.{ext}`
- **Duplicate Detection:** Fast partial-hash + full SHA-256 deduplication stages exact duplicates separately.
- **Cross-Platform Safe Filenames:** Sanitizes illegal Windows characters (`< > : " / \ | ? *`), reserved device names (`CON`, `PRN`, `AUX`, `NUL`, `COM1–9`, `LPT1–9`), and trailing dots/spaces across Windows, macOS, and Linux.
- **Full-Text Search (FTS5):** Instant local search across filenames, locations, categories, providers, dates, and extracted document text.
- **Built-in Web UI & CLI:** Use the `aavanam` CLI or launch the interactive Review Queue & Search UI with `aavanam ui`.

---

## Quickstart Installation

### Prerequisites
- Python **3.10+**

### Windows (PowerShell)
```powershell
git clone https://github.com/<your-username>/aavanam.git
cd aavanam
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e .
```

### macOS / Linux
```bash
git clone https://github.com/<your-username>/aavanam.git
cd aavanam
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
```

---

## Usage

### Launch the Local Web UI
```bash
aavanam ui --path /path/to/unsorted
```
This opens the **Aavanam (ஆவணம்)** Review Queue & Search interface in your browser where you can **Scan & Plan**, review proposed paths, **Approve & Apply**, **Undo Last Batch**, and **Search**.

### CLI Commands
```bash
# 1. Scan a folder and index files + duplicates
aavanam scan /path/to/unsorted

# 2. Plan & stage moves (Dry Run — no files are moved)
aavanam plan /path/to/unsorted

# 3. Preview or apply staged moves atomically
aavanam apply /path/to/unsorted --dry-run
aavanam apply /path/to/unsorted

# 4. Undo the last applied batch (byte-for-byte rollback)
aavanam undo /path/to/unsorted

# 5. Search indexed files & document text via FTS5
aavanam search "Nationwide" /path/to/unsorted
```

---

## Optional Enhancements

Aavanam degrades gracefully with zero crashes if optional tools are absent. Installing them unlocks extra capabilities:

- **ExifTool:** Richer EXIF/video metadata extraction (`brew install exiftool` / `winget install OliverBetz.ExifTool` / `apt install libimage-exiftool-perl`).
- **Tesseract OCR + `pytesseract`:** OCR for scanned PDFs and receipt/document photos (`pip install ".[ocr]"`).
- **Local Ollama:** LLM-enhanced document classification via `http://localhost:11434/api/generate` when passing `--use-ollama`.
- **Offline `reverse_geocoder`:** High-resolution city lookup (`pip install ".[geo]"`).

---

## Running Tests

```bash
pip install -r requirements.txt
pytest -v
```

---

## Contributing

Contributions are welcome! Please fork the repository, create a feature branch, add `pytest` coverage for your changes, and open a pull request.

## License

MIT License — see [LICENSE](LICENSE).
