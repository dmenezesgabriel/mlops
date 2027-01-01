from __future__ import annotations

import os
import subprocess
from pathlib import Path

from site_test_support import commit_files, fake_gh, init_git_repository

REPO_ROOT = Path(__file__).resolve().parents[2]
DETECT_SCRIPT = REPO_ROOT / "scripts" / "detect-site-inputs.sh"


def _run_detect(
    repository: Path,
    tmp_path: Path,
    head: str,
    gh_env: dict[str, str],
) -> str:
    output_file = tmp_path / "github-output"
    output_file.write_text("", encoding="utf-8")
    env = {
        **os.environ,
        **gh_env,
        "GITHUB_OUTPUT": str(output_file),
    }
    result = subprocess.run(
        [str(DETECT_SCRIPT), "push", "0" * 40, "", head],
        cwd=repository,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert result.stdout == ""
    return output_file.read_text(encoding="utf-8").strip()


def _site_then_docs_repository(tmp_path: Path) -> tuple[Path, str, str, str]:
    repository = tmp_path / "repo"
    init_git_repository(repository)
    base = commit_files(repository, {"docs/base.md": "base\n"}, "base")
    site_change = commit_files(
        repository, {"site/page.md": "site change\n"}, "site change"
    )
    docs_only = commit_files(
        repository, {"docs/notes.md": "docs only\n"}, "docs only"
    )
    return repository, base, site_change, docs_only


def _deployments(sha: str) -> list[dict[str, object]]:
    return [{"id": 10, "sha": sha}]


def test_docs_only_push_after_deployed_site_change_is_false(
    tmp_path: Path,
) -> None:
    repository, _, site_change, docs_only = _site_then_docs_repository(
        tmp_path
    )
    gh_env = fake_gh(
        tmp_path,
        _deployments(site_change),
        {10: [{"state": "success"}]},
    )
    assert _run_detect(repository, tmp_path, docs_only, gh_env) == "site=false"


def test_docs_only_push_after_undeployed_site_change_is_true(
    tmp_path: Path,
) -> None:
    repository, base, _, docs_only = _site_then_docs_repository(tmp_path)
    gh_env = fake_gh(
        tmp_path,
        _deployments(base),
        {10: [{"state": "success"}]},
    )
    assert _run_detect(repository, tmp_path, docs_only, gh_env) == "site=true"


def test_api_failure_is_true(tmp_path: Path) -> None:
    repository, _, _, docs_only = _site_then_docs_repository(tmp_path)
    gh_env = fake_gh(tmp_path, [], error=True)
    assert _run_detect(repository, tmp_path, docs_only, gh_env) == "site=true"


def test_no_deployment_is_true(tmp_path: Path) -> None:
    repository, _, _, docs_only = _site_then_docs_repository(tmp_path)
    gh_env = fake_gh(tmp_path, [])
    assert _run_detect(repository, tmp_path, docs_only, gh_env) == "site=true"


def test_unknown_deployed_commit_is_true(tmp_path: Path) -> None:
    repository, _, _, docs_only = _site_then_docs_repository(tmp_path)
    unknown = "f" * 40
    gh_env = fake_gh(
        tmp_path,
        _deployments(unknown),
        {10: [{"state": "success"}]},
    )
    assert _run_detect(repository, tmp_path, docs_only, gh_env) == "site=true"
