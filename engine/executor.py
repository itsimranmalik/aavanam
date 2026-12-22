"""Atomic file move/rename executor with cross-device verification and batch undo."""

from __future__ import annotations

import errno
import os
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from engine.db import Database
from engine.sanitizer import resolve_collision
from engine.scanner import compute_sha256


def _atomic_move(src: Path, dest: Path, expected_sha256: str | None = None) -> str:
    """Move `src` to `dest` atomically, verifying SHA-256 on cross-device copies."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    actual_hash = expected_sha256 or compute_sha256(src)

    try:
        os.replace(src, dest)
        return actual_hash
    except OSError as exc:
        if exc.errno not in (errno.EXDEV, errno.EACCES, errno.EPERM):
            # Fallback to copy+verify+delete for any cross-volume or Windows replace quirks
            pass

    temp_dest = dest.parent / f".aavanam_tmp_{uuid.uuid4().hex}_{dest.name}"
    try:
        shutil.copy2(src, temp_dest)
        copied_hash = compute_sha256(temp_dest)
        if copied_hash != actual_hash:
            raise IOError(f"Hash mismatch during cross-device move: {src} -> {dest}")
        os.replace(temp_dest, dest)
        src.unlink()
        return actual_hash
    except Exception:
        if temp_dest.exists():
            temp_dest.unlink(missing_ok=True)
        raise


def _cleanup_empty_parents(directory: Path, stop_at: Path | None = None) -> None:
    """Remove empty directories upward until a non-empty directory or `stop_at` is reached."""
    current = directory
    while current and current.exists() and current.is_dir():
        if stop_at and current.resolve() == stop_at.resolve():
            break
        try:
            next(current.iterdir())
            break  # Directory is not empty
        except StopIteration:
            try:
                current.rmdir()
            except OSError:
                break
            current = current.parent


def apply_staged_actions(
    db: Database,
    action_ids: list[int] | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Execute staged PENDING_REVIEW actions (or preview if `dry_run=True`)."""
    pending = db.get_staged_actions(status="PENDING_REVIEW")
    if action_ids is not None:
        id_set = set(action_ids)
        pending = [a for a in pending if a["id"] in id_set]

    if dry_run:
        return {
            "dry_run": True,
            "batch_id": None,
            "count": len(pending),
            "actions": pending,
        }

    batch_id = f"batch_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S')}_{uuid.uuid4().hex[:8]}"
    applied: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []

    for action in pending:
        action_id = int(action["id"])
        file_id = int(action["file_id"]) if action["file_id"] is not None else None
        src = Path(action["source_path"])
        dest = Path(action["dest_path"])

        if not src.exists():
            db.update_staged_status(action_id, "FAILED")
            errors.append({"id": action_id, "error": f"Source not found: {src}"})
            continue

        if src.resolve() == dest.resolve():
            db.update_staged_status(action_id, "SKIPPED")
            continue

        final_dest = resolve_collision(dest)
        try:
            sha256 = _atomic_move(src, final_dest, expected_sha256=action.get("sha256"))
            db.log_action(
                batch_id=batch_id,
                file_id=file_id,
                source_path=src,
                dest_path=final_dest,
                action_type=action.get("action_type", "MOVE"),
                sha256=sha256,
            )
            db.update_staged_status(action_id, "APPLIED")
            if file_id is not None:
                db.update_file_path(file_id, final_dest)
            applied.append(
                {
                    "id": action_id,
                    "source_path": str(src),
                    "dest_path": str(final_dest),
                    "sha256": sha256,
                }
            )
        except Exception as exc:
            db.update_staged_status(action_id, "FAILED")
            errors.append({"id": action_id, "error": str(exc)})

    return {
        "dry_run": False,
        "batch_id": batch_id if applied else None,
        "applied_count": len(applied),
        "error_count": len(errors),
        "applied": applied,
        "errors": errors,
    }


def undo_batch(db: Database, batch_id: str | None = None) -> dict[str, Any]:
    """Roll back all moves in `batch_id` (or the most recent active batch)."""
    target_batch = batch_id or db.get_last_active_batch_id()
    if not target_batch:
        return {"batch_id": None, "restored_count": 0, "errors": []}

    actions = db.get_batch_actions(target_batch, include_undone=False)
    restored: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []

    for entry in actions:
        src_original = Path(entry["source_path"])
        dest_current = Path(entry["dest_path"])
        file_id = int(entry["file_id"]) if entry["file_id"] is not None else None

        if not dest_current.exists():
            errors.append({"id": entry["id"], "error": f"Current file missing: {dest_current}"})
            continue

        try:
            _atomic_move(dest_current, src_original, expected_sha256=entry.get("sha256"))
            _cleanup_empty_parents(dest_current.parent)
            if file_id is not None:
                db.update_file_path(file_id, src_original)
            restored.append({"source_path": str(src_original), "dest_path": str(dest_current)})
        except Exception as exc:
            errors.append({"id": entry["id"], "error": str(exc)})

    if not errors:
        db.mark_batch_undone(target_batch)

    return {
        "batch_id": target_batch,
        "restored_count": len(restored),
        "error_count": len(errors),
        "restored": restored,
        "errors": errors,
    }
