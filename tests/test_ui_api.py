"""Smoke tests for the FastAPI Web UI and JSON API endpoints."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from ui.server import create_app


def test_ui_and_api_workflow(sample_workspace: Path, tmp_path: Path) -> None:
    app = create_app(default_root=sample_workspace, db_path=tmp_path / "ui.db")
    client = TestClient(app)

    # Static UI assets
    assert client.get("/").status_code == 200
    assert "Aavanam" in client.get("/").text
    assert client.get("/styles.css").status_code == 200
    assert client.get("/app.js").status_code == 200

    # Health & status
    health = client.get("/api/health").json()
    assert health["status"] == "ok"

    # Scan & Plan
    resp = client.post("/api/scan-plan", json={"path": str(sample_workspace)})
    assert resp.status_code == 200
    data = resp.json()
    assert data["scanned_count"] == 7
    assert len(data["staged"]) == 7

    # Search
    search = client.get("/api/search", params={"q": "Barclays"}).json()
    assert search["count"] == 1
    assert search["results"][0]["provider"] == "Barclays"

    # Apply & Undo
    applied = client.post("/api/apply", json={"dry_run": False}).json()
    assert applied["applied_count"] == 7

    undone = client.post("/api/undo", json={}).json()
    assert undone["restored_count"] == 7
