"""Shared fakes and temporary git helpers for script tests."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any

_FAKE_GH = """#!/usr/bin/env python3
import os
import sys
from pathlib import Path

if os.environ.get("FAKE_GH_MODE") == "error":
    print("simulated GitHub API failure", file=sys.stderr)
    raise SystemExit(1)

endpoint = sys.argv[2]
directory = Path(os.environ["FAKE_GH_DIR"])
if "/statuses" in endpoint:
    deployment_id = endpoint.split("/deployments/")[1].split("/")[0]
    path = directory / f"statuses-{deployment_id}.json"
else:
    path = directory / "deployments.json"
sys.stdout.write(path.read_text(encoding="utf-8"))
"""


def fake_gh(
    tmp_path: Path,
    deployments: list[dict[str, Any]],
    statuses: dict[int, list[dict[str, Any]]] | None = None,
    error: bool = False,
) -> dict[str, str]:
    """Create a fake gh API command and return env pointing at its fixtures."""
    fixture_dir = tmp_path / "gh-fixtures"
    fixture_dir.mkdir(exist_ok=True)
    (fixture_dir / "deployments.json").write_text(
        json.dumps(deployments), encoding="utf-8"
    )
    for deployment_id, states in (statuses or {}).items():
        (fixture_dir / f"statuses-{deployment_id}.json").write_text(
            json.dumps(states), encoding="utf-8"
        )
    bin_dir = tmp_path / "fake-bin"
    bin_dir.mkdir(exist_ok=True)
    gh = bin_dir / "gh"
    gh.write_text(_FAKE_GH, encoding="utf-8")
    gh.chmod(0o755)
    env = {
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "FAKE_GH_DIR": str(fixture_dir),
        "FAKE_GH_MODE": "error" if error else "ok",
        "GITHUB_REPOSITORY": "owner/repo",
        "GH_TOKEN": "fake-token",
    }
    return env


def git(repository: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", *args],
        cwd=repository,
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout.strip()


def init_git_repository(repository: Path) -> None:
    repository.mkdir(parents=True, exist_ok=True)
    git(repository, "init", "-q", "-b", "master")
    git(repository, "config", "user.email", "test@example.com")
    git(repository, "config", "user.name", "Test User")


def commit_files(repository: Path, files: dict[str, str], message: str) -> str:
    for relative_path, content in files.items():
        path = repository / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    git(repository, "add", "-A")
    git(repository, "commit", "-q", "-m", message)
    return git(repository, "rev-parse", "HEAD")
