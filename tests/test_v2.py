"""Comprehensive v2.0.0 tests for clustering, YAML rules, watcher, security, and migrations."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from engine.classifier import classify_document, load_rule_packs
from engine.clustering import cluster_media_events
from engine.db import CURRENT_SCHEMA_VERSION, Database
from engine.documents import is_receipt_or_document_photo
from engine.planner import plan_directory
from engine.scanner import scan_directory
from engine.security import is_loopback_url, validate_loopback_host, validate_safe_path
from engine.watcher import AavanamWatcher
from ui.server import create_app


def test_trip_event_clustering_time_and_gps() -> None:
    base = datetime(2026, 7, 10, 10, 0, 0)
    items = [
        {"id": 1, "captured_at": base.isoformat(), "latitude": 51.5074, "longitude": -0.1278, "location": "London_UK"},
        {"id": 2, "captured_at": (base + timedelta(hours=3)).isoformat(), "latitude": 51.5100, "longitude": -0.1300, "location": "London_UK"},
        # 5 days later in Paris -> separate trip cluster
        {"id": 3, "captured_at": (base + timedelta(days=5)).isoformat(), "latitude": 48.8566, "longitude": 2.3522, "location": "Paris_France"},
        {"id": 4, "captured_at": (base + timedelta(days=5, hours=4)).isoformat(), "latitude": 48.8600, "longitude": 2.3500, "location": "Paris_France"},
    ]
    clustered = cluster_media_events(items, max_time_gap_hours=48.0, max_distance_km=50.0)
    by_id = {c["id"]: c for c in clustered}
    assert by_id[1]["cluster_id"] == by_id[2]["cluster_id"]
    assert by_id[3]["cluster_id"] == by_id[4]["cluster_id"]
    assert by_id[1]["cluster_id"] != by_id[3]["cluster_id"]
    assert by_id[1]["cluster_label"] == "2026-07_London_UK_Trip"
    assert by_id[3]["cluster_label"] == "2026-07_Paris_France_Trip"


def test_receipt_photo_detection_and_routing(tmp_path: Path, make_jpeg, monkeypatch: pytest.MonkeyPatch) -> None:
    src = tmp_path / "photos"
    src.mkdir()

    # Tall receipt photo
    receipt_img = src / "receipt_photo.jpg"
    Image.new("RGB", (300, 600), color=(255, 255, 255)).save(receipt_img, format="JPEG")

    # Regular landscape photo
    holiday_img = make_jpeg(src / "holiday.jpg")

    def fake_extract(path: Path | str) -> str:
        if Path(path).name == "receipt_photo.jpg":
            return "Tesco Receipt\nTotal: 19.99\nDate: 2026-05-01"
        return ""

    monkeypatch.setattr("engine.planner.extract_document_text", fake_extract)

    assert is_receipt_or_document_photo(receipt_img, extracted_text="Tesco Receipt Total 19.99") is True
    assert is_receipt_or_document_photo(holiday_img, extracted_text="") is False

    with Database(tmp_path / "receipt.db") as db:
        scan_directory(src, db)
        staged = plan_directory(src, db)

    dests = {Path(s["source_path"]).name: Path(s["dest_path"]) for s in staged}
    assert "Finance" in dests["receipt_photo.jpg"].parts
    assert "Receipts" in dests["receipt_photo.jpg"].parts
    assert "Media" in dests["holiday.jpg"].parts


def test_yaml_rule_packs_and_custom_override(tmp_path: Path) -> None:
    # Built-in US tax pack
    res = classify_document("Internal Revenue Service Form 1040 W-2 2025-04-15")
    assert res["category"] == "Tax"
    assert res["provider"] == "IRS"

    # Custom YAML override
    custom_dir = tmp_path / "custom_rules"
    custom_dir.mkdir()
    (custom_dir / "custom.yaml").write_text(
        """
pack: custom-test
categories:
  Medical:
    keywords:
      - dental checkup
      - orthodontist
providers:
  SmileDental: '\\bsmile\\s*dental\\b'
