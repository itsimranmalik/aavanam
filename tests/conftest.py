"""Synthetic fixture generators for Aavanam tests."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Callable

import pytest
from PIL import Image
from reportlab.pdfgen import canvas


def _create_jpeg_with_exif(
    path: Path,
    *,
    dt_original: str = "2025:07:14 15:30:00",
    lat_dms: tuple[float, float, float] = (51.0, 30.0, 26.0),
    lat_ref: str = "N",
    lon_dms: tuple[float, float, float] = (0.0, 7.0, 40.0),
    lon_ref: str = "W",
) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGB", (64, 64), color=(30, 120, 200))
    exif = Image.Exif()
    exif[36867] = dt_original  # DateTimeOriginal
    exif[306] = dt_original    # DateTime
    # GPSInfo IFD (0x8825)
    exif[34853] = {
        1: lat_ref,
        2: lat_dms,
        3: lon_ref,
        4: lon_dms,
    }
    img.save(path, format="JPEG", exif=exif.tobytes())
    return path


def _create_pdf_with_text(path: Path, lines: list[str]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    c = canvas.Canvas(str(path))
    y = 780
    for line in lines:
        c.drawString(50, y, line)
        y -= 18
    c.save()
    return path


def _create_empty_pdf(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    c = canvas.Canvas(str(path))
    c.showPage()
    c.save()
    return path


@pytest.fixture
def sample_workspace(tmp_path: Path) -> Path:
    """Create a rich temporary folder tree with photos, PDFs, duplicates, and edge cases."""
    root = tmp_path / "inbox"
    root.mkdir()

    # 1. JPEG with EXIF DateTimeOriginal + London GPS
    _create_jpeg_with_exif(root / "DCIM" / "IMG_1001.jpg")

    # 2. Exact duplicate of IMG_1001.jpg in another subfolder
    dup_bytes = (root / "DCIM" / "IMG_1001.jpg").read_bytes()
    (root / "Backup").mkdir(parents=True, exist_ok=True)
    (root / "Backup" / "IMG_1001_copy.jpg").write_bytes(dup_bytes)

    # 3. Mortgage Statement PDF (Nationwide, 2025-03-15)
    _create_pdf_with_text(
        root / "scans" / "doc_a.pdf",
        [
            "Nationwide Building Society",
            "Annual Mortgage Statement",
            "Statement Date: 2025-03-15",
            "Mortgage Account Number: 12345678",
            "Interest Rate: 4.25% Repayment Schedule",
        ],
    )

    # 4. Bank Statement PDF (Barclays, 15/02/2025)
    _create_pdf_with_text(
        root / "scans" / "doc_b.pdf",
        [
            "Barclays Bank UK",
            "Bank Statement",
            "Date: 15/02/2025",
            "Sort Code: 20-00-00",
            "Opening Balance: 1200.00 Closing Balance: 1450.00",
        ],
    )

    # 5. Utility Bill PDF (British Gas, 10 January 2025)
    _create_pdf_with_text(
        root / "bills" / "gas.pdf",
        [
            "British Gas",
            "Energy Statement & Utility Bill",
            "Bill Date: 10 January 2025",
            "Electricity Usage: 320 kWh",
            "Meter Reading: 45120",
        ],
    )

    # 6. Receipt PDF (Tesco, 2025-04-01)
    _create_pdf_with_text(
        root / "receipts" / "shop.pdf",
        [
            "Tesco Stores Ltd",
            "Customer Receipt",
            "Date: 2025-04-01",
            "Subtotal: 24.50",
            "VAT: 4.90",
            "Paid by card - Thank you for shopping",
        ],
    )

    # 7. Empty/scanned PDF with no extractable text
    _create_empty_pdf(root / "scans" / "scanned_blank.pdf")

    # Set an obviously different mtime on doc_a.pdf (e.g. 2020-01-01) to prove
    # document date extraction uses text date (2025-03-15), not file mtime.
    old_ts = 1577836800  # 2020-01-01T00:00:00Z
    os.utime(root / "scans" / "doc_a.pdf", (old_ts, old_ts))

    return root


@pytest.fixture
def make_jpeg() -> Callable[..., Path]:
    return _create_jpeg_with_exif
