"""Hardened FastAPI local Web UI and JSON API server for Aavanam (ஆவணம்) v2.0."""

from __future__ import annotations

import hmac
import json
import shutil
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel

from engine import __version__
from engine.db import Database
from engine.executor import apply_staged_actions, undo_batch
from engine.planner import plan_directory
from engine.scanner import scan_directory
from engine.security import generate_session_token, validate_safe_path

UI_DIR = Path(__file__).resolve().parent


class ScanPlanRequest(BaseModel):
    path: str
    output_path: str | None = None
    use_ollama: bool = False
    schema_style: str = "Standard"
    cluster_events: bool = False


class ApplyRequest(BaseModel):
    action_ids: list[int] | None = None
    dry_run: bool = False


class UndoRequest(BaseModel):
    batch_id: str | None = None


class StagedActionPatch(BaseModel):
    status: str | None = None
    dest_path: str | None = None


class SettingsUpdate(BaseModel):
    naming_schema: str | None = None
    watched_folders: list[str] | None = None
    onboarding_complete: bool | None = None


def create_app(
    default_root: Path | None = None,
    db_path: Path | None = None,
    session_token: str | None = None,
    allowed_roots: list[Path] | None = None,
    strict_offline: bool = False,
) -> FastAPI:
    """Create and configure the hardened FastAPI application."""
    root = (default_root or Path.cwd()).resolve()
    resolved_db = (db_path or (root / ".aavanam" / "aavanam.db")).resolve()
    token = session_token or generate_session_token()
    roots = [r.resolve() for r in (allowed_roots or [root])]

    app = FastAPI(title="Aavanam (ஆவணம்)", version=__version__)
    app.state.default_root = root
    app.state.db_path = resolved_db
    app.state.session_token = token
    app.state.allowed_roots = roots
    app.state.strict_offline = strict_offline

    def _get_db() -> Database:
        return Database(app.state.db_path)

    def _require_token(
        request: Request,
        authorization: str | None = Header(default=None),
        x_aavanam_token: str | None = Header(default=None),
    ) -> None:
        provided = x_aavanam_token
        if not provided and authorization and authorization.lower().startswith("bearer "):
            provided = authorization[7:].strip()
        if not provided:
            provided = request.query_params.get("token")
        if not provided or not hmac.compare_digest(provided, app.state.session_token):
            raise HTTPException(status_code=401, detail="Unauthorized: invalid or missing session token")

    @app.get("/")
    def index() -> HTMLResponse:
        html = (UI_DIR / "index.html").read_text(encoding="utf-8")
        meta_tag = f'<meta name="aavanam-token" content="{app.state.session_token}" />'
        html = html.replace("</head>", f"  {meta_tag}\n</head>", 1)
        return HTMLResponse(content=html)

    @app.get("/styles.css")
    def styles() -> FileResponse:
        return FileResponse(UI_DIR / "styles.css", media_type="text/css")

    @app.get("/app.js")
    def script() -> FileResponse:
        return FileResponse(UI_DIR / "app.js", media_type="application/javascript")

    @app.get("/api/health", dependencies=[Depends(_require_token)])
    def health() -> dict[str, Any]:
        return {"status": "ok", "version": __version__, "strict_offline": app.state.strict_offline}

    @app.get("/api/tools", dependencies=[Depends(_require_token)])
    def detect_tools() -> dict[str, bool]:
        return {
            "exiftool": shutil.which("exiftool") is not None,
            "tesseract": shutil.which("tesseract") is not None,
            "ollama": shutil.which("ollama") is not None,
        }

    @app.get("/api/settings", dependencies=[Depends(_require_token)])
    def get_settings() -> dict[str, Any]:
        with _get_db() as db:
            return {
                "naming_schema": db.get_setting("naming_schema", "Standard"),
                "watched_folders": json.loads(db.get_setting("watched_folders", "[]") or "[]"),
                "onboarding_complete": db.get_setting("onboarding_complete", "false") == "true",
            }

    @app.post("/api/settings", dependencies=[Depends(_require_token)])
    def update_settings(req: SettingsUpdate) -> dict[str, Any]:
        with _get_db() as db:
            if req.naming_schema is not None:
                db.set_setting("naming_schema", req.naming_schema)
            if req.watched_folders is not None:
                db.set_setting("watched_folders", json.dumps(req.watched_folders))
            if req.onboarding_complete is not None:
                db.set_setting("onboarding_complete", "true" if req.onboarding_complete else "false")
        return get_settings()

    @app.get("/api/status", dependencies=[Depends(_require_token)])
    def status() -> dict[str, Any]:
        with _get_db() as db:
            stats = db.get_stats()
            schema_ver = db.get_schema_version()
        return {
            "default_root": str(app.state.default_root),
            "db_path": str(app.state.db_path),
            "schema_version": schema_ver,
            **stats,
        }

    @app.post("/api/scan-plan", dependencies=[Depends(_require_token)])
    def scan_and_plan(req: ScanPlanRequest) -> dict[str, Any]:
        try:
            target = validate_safe_path(req.path, app.state.allowed_roots)
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        if not target.exists() or not target.is_dir():
            raise HTTPException(status_code=400, detail=f"Folder does not exist: {target}")

        output: Path | None = None
        if req.output_path:
            try:
                output = validate_safe_path(req.output_path, app.state.allowed_roots)
            except PermissionError as exc:
                raise HTTPException(status_code=403, detail=str(exc)) from exc

        with _get_db() as db:
            scanned = scan_directory(target, db)
            plan_directory(
                target,
                db,
                output_root=output,
                use_ollama=req.use_ollama,
                schema_style=req.schema_style,
                cluster_events=req.cluster_events,
                strict_offline=app.state.strict_offline,
            )
            staged = db.get_staged_actions(status="PENDING_REVIEW")
            stats = db.get_stats()
        return {"scanned_count": len(scanned), "staged": staged, "stats": stats}

    @app.get("/api/staged", dependencies=[Depends(_require_token)])
    def get_staged() -> dict[str, Any]:
        with _get_db() as db:
            staged = db.get_staged_actions(status="PENDING_REVIEW")
            stats = db.get_stats()
        return {"staged": staged, "stats": stats}

    @app.post("/api/staged/{action_id}", dependencies=[Depends(_require_token)])
    def update_staged_action(action_id: int, patch: StagedActionPatch) -> dict[str, Any]:
        with _get_db() as db:
            if patch.status in ("PENDING_REVIEW", "SKIPPED", "APPROVED"):
                db.update_staged_status(action_id, patch.status)
            if patch.dest_path:
                try:
                    safe_dest = validate_safe_path(patch.dest_path, app.state.allowed_roots)
                except PermissionError as exc:
                    raise HTTPException(status_code=403, detail=str(exc)) from exc
                with db.conn:
                    db.conn.execute(
                        "UPDATE staged_actions SET dest_path = ? WHERE id = ?",
                        (str(safe_dest), action_id),
                    )
        return {"updated": action_id}

    @app.get("/api/timeline", dependencies=[Depends(_require_token)])
    def get_timeline(limit: int = Query(default=200, ge=1, le=500)) -> dict[str, Any]:
        with _get_db() as db:
            items = db.get_timeline_items(limit=limit)
        return {"count": len(items), "items": items}

    @app.get("/api/preview", dependencies=[Depends(_require_token)])
    def preview_file(path: str = Query(...)) -> FileResponse:
        try:
            safe_path = validate_safe_path(path, app.state.allowed_roots)
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        if not safe_path.exists() or not safe_path.is_file():
            raise HTTPException(status_code=404, detail="File not found")
        return FileResponse(safe_path)

    @app.post("/api/apply", dependencies=[Depends(_require_token)])
    def apply_actions(req: ApplyRequest) -> dict[str, Any]:
        with _get_db() as db:
            result = apply_staged_actions(db, action_ids=req.action_ids, dry_run=req.dry_run)
            result["stats"] = db.get_stats()
        return result

    @app.post("/api/undo", dependencies=[Depends(_require_token)])
    def undo_last(req: UndoRequest) -> dict[str, Any]:
        with _get_db() as db:
            result = undo_batch(db, batch_id=req.batch_id)
            result["stats"] = db.get_stats()
        return result

    @app.get("/api/search", dependencies=[Depends(_require_token)])
    def search_files(q: str = Query(default=""), limit: int = Query(default=50, ge=1, le=200)) -> dict[str, Any]:
        with _get_db() as db:
            results = db.search(q, limit=limit)
        return {"query": q, "count": len(results), "results": results}

    return app