""",
        encoding="utf-8",
    )
    cats, _ = load_rule_packs(rules_dir=custom_dir)
    assert "dental checkup" in cats["Medical"]
    custom_res = classify_document("Smile Dental invoice for dental checkup 2026-02-01", rules_dir=custom_dir)
    assert custom_res["category"] == "Medical"
    assert custom_res["provider"] == "SmileDental"


def test_live_watcher_stages_without_moving(tmp_path: Path) -> None:
    inbox = tmp_path / "downloads"
    inbox.mkdir()
    db_path = tmp_path / "watch.db"

    watcher = AavanamWatcher([inbox], db_path=db_path)
    new_doc = inbox / "bill.txt"
    new_doc.write_text("British Gas Utility Bill Date: 2026-01-20", encoding="utf-8")

    staged_count = watcher.process_new_file(new_doc)
    assert staged_count == 1
    assert new_doc.exists(), "Watcher must stage files without moving them silently"

    with Database(db_path) as db:
        pending = db.get_staged_actions(status="PENDING_REVIEW")
        assert len(pending) == 1
        assert pending[0]["source_path"] == str(new_doc.resolve())


def test_security_hardening(tmp_path: Path) -> None:
    # 1. Reject non-loopback bind host
    with pytest.raises(ValueError):
        validate_loopback_host("0.0.0.0")
    assert validate_loopback_host("127.0.0.1") == "127.0.0.1"

    # 2. Reject path traversal and outside-root access
    allowed = [tmp_path / "safe"]
    allowed[0].mkdir()
    with pytest.raises(PermissionError):
        validate_safe_path(tmp_path / "safe" / ".." / "secret.txt", allowed)
    with pytest.raises(PermissionError):
        validate_safe_path(tmp_path / "outside.txt", allowed)

    # 3. Strict offline URL check
    assert is_loopback_url("http://127.0.0.1:11434/api/generate") is True
    assert is_loopback_url("https://api.example.com/v1") is False

    # 4. API token enforcement & traversal rejection
    app = create_app(default_root=allowed[0], db_path=tmp_path / "sec.db", strict_offline=True)
    client = TestClient(app)

    assert client.get("/api/status").status_code == 401
    assert client.get("/api/status", headers={"Authorization": "Bearer wrong-token"}).status_code == 401

    good_headers = {"Authorization": f"Bearer {app.state.session_token}"}
    assert client.get("/api/status", headers=good_headers).status_code == 200
    assert client.post("/api/scan-plan", json={"path": str(tmp_path / "outside")}, headers=good_headers).status_code == 403
    assert client.get("/api/preview", params={"path": "../secret.txt"}, headers=good_headers).status_code == 403


def test_v1_to_v2_schema_migration(tmp_path: Path) -> None:
    db_path = tmp_path / "v1_legacy.db"
    # Create a v1.0-era database manually
    conn = sqlite3.connect(str(db_path))
    conn.executescript(
        """
        CREATE TABLE files (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            path TEXT UNIQUE NOT NULL,
            name TEXT NOT NULL,
            extension TEXT NOT NULL DEFAULT '',
            size INTEGER NOT NULL,
            mtime REAL NOT NULL,
            sha256 TEXT,
            partial_hash TEXT,
            file_type TEXT NOT NULL,
            is_duplicate INTEGER NOT NULL DEFAULT 0,
            duplicate_of INTEGER,
            scanned_at TEXT NOT NULL
        );
        CREATE TABLE metadata (
            file_id INTEGER PRIMARY KEY,
            captured_at TEXT,
            latitude REAL,
            longitude REAL,
            location TEXT,
            category TEXT,
            provider TEXT,
            document_date TEXT,
            confidence REAL,
            extracted_text TEXT,
            raw_json TEXT
        );
        INSERT INTO files (path, name, extension, size, mtime, file_type, scanned_at)
        VALUES ('/tmp/old.pdf', 'old.pdf', '.pdf', 100, 1.0, 'document', '2025-01-01T00:00:00Z');
        """
    )
    conn.commit()
    conn.close()

    with Database(db_path) as db:
        assert db.get_schema_version() == CURRENT_SCHEMA_VERSION
        files = db.get_all_files()
        assert len(files) == 1
        assert files[0]["name"] == "old.pdf"
        db.set_setting("naming_schema", "Compact")
        assert db.get_setting("naming_schema") == "Compact"
