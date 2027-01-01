#!/usr/bin/env python3
"""Check that changed hashed image lock files can be installed by uv.

Usage: uv run python scripts/check_changed_image_locks.py
"""

from __future__ import annotations

import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from dependency_locks import tracked_dependency_locks

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT_PATH = "scripts/check_changed_image_locks.py"
# Rechecking every lock when this script changes would add the Flink lock's
# cold-cache dry run (measured at 68 s and 282 MB versus 0.5-3.2 s for each
# other lock). It is still checked whenever its own file changes.
SKIPPED_ON_SCRIPT_CHANGE = frozenset(
    {"projects/electricity_price_streaming/docker/flink/requirements.txt"}
)
UNIVERSAL_PLATFORMS = (
    "x86_64-manylinux_2_28",
    "aarch64-manylinux_2_28",
)
PYTHON_VERSION_PATTERN = re.compile(r"--python-version\s+(\S+)")
PYTHON_PLATFORM_PATTERN = re.compile(r"--python-platform\s+(\S+)")
UNIVERSAL_PATTERN = re.compile(r"--universal\b")


class GitHistoryError(RuntimeError):
    """HEAD^1 could not be resolved or diffed."""


class LockHeaderError(ValueError):
    """A lock's generated header lacks required uv options."""


@dataclass(frozen=True)
class LockTarget:
    path: str
    python_version: str
    platforms: tuple[str, ...]


@dataclass(frozen=True)
class UvResult:
    succeeded: bool
    output: str


@dataclass(frozen=True)
class FailedCheck:
    target: LockTarget
    platform: str
    result: UvResult


class UvChecker(Protocol):
    def check(
        self, root: Path, target: LockTarget, platform: str
    ) -> UvResult: ...


class UvDryRun:
    """Run a hashed dry-run install into a temporary target directory."""

    def check(self, root: Path, target: LockTarget, platform: str) -> UvResult:
        lock_path = root / target.path
        with tempfile.TemporaryDirectory(
            prefix="mlops-image-lock-dry-run-"
        ) as target_directory:
            command = [
                "uv",
                "--no-config",
                "pip",
                "install",
                "--dry-run",
                "--target",
                target_directory,
                "--require-hashes",
                "--python-version",
                target.python_version,
                "--python-platform",
                platform,
                "-r",
                lock_path.name,
            ]
            result = subprocess.run(
                command,
                cwd=lock_path.parent,
                capture_output=True,
                text=True,
            )
        output = "\n".join(
            part.strip()
            for part in (result.stdout, result.stderr)
            if part.strip()
        )
        return UvResult(result.returncode == 0, output)


def _run_git(root: Path, arguments: list[str]) -> str:
    result = subprocess.run(
        ["git", *arguments],
        cwd=root,
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout


def _resolve_parent(root: Path) -> str:
    try:
        return _run_git(root, ["rev-parse", "--verify", "HEAD^1"]).strip()
    except subprocess.CalledProcessError as error:
        detail = error.stderr.strip() or "no parent commit"
        raise GitHistoryError(
            f"cannot resolve HEAD^1 in git checkout: {detail}; expected two "
            "commits of history (CI checkout uses fetch-depth: 2)"
        ) from error


def changed_paths(root: Path) -> list[str]:
    """Return paths added, modified, or renamed between HEAD^1 and HEAD."""
    parent = _resolve_parent(root)
    diff = _run_git(
        root,
        ["diff", "--name-only", "--diff-filter=ACMR", parent, "HEAD"],
    )
    return [line for line in diff.splitlines() if line]


def _header_text(path: Path) -> str:
    lines: list[str] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.startswith("#"):
            break
        lines.append(line)
    return "\n".join(lines)


def _header_platforms(header: str, lock_path: str) -> tuple[str, ...]:
    platform_match = PYTHON_PLATFORM_PATTERN.search(header)
    if platform_match is not None:
        return (platform_match.group(1),)
    if UNIVERSAL_PATTERN.search(header) is not None:
        return UNIVERSAL_PLATFORMS
    raise LockHeaderError(
        f"{lock_path}: generated header has no --python-platform or "
        "--universal"
    )


def build_lock_target(root: Path, lock_path: str) -> LockTarget:
    header = _header_text(root / lock_path)
    version_match = PYTHON_VERSION_PATTERN.search(header)
    if version_match is None:
        raise LockHeaderError(
            f"{lock_path}: generated header has no --python-version"
        )
    platforms = _header_platforms(header, lock_path)
    return LockTarget(lock_path, version_match.group(1), platforms)


def select_lock_targets(root: Path, changed: list[str]) -> list[LockTarget]:
    """Select changed hashed .txt locks, plus all but Flink on script change."""
    tracked_txt_locks = {
        lock
        for lock in tracked_dependency_locks(root)
        if lock.endswith(".txt")
    }
    selected = tracked_txt_locks & set(changed)
    if SCRIPT_PATH in changed:
        selected |= tracked_txt_locks - SKIPPED_ON_SCRIPT_CHANGE
    return [build_lock_target(root, path) for path in sorted(selected)]


def _selected_targets(root: Path) -> list[LockTarget]:
    return select_lock_targets(root, changed_paths(root))


def check_target(
    root: Path, target: LockTarget, uv_checker: UvChecker
) -> list[tuple[str, UvResult]]:
    return [
        (platform, uv_checker.check(root, target, platform))
        for platform in target.platforms
    ]


def _record_target_result(
    target: LockTarget, outcomes: list[tuple[str, UvResult]]
) -> list[FailedCheck]:
    summary = ", ".join(
        f"{platform} {'ok' if result.succeeded else 'FAILED'}"
        for platform, result in outcomes
    )
    print(f"{target.path} (Python {target.python_version}): {summary}")
    return [
        FailedCheck(target, platform, result)
        for platform, result in outcomes
        if not result.succeeded
    ]


def _print_failures(failures: list[FailedCheck]) -> None:
    for failure in failures:
        target = failure.target
        print(
            f"Image lock check failed: {target.path} "
            f"(Python {target.python_version}, {failure.platform})",
            file=sys.stderr,
        )
        if failure.result.output:
            print(failure.result.output, file=sys.stderr)


def main(
    root: Path = REPO_ROOT,
    uv_checker: UvChecker | None = None,
) -> int:
    try:
        targets = _selected_targets(root)
    except (GitHistoryError, LockHeaderError) as error:
        print(f"Image lock check failed: {error}", file=sys.stderr)
        return 1
    if not targets:
        print("Image lock check passed: no changed hashed image locks")
        return 0
    checker = uv_checker or UvDryRun()
    failures: list[FailedCheck] = []
    for target in targets:
        outcomes = check_target(root, target, checker)
        failures += _record_target_result(target, outcomes)
    if not failures:
        return 0
    _print_failures(failures)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
