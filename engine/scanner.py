"""Recursive folder walker and SHA-256 duplicate detector."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from engine.db import Database

IMAGE_EXTENSIONS = frozenset(
    {".jpg", ".jpeg", ".png", ".heic", ".heif", ".webp", ".tiff", ".tif", ".bmp", ".gif"}
)
VIDEO_EXTENSIONS = frozenset({".mp4", ".mov", ".avi", ".mkv", ".m4v", ".3gp", ".webm"})
MEDIA_EXTENSIONS = IMAGE_EXTENSIONS | VIDEO_EXTENSIONS
DOCUMENT_EXTENSIONS = frozenset({".pdf", ".txt", ".md", ".csv", ".doc", ".docx", ".rtf", ".odt"})

DEFAULT_IGNORE_DIRS = frozenset({".git", ".venv", "venv", "__pycache__", "node_modules", ".aavanam"})


def classify_file_type(path: Path) -> str:
    """Return high-level file type: 'media', 'document', or 'other'."""
    ext = path.suffix.lower()
    if ext in MEDIA_EXTENSIONS:
        return "media"
    if ext in DOCUMENT_EXTENSIONS:
        return "document"
    return "other"


def compute_partial_hash(path: Path, chunk_size: int = 65536) -> str:
    """Compute a fast partial hash using file size + first and last chunks."""
    size = path.stat().st_size
    h = hashlib.sha256()
    h.update(str(size).encode("utf-8"))
    with path.open("rb") as f:
        head = f.read(chunk_size)
        h.update(head)
        if size > chunk_size:
            f.seek(max(0, size - chunk_size))
            tail = f.read(chunk_size)
            h.update(tail)
    return h.hexdigest()


def compute_sha256(path: Path, buffer_size: int = 1024 * 1024) -> str:
    """Compute the full SHA-256 hex digest of a file."""
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(buffer_size):
            h.update(chunk)
    return h.hexdigest()


def scan_directory(
    root: Path | str,
    db: Database,
    ignore_dirs: set[str] | frozenset[str] | None = None,
) -> list[dict[str, Any]]:
    """Recursively scan `root`, index files in SQLite, and flag exact duplicates."""
    root_path = Path(root).resolve()
    if not root_path.exists() or not root_path.is_dir():
        raise FileNotFoundError(f"Scan directory does not exist: {root_path}")

    ignored = set(DEFAULT_IGNORE_DIRS)
    if ignore_dirs:
        ignored.update(ignore_dirs)

    scanned: list[dict[str, Any]] = []
    # Track first seen sha256 -> file_id in this DB
    seen_hashes: dict[str, int] = {}

    for item in sorted(root_path.rglob("*")):
        if any(part in ignored for part in item.relative_to(root_path).parts):
            continue
        if not item.is_file():
            continue

        stat = item.stat()
        file_type = classify_file_type(item)
        partial_hash = compute_partial_hash(item)
        sha256 = compute_sha256(item)

        is_duplicate = False
        duplicate_of: int | None = None

        if sha256 in seen_hashes:
            is_duplicate = True
            duplicate_of = seen_hashes[sha256]
        else:
            existing = db.get_file_by_sha256(sha256)
            if existing is not None and Path(existing["path"]).resolve() != item.resolve():
                is_duplicate = True
                duplicate_of = int(existing["id"])

        file_id = db.upsert_file(
            path=item,
            name=item.name,
            extension=item.suffix.lower(),
            size=stat.st_size,
            mtime=stat.st_mtime,
            sha256=sha256,
            partial_hash=partial_hash,
            file_type=file_type,
            is_duplicate=is_duplicate,
            duplicate_of=duplicate_of,
        )

        if not is_duplicate and sha256 not in seen_hashes:
            seen_hashes[sha256] = file_id

        scanned.append(
            {
                "id": file_id,
                "path": str(item),
                "name": item.name,
                "file_type": file_type,
                "size": stat.st_size,
                "sha256": sha256,
                "is_duplicate": is_duplicate,
                "duplicate_of": duplicate_of,
            }
        )

    return scanned
