"""Cross-platform filename and path sanitizer with collision resolution."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Iterable

# Characters forbidden on Windows (and unsafe across platforms)
_ILLEGAL_CHARS_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_MULTI_UNDERSCORE_RE = re.compile(r"_+")

# Windows reserved device names (case-insensitive)
_WINDOWS_RESERVED_NAMES = frozenset(
    {
        "CON",
        "PRN",
        "AUX",
        "NUL",
        *(f"COM{i}" for i in range(1, 10)),
        *(f"LPT{i}" for i in range(1, 10)),
    }
)


def sanitize_component(component: str, replacement: str = "_", max_length: int = 200) -> str:
    """Sanitize a single path component (folder name or filename) for Windows/macOS/Linux.

    Replaces illegal characters, strips trailing dots/spaces, neutralizes Windows
    reserved device names, and collapses repeated replacement characters.
    """
    if not component:
        return "unnamed"

    cleaned = _ILLEGAL_CHARS_RE.sub(replacement, component)
    if replacement:
        cleaned = _MULTI_UNDERSCORE_RE.sub(replacement, cleaned)

    # Strip leading/trailing whitespace and trailing dots/spaces (Windows rule)
    cleaned = cleaned.strip().rstrip(". ")

    if not cleaned:
        return "unnamed"

    # Check Windows reserved names against the stem before the first dot
    stem, dot, rest = cleaned.partition(".")
    if stem.upper() in _WINDOWS_RESERVED_NAMES:
        stem = f"_{stem}"
        cleaned = f"{stem}{dot}{rest}" if dot else stem

    # Enforce reasonable max length while preserving extension if present
    if len(cleaned) > max_length:
        if "." in cleaned and not cleaned.startswith("."):
            p = Path(cleaned)
            ext = p.suffix[:20]
            base = p.stem[: max_length - len(ext)].rstrip(". ")
            cleaned = f"{base}{ext}" if base else f"unnamed{ext}"
        else:
            cleaned = cleaned[:max_length].rstrip(". ")

    return cleaned or "unnamed"


def sanitize_filename(filename: str, replacement: str = "_") -> str:
    """Sanitize a filename while preserving its extension cleanly."""
    if not filename or filename in {".", ".."}:
        return "unnamed"

    # Handle dotfiles or normal files
    p = Path(filename)
    ext = p.suffix
    stem = p.stem

    if not stem and ext:
        # e.g. ".gitignore"
        return sanitize_component(filename, replacement=replacement)

    clean_stem = sanitize_component(stem, replacement=replacement)
    clean_ext = _ILLEGAL_CHARS_RE.sub("", ext).rstrip(". ") if ext else ""
    if clean_ext and not clean_ext.startswith("."):
        clean_ext = f".{clean_ext}"

    return f"{clean_stem}{clean_ext}"


def sanitize_relative_path(parts: Iterable[str], is_file: bool = True) -> Path:
    """Sanitize a sequence of relative path components into a cross-platform Path."""
    part_list = [p for p in parts if p not in ("", ".", "..")]
    if not part_list:
        return Path("unnamed")

    sanitized: list[str] = []
    for idx, part in enumerate(part_list):
        if is_file and idx == len(part_list) - 1:
            sanitized.append(sanitize_filename(part))
        else:
            sanitized.append(sanitize_component(part))
    return Path(*sanitized)


def resolve_collision(target: Path, reserved: set[Path] | None = None) -> Path:
    """Return a non-colliding Path by appending `_1`, `_2`, etc. before the suffix.

    Checks both the filesystem (`target.exists()`) and an optional `reserved` set
    of already-planned destination paths.
    """
    reserved_norm = {p.resolve() if p.is_absolute() else p for p in (reserved or set())}

    def _is_taken(candidate: Path) -> bool:
        norm = candidate.resolve() if candidate.is_absolute() else candidate
        return candidate.exists() or norm in reserved_norm

    if not _is_taken(target):
        return target

    parent = target.parent
    stem = target.stem
    suffix = target.suffix
    counter = 1
    while True:
        candidate = parent / f"{stem}_{counter}{suffix}"
        if not _is_taken(candidate):
            return candidate
        counter += 1
