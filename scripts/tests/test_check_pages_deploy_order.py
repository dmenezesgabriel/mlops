from __future__ import annotations

import os
import subprocess
from pathlib import Path

from site_test_support import commit_files, fake_gh, git, init_git_repository

REPO_ROOT = Path(__file__).resolve().parents[2]
GUARD_SCRIPT = REPO_ROOT / "scripts" / "check-pages-deploy-order.sh"
LATEST_SCRIPT = REPO_ROOT / "scripts" / "latest-deployed-commit.sh"


def _run_guard(
    repository: Path,
    tmp_path: Path,
    head: str,
    gh_env: dict[str, str],
) -> tuple[int, str, str, str]:
    output_file = tmp_path / "github-output"
    output_file.write_text("", encoding="utf-8")
    env = {
        **os.environ,
        **gh_env,
        "GITHUB_OUTPUT": str(output_file),
    }
    result = subprocess.run(
        [str(GUARD_SCRIPT), head],
        cwd=repository,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    output = output_file.read_text(encoding="utf-8").strip()
    return result.returncode, output, result.stdout, result.stderr


def _history(tmp_path: Path) -> tuple[Path, str, str, str, str]:
    repository = tmp_path / "repo"
    init_git_repository(repository)
    base = commit_files(repository, {"file.txt": "base\n"}, "base")
    current = commit_files(repository, {"file.txt": "current\n"}, "current")
    newer = commit_files(repository, {"file.txt": "newer\n"}, "newer")
    tree = git(repository, "rev-parse", f"{base}^{{tree}}")
    unrelated = git(repository, "commit-tree", tree, "-m", "unrelated root")
    return repository, base, current, newer, unrelated


def _deployments(sha: str) -> list[dict[str, object]]:
    return [{"id": 10, "sha": sha}]


def test_ancestor_deployment_is_allowed(tmp_path: Path) -> None:
    repository, base, current, _, _ = _history(tmp_path)
    gh_env = fake_gh(
        tmp_path, _deployments(base), {10: [{"state": "success"}]}
    )
    code, output, stdout, _ = _run_guard(repository, tmp_path, current, gh_env)
    assert code == 0
    assert output == "deploy=true"
    assert "ancestor" in stdout


def test_equal_deployment_is_allowed(tmp_path: Path) -> None:
    repository, _, current, _, _ = _history(tmp_path)
    gh_env = fake_gh(
        tmp_path, _deployments(current), {10: [{"state": "success"}]}
    )
    code, output, _, _ = _run_guard(repository, tmp_path, current, gh_env)
    assert code == 0
    assert output == "deploy=true"


def test_newer_deployment_is_skipped(tmp_path: Path) -> None:
    repository, _, current, newer, _ = _history(tmp_path)
    gh_env = fake_gh(
        tmp_path, _deployments(newer), {10: [{"state": "success"}]}
    )
    code, output, stdout, _ = _run_guard(repository, tmp_path, current, gh_env)
    assert code == 0
    assert output == "deploy=false"
    assert "newer" in stdout


def test_unrelated_deployment_is_skipped(tmp_path: Path) -> None:
    repository, _, current, _, unrelated = _history(tmp_path)
    gh_env = fake_gh(
        tmp_path, _deployments(unrelated), {10: [{"state": "success"}]}
    )
    code, output, stdout, _ = _run_guard(repository, tmp_path, current, gh_env)
    assert code == 0
    assert output == "deploy=false"
    assert "unrelated" in stdout


def test_no_deployment_is_allowed(tmp_path: Path) -> None:
    repository, _, current, _, _ = _history(tmp_path)
    gh_env = fake_gh(tmp_path, [])
    code, output, stdout, _ = _run_guard(repository, tmp_path, current, gh_env)
    assert code == 0
    assert output == "deploy=true"
    assert "No successful github-pages deployment" in stdout


def test_api_failure_fails_closed(tmp_path: Path) -> None:
    repository, _, current, _, _ = _history(tmp_path)
    gh_env = fake_gh(tmp_path, [], error=True)
    code, output, _, stderr = _run_guard(repository, tmp_path, current, gh_env)
    assert code != 0
    assert output == ""
    assert "failing closed" in stderr


def test_latest_deployed_commit_skips_failed_newer_deployment(
    tmp_path: Path,
) -> None:
    repository, base, _, newer, _ = _history(tmp_path)
    gh_env = fake_gh(
        tmp_path,
        [{"id": 20, "sha": newer}, {"id": 10, "sha": base}],
        {
            20: [{"state": "failure"}],
            10: [{"state": "inactive"}, {"state": "success"}],
        },
    )
    env = {**os.environ, **gh_env}
    result = subprocess.run(
        [str(LATEST_SCRIPT)],
        cwd=repository,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert result.stdout.strip() == base
