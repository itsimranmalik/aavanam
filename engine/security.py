"""Security, loopback binding, session token, and path-traversal guards for Aavanam."""

from __future__ import annotations

import secrets
from pathlib import Path
from typing import Sequence
from urllib.parse import urlparse

LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


def generate_session_token() -> str:
    """Generate a cryptographically random per-session bearer/CSRF token."""
    return secrets.token_urlsafe(32)


def validate_loopback_host(host: str) -> str:
    """Ensure the API server binds strictly to a loopback address (never 0.0.0.0)."""
    normalized = host.strip().lower()
    if normalized not in LOOPBACK_HOSTS:
        raise ValueError(
            f"Refusing non-loopback bind host '{host}'. "
            "Aavanam API must bind strictly to 127.0.0.1, localhost, or ::1."
        )
    return normalized


def validate_safe_path(target: Path | str, allowed_roots: Sequence[Path | str]) -> Path:
    """Resolve symlinks and verify `target` resides within one of `allowed_roots`.

    Raises PermissionError on path-traversal (`..`) or symlink escapes.
    """
    raw_str = str(target)
    if ".." in Path(raw_str).parts:
        raise PermissionError(f"Path traversal ('..') is not permitted: {target}")

    resolved_target = Path(raw_str).expanduser().resolve()
    for root in allowed_roots:
        resolved_root = Path(root).expanduser().resolve()
        try:
            resolved_target.relative_to(resolved_root)
            return resolved_target
        except ValueError:
            continue

    raise PermissionError(f"Access denied: '{resolved_target}' is outside approved root directories.")


def is_loopback_url(url: str) -> bool:
    """Return True if a URL points strictly to a local loopback host."""
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    return host in LOOPBACK_HOSTS
