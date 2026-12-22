"""Tests for scanning, SHA-256 duplicate detection, EXIF, and offline geocoding."""

from __future__ import annotations

from pathlib import Path

from engine.db import Database
from engine.media import extract_media_metadata, reverse_geocode
from engine.scanner import scan_directory


def test_scan_and_duplicate_detection(sample_workspace: Path, tmp_path: Path) -> None:
    db_path = tmp_path / "test.db"
    with Database(db_path) as db:
        results = scan_directory(sample_workspace, db)
        assert len(results) == 7
        dups = [r for r in results if r["is_duplicate"]]
        assert len(dups) == 1
        assert dups[0]["name"] in {"IMG_1001.jpg", "IMG_1001_copy.jpg"}


def test_media_exif_and_offline_geocoding(sample_workspace: Path) -> None:
    img_path = sample_workspace / "DCIM" / "IMG_1001.jpg"
    meta = extract_media_metadata(img_path, use_exiftool=False)
    assert meta.captured_at is not None
    assert meta.captured_at.strftime("%Y-%m-%d_%H%M") == "2025-07-14_1530"
    assert meta.latitude is not None and abs(meta.latitude - 51.5072) < 0.05
    assert meta.longitude is not None and abs(meta.longitude - (-0.1277)) < 0.05
    assert meta.location == "London_UK"


def test_reverse_geocode_remote_coordinates_fallback() -> None:
    # Mid-Atlantic coordinates far from any gazetteer city
    loc = reverse_geocode(10.0, -40.0)
    assert loc.startswith("Geo_")
