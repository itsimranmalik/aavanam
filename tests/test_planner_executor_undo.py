"""Tests for dry-run planning, atomic apply, byte-for-byte undo, and FTS5 search."""

from __future__ import annotations

import hashlib
from pathlib import Path

from engine.db import Database
from engine.executor import apply_staged_actions, undo_batch
from engine.planner import plan_directory
from engine.scanner import scan_directory


def _snapshot_tree(root: Path) -> dict[str, str]:
    """Capture relative path -> sha256 for every file under `root`."""
    snap: dict[str, str] = {}
    for p in sorted(root.rglob("*")):
        if p.is_file() and ".aavanam" not in p.parts:
            snap[p.relative_to(root).as_posix()] = hashlib.sha256(p.read_bytes()).hexdigest()
    return snap


def test_dry_run_plan_moves_nothing(sample_workspace: Path, tmp_path: Path) -> None:
    before = _snapshot_tree(sample_workspace)
    db_path = tmp_path / "plan.db"

    with Database(db_path) as db:
        scan_directory(sample_workspace, db)
        staged = plan_directory(sample_workspace, db)
        assert len(staged) == 7
        assert db.get_stats()["pending_actions"] == 7

    after = _snapshot_tree(sample_workspace)
    assert before == after


def test_apply_and_exact_undo_rollback(sample_workspace: Path, tmp_path: Path) -> None:
    before = _snapshot_tree(sample_workspace)
    db_path = tmp_path / "apply_undo.db"

    with Database(db_path) as db:
        scan_directory(sample_workspace, db)
        plan_directory(sample_workspace, db)

        apply_res = apply_staged_actions(db, dry_run=False)
        assert apply_res["applied_count"] == 7
        assert apply_res["error_count"] == 0
        assert apply_res["batch_id"] is not None

        # Verify organized paths exist
        assert (sample_workspace / "Media" / "2025" / "07_London_UK" / "2025-07-14_1530_London_UK.jpg").exists()
        assert (sample_workspace / "Documents" / "Mortgage" / "2025" / "2025-03-15_Nationwide_Mortgage.pdf").exists()
        assert (sample_workspace / "Documents" / "Bank Statement" / "2025" / "2025-02-15_Barclays_Bank Statement.pdf").exists()
        assert len(list((sample_workspace / "Duplicates").glob("*.jpg"))) == 1

        # Verify FTS5 search works after apply
        hits = db.search("Nationwide")
        assert len(hits) == 1
        assert hits[0]["category"] == "Mortgage"

        # Undo and verify byte-for-byte restoration
        undo_res = undo_batch(db)
        assert undo_res["restored_count"] == 7
        assert undo_res["error_count"] == 0

    after = _snapshot_tree(sample_workspace)
    assert after == before


def test_collision_handling_in_plan_and_apply(tmp_path: Path, make_jpeg) -> None:
    src = tmp_path / "src"
    out = tmp_path / "out"
    # Two different images with identical EXIF timestamp & GPS
    p1 = make_jpeg(src / "a.jpg", dt_original="2025:08:01 12:00:00")
    p2 = make_jpeg(src / "b.jpg", dt_original="2025:08:01 12:00:00")
    # Make p2 bytes distinct so it's not flagged as duplicate
    p2.write_bytes(p2.read_bytes() + b"\x00")

    with Database(tmp_path / "col.db") as db:
        scan_directory(src, db)
        plan_directory(src, db, output_root=out)
        res = apply_staged_actions(db)
        assert res["applied_count"] == 2

    dest_dir = out / "Media" / "2025" / "08_London_UK"
    assert (dest_dir / "2025-08-01_1200_London_UK.jpg").exists()
    assert (dest_dir / "2025-08-01_1200_London_UK_1.jpg").exists()
