"""Document text extraction and optional OCR with zero-crash fallbacks."""

from __future__ import annotations

import shutil
from pathlib import Path

from engine.scanner import IMAGE_EXTENSIONS

_RECEIPT_OR_DOC_KEYWORDS = (
    "invoice",
    "receipt",
    "total",
    "subtotal",
    "vat",
    "statement",
    "mortgage",
    "balance",
    "amount due",
    "utility",
    "account number",
    "sort code",
    "tax",
)


def _extract_pdf_text(path: Path) -> str:
    # Try PyMuPDF (fitz) first if installed
    try:
        import fitz  # type: ignore[import-not-found]

        parts: list[str] = []
        with fitz.open(str(path)) as doc:
            for page in doc:
                parts.append(page.get_text() or "")
        text = "\n".join(parts).strip()
        if text:
            return text
    except Exception:
        pass

    # Fallback to pure-Python pypdf
    try:
        from pypdf import PdfReader

        reader = PdfReader(str(path))
        parts = [(page.extract_text() or "") for page in reader.pages]
        return "\n".join(parts).strip()
    except Exception:
        return ""


def _extract_image_ocr(path: Path) -> str:
    if not shutil.which("tesseract"):
        return ""
    try:
        import pytesseract  # type: ignore[import-not-found]
        from PIL import Image

        with Image.open(path) as img:
            return pytesseract.image_to_string(img).strip()
    except Exception:
        return ""


def extract_document_text(path: Path | str) -> str:
    """Extract text from PDFs, plain-text documents, or images (via optional OCR)."""
    file_path = Path(path)
    if not file_path.exists():
        return ""

    ext = file_path.suffix.lower()
    if ext == ".pdf":
        return _extract_pdf_text(file_path)

    if ext in {".txt", ".md", ".csv", ".rtf", ".log"}:
        try:
            return file_path.read_text(encoding="utf-8", errors="replace").strip()
        except Exception:
            return ""

    if ext in IMAGE_EXTENSIONS:
        return _extract_image_ocr(file_path)

    return ""


def is_receipt_or_document_photo(path: Path | str, extracted_text: str | None = None) -> bool:
    """Heuristic to detect whether an image is a scanned receipt or document photo.

    Combines OCR keyword density with tall/narrow receipt aspect-ratio heuristics.
    """
    file_path = Path(path)
    if file_path.suffix.lower() not in IMAGE_EXTENSIONS:
        return False
    text = (extracted_text if extracted_text is not None else extract_document_text(file_path)).lower()
    if not text:
        return False
    hits = sum(1 for kw in _RECEIPT_OR_DOC_KEYWORDS if kw in text)
    if hits >= 2:
        return True

    # Tall/narrow receipt aspect ratio (height / width >= 1.55) with at least 1 keyword hit
    if hits >= 1 and file_path.exists():
        try:
            from PIL import Image

            with Image.open(file_path) as img:
                w, h = img.size
                if w > 0 and (h / w) >= 1.55:
                    return True
        except Exception:
            pass
    return False
