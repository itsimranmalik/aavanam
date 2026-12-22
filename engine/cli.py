"""Command-line interface for Aavanam (ஆவணம்)."""

from __future__ import annotations

import json
import sys
import webbrowser
from pathlib import Path
from typing import Optional

import typer
import uvicorn

from engine.db import Database
from engine.executor import apply_staged_actions, undo_batch
from engine.planner import plan_directory
from engine.scanner import scan_directory
from engine.security import generate_session_token, validate_loopback_host


def _configure_utf8_stdio() -> None:
    """Ensure stdout/stderr can emit UTF-8 (including Tamil script) on Windows consoles."""
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


_configure_utf8_stdio()

app = typer.Typer(
    name="aavanam",
    help="Aavanam (ஆவணம்) — Local-first, cross-platform file organiser for photos, videos, and documents.",
    no_args_is_help=True,
)


def _resolve_db_path(target: Path, db: Optional[Path]) -> Path:
    if db is not None:
        return db
    return target.resolve() / ".aavanam" / "aavanam.db"


@app.command()
def scan(
    path: Path = typer.Argument(..., exists=True, file_okay=False, dir_okay=True, help="Folder to scan"),
    db: Optional[Path] = typer.Option(None, "--db", help="Path to SQLite database"),
) -> None:
    """Recursively scan a folder and index files + duplicates."""
    db_path = _resolve_db_path(path, db)
    with Database(db_path) as database:
        results = scan_directory(path, database)
        dups = sum(1 for r in results if r["is_duplicate"])
        typer.echo(f"Scanned {len(results)} files ({dups} duplicates). Database: {db_path}")


@app.command()
def plan(
    path: Path = typer.Argument(..., exists=True, file_okay=False, dir_okay=True, help="Folder to plan"),
    output: Optional[Path] = typer.Option(None, "--output", "-o", help="Destination root folder"),
    db: Optional[Path] = typer.Option(None, "--db", help="Path to SQLite database"),
    use_ollama: bool = typer.Option(False, "--use-ollama", help="Use local Ollama for document classification"),
    ollama_model: str = typer.Option("llama3.2", "--ollama-model", help="Ollama model name"),
) -> None:
    """Scan and stage proposed moves in SQLite without moving any files (dry run)."""
    db_path = _resolve_db_path(path, db)
    with Database(db_path) as database:
        scan_directory(path, database)
        staged = plan_directory(path, database, output_root=output, use_ollama=use_ollama, ollama_model=ollama_model)
        typer.echo(f"Staged {len(staged)} proposed actions (PENDING_REVIEW). No files were moved.")
        for item in staged[:10]:
            typer.echo(f"  {item['source_path']} -> {item['dest_path']}")
        if len(staged) > 10:
            typer.echo(f"  ... and {len(staged) - 10} more.")


@app.command()
def apply(
    path: Path = typer.Argument(Path("."), help="Workspace folder containing .aavanam/aavanam.db"),
    db: Optional[Path] = typer.Option(None, "--db", help="Path to SQLite database"),
    dry_run: bool = typer.Option(False, "--dry-run", help="Preview pending actions without moving files"),
) -> None:
    """Execute staged PENDING_REVIEW moves atomically with undo logging."""
    db_path = _resolve_db_path(path, db)
    with Database(db_path) as database:
        result = apply_staged_actions(database, dry_run=dry_run)
        if dry_run:
            typer.echo(f"Dry run: {result['count']} actions pending.")
        else:
            typer.echo(
                f"Applied {result['applied_count']} actions (batch_id={result['batch_id']}, errors={result['error_count']})."
            )


@app.command()
def undo(
    path: Path = typer.Argument(Path("."), help="Workspace folder containing .aavanam/aavanam.db"),
    batch_id: Optional[str] = typer.Option(None, "--batch-id", help="Specific batch ID to undo"),
    db: Optional[Path] = typer.Option(None, "--db", help="Path to SQLite database"),
) -> None:
    """Undo the last applied batch (or a specific batch ID) and restore original paths."""
    db_path = _resolve_db_path(path, db)
    with Database(db_path) as database:
        result = undo_batch(database, batch_id=batch_id)
        if not result["batch_id"]:
            typer.echo("No active batch found to undo.")
        else:
            typer.echo(f"Undid batch {result['batch_id']}: restored {result['restored_count']} files.")


@app.command()
def search(
    query: str = typer.Argument(..., help="Full-text search query"),
    path: Path = typer.Argument(Path("."), help="Workspace folder containing .aavanam/aavanam.db"),
    db: Optional[Path] = typer.Option(None, "--db", help="Path to SQLite database"),
    limit: int = typer.Option(20, "--limit", "-n", help="Max results"),
    as_json: bool = typer.Option(False, "--json", help="Output JSON"),
) -> None:
    """Search indexed files and metadata via SQLite FTS5."""
    db_path = _resolve_db_path(path, db)
    with Database(db_path) as database:
        hits = database.search(query, limit=limit)
        if as_json:
            typer.echo(json.dumps(hits, indent=2, default=str))
            return
        if not hits:
            typer.echo("No matching files found.")
            return
        for row in hits:
            typer.echo(f"[{row['file_type']}] {row['path']} (category={row.get('category')}, location={row.get('location')})")


@app.command()
def serve(
    path: Path = typer.Option(Path("."), "--path", "-p", help="Default folder"),
    db: Optional[Path] = typer.Option(None, "--db", help="Path to SQLite database"),
    host: str = typer.Option("127.0.0.1", "--host", help="Loopback bind host (127.0.0.1, localhost, ::1)"),
    port: int = typer.Option(8420, "--port", help="Bind port"),
    strict_offline: bool = typer.Option(False, "--strict-offline", help="Block all non-loopback outbound calls"),
) -> None:
    """Start the hardened local Aavanam API & Web UI server."""
    from ui.server import create_app

    safe_host = validate_loopback_host(host)
    token = generate_session_token()
    db_path = _resolve_db_path(path, db)
    fastapi_app = create_app(
        default_root=path.resolve(),
        db_path=db_path,
        session_token=token,
        strict_offline=strict_offline,
    )
    typer.echo(f"Aavanam API running at http://{safe_host}:{port} (session token: {token})")
    uvicorn.run(fastapi_app, host=safe_host, port=port, log_level="info")


@app.command()
def ui(
    path: Path = typer.Option(Path("."), "--path", "-p", help="Default folder"),
    db: Optional[Path] = typer.Option(None, "--db", help="Path to SQLite database"),
    host: str = typer.Option("127.0.0.1", "--host", help="Loopback bind host"),
    port: int = typer.Option(8420, "--port", help="Bind port"),
    no_browser: bool = typer.Option(False, "--no-browser", help="Do not open browser automatically"),
    strict_offline: bool = typer.Option(False, "--strict-offline", help="Block all non-loopback outbound calls"),
) -> None:
    """Launch the Aavanam (ஆவணம்) local Web UI and open it in your browser."""
    from ui.server import create_app

    safe_host = validate_loopback_host(host)
    token = generate_session_token()
    db_path = _resolve_db_path(path, db)
    fastapi_app = create_app(
        default_root=path.resolve(),
        db_path=db_path,
        session_token=token,
        strict_offline=strict_offline,
    )
    if not no_browser:
        webbrowser.open(f"http://{safe_host}:{port}/?token={token}")
    uvicorn.run(fastapi_app, host=safe_host, port=port, log_level="info")


def main() -> None:
    """Entry point for the `aavanam` console script."""
    app()


if __name__ == "__main__":
    main()
