"""FastAPI local Web UI and JSON API server for Aavanam (ஆவணம்)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel

from engine import __version__
from engine.db import Database
from engine.executor import apply_staged_actions, undo_batch
from engine.planner import plan_directory
from engine.scanner import scan_directory

UI_DIR = Path(__file__).resolve().parent


class ScanPlanRequest(BaseModel):
    path: str
    output_path: str | None = None
    use_ollama: bool = False


class ApplyRequest(BaseModel):
    action_ids: list[int] | None = None
    dry_run: bool = False


class UndoRequest(BaseModel):
    batch_id: str | None = None


def create_app(default_root: Path | None = None, db_path: Path | None = None) -> FastAPI:
    """Create and configure the FastAPI application."""
    root = (default_root or Path.cwd()).resolve()
    resolved_db = (db_path or (root / ".aavanam" / "aavanam.db")).resolve()

    app = FastAPI(title="Aavanam (ஆவணம்)", version=__version__)
    app.state.default_root = root
    app.state.db_path = resolved_db

    def _get_db() -> Database:
        return Database(app.state.db_path)

    @app.get("/")
    def index() -> FileResponse:
        return FileResponse(UI_DIR / "index.html")

    @app.get("/styles.css")
    def styles() -> FileResponse:
        return FileResponse(UI_DIR / "styles.css", media_type="text/css")

    @app.get("/app.js")
    def script() -> FileResponse:
        return FileResponse(UI_DIR / "app.js", media_type="application/javascript")

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "version": __version__}

    @app.get("/api/status")
    def status() -> dict[str, Any]:
        with _get_db() as db:
            stats = db.get_stats()
        return {"default_root": str(app.state.default_root), "db_path": str(app.state.db_path), **stats}

    @app.post("/api/scan-plan")
    def scan_and_plan(req: ScanPlanRequest) -> dict[str, Any]:
        target = Path(req.path).expanduser().resolve()
        if not target.exists() or not target.is_dir():
            raise HTTPException(status_code=400, detail=f"Folder does not exist: {target}")
        output = Path(req.output_path).expanduser().resolve() if req.output_path else None
        with _get_db() as db:
            scanned = scan_directory(target, db)
            plan_directory(target, db, output_root=output, use_ollama=req.use_ollama)
            staged = db.get_staged_actions(status="PENDING_REVIEW")
            stats = db.get_stats()
        return {"scanned_count": len(scanned), "staged": staged, "stats": stats}

    @app.get("/api/staged")
    def get_staged() -> dict[str, Any]:
        with _get_db() as db:
            staged = db.get_staged_actions(status="PENDING_REVIEW")
            stats = db.get_stats()
        return {"staged": staged, "stats": stats}

    @app.post("/api/apply")
    def apply_actions(req: ApplyRequest) -> dict[str, Any]:
        with _get_db() as db:
            result = apply_staged_actions(db, action_ids=req.action_ids, dry_run=req.dry_run)
            result["stats"] = db.get_stats()
        return result

    @app.post("/api/undo")
    def undo_last(req: UndoRequest) -> dict[str, Any]:
        with _get_db() as db:
            result = undo_batch(db, batch_id=req.batch_id)
            result["stats"] = db.get_stats()
        return result

    @app.get("/api/search")
    def search_files(q: str = Query(default=""), limit: int = Query(default=50, ge=1, le=200)) -> dict[str, Any]:
        with _get_db() as db:
            results = db.search(q, limit=limit)
        return {"query": q, "count": len(results), "results": results}

    return app
