#!/usr/bin/env python3
"""Discover git-tracked dependency lock files.

Usage: from dependency_locks import tracked_dependency_locks
"""

from __future__ import annotations

import subprocess
from pathlib import Path

LOCK_FILE_NAMES = frozenset({"uv.lock", "package-lock.json"})
HASH_MARKER = b"--hash=sha256:"


def _tracked_files(root: Path) -> list[str]:
    result = subprocess.run(
        ["git", "ls-files", "-z"],
        cwd=root,
        capture_output=True,
        check=True,
    )
    return [
        entry for entry in result.stdout.decode("utf-8").split("\0") if entry
    ]


def _carries_hashes(path: Path) -> bool:
    return HASH_MARKER in path.read_bytes()


def tracked_dependency_locks(root: Path) -> list[str]:
    """Return git-tracked lockfiles ordered by path."""
    locks: list[str] = []
    for relative_path in _tracked_files(root):
        if Path(relative_path).name in LOCK_FILE_NAMES:
            locks.append(relative_path)
            continue
        if relative_path.endswith(".txt") and _carries_hashes(
            root / relative_path
        ):
            locks.append(relative_path)
    return sorted(locks)
