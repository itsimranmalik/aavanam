"""Tests for cross-platform path sanitization and collision resolution."""

from __future__ import annotations

from pathlib import Path

from engine.sanitizer import (
    resolve_collision,
    sanitize_component,
    sanitize_filename,
    sanitize_relative_path,
)


def test_illegal_windows_chars_removed() -> None:
    dirty = 'report:<2025>*?"|\\/final'
    cleaned = sanitize_filename(dirty + ".pdf")
    for ch in '<>:"/\\|?*':
        assert ch not in cleaned
    assert cleaned.endswith(".pdf")


def test_windows_reserved_names_neutralized() -> None:
    assert sanitize_filename("CON.txt") == "_CON.txt"
    assert sanitize_filename("nul.pdf") == "_nul.pdf"
    assert sanitize_component("COM1") == "_COM1"
    assert sanitize_component("lpt9") == "_lpt9"


def test_trailing_dots_and_spaces_stripped() -> None:
    assert sanitize_component("folder_name. . ") == "folder_name"
    assert sanitize_filename("invoice.. .pdf") == "invoice.pdf"


def test_sanitize_relative_path() -> None:
    rel = sanitize_relative_path(["Documents", "ID/Passport", "CON.pdf"])
    assert rel == Path("Documents") / "ID_Passport" / "_CON.pdf"


def test_resolve_collision_filesystem_and_reserved(tmp_path: Path) -> None:
    existing = tmp_path / "photo.jpg"
    existing.write_bytes(b"a")

    first = resolve_collision(existing)
    assert first == tmp_path / "photo_1.jpg"

    second = resolve_collision(existing, reserved={first})
    assert second == tmp_path / "photo_2.jpg"
