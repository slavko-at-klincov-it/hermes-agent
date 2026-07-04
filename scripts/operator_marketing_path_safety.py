#!/usr/bin/env python3
"""Shared path safety helpers for marketing live gates."""

from __future__ import annotations

from pathlib import Path


TRUSTED_PLATFORM_SYMLINKS = {
    Path("/var"): Path("/private/var"),
    Path("/tmp"): Path("/private/tmp"),
}


def trusted_platform_symlink(path: Path) -> bool:
    trusted_target = TRUSTED_PLATFORM_SYMLINKS.get(path.expanduser())
    return trusted_target is not None and path.expanduser().resolve(strict=False) == trusted_target


def symlink_component(path: Path) -> Path | None:
    expanded = path.expanduser()
    parts = expanded.parts
    for end_idx in range(1, len(parts) + 1):
        candidate = Path(*parts[:end_idx])
        if candidate.is_symlink():
            if trusted_platform_symlink(candidate):
                continue
            return candidate
    return None
