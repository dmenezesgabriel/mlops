from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = yaml.safe_load(
    (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(
        encoding="utf-8"
    )
)
JOB_IDS = [
    "detect-site-inputs",
    "quality",
    "test-slow",
    "security",
    "build-site",
    "site-smoke",
    "spec-framework",
    "conventional-commits",
]


def _decision_script() -> str:
    steps = WORKFLOW["jobs"]["ci-result"]["steps"]
    for step in steps:
        if "NEEDS_JSON" not in step.get("env", {}):
            continue
        return str(step["run"])
    raise AssertionError("ci-result job has no step passing NEEDS_JSON")


def _needs(
    site: str | None, results: dict[str, str] | None = None
) -> dict[str, Any]:
    overrides = results or {}
    needs: dict[str, Any] = {}
    for job_id in JOB_IDS:
        outputs = (
            {"site": site}
            if job_id == "detect-site-inputs" and site is not None
            else {}
        )
        needs[job_id] = {
            "result": overrides.get(job_id, "success"),
            "outputs": outputs,
        }
    return needs


def _run_decision(
    needs: dict[str, Any], event: str = "pull_request"
) -> subprocess.CompletedProcess[str]:
    environment = {
        **os.environ,
        "NEEDS_JSON": json.dumps(needs),
        "EVENT_NAME": event,
    }
    return subprocess.run(
        ["bash", "-e", "-c", _decision_script()],
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )


def test_all_success_passes() -> None:
    result = _run_decision(_needs("true"))
    assert result.returncode == 0, result.stdout + result.stderr


def test_docs_only_pr_with_site_jobs_skipped_passes() -> None:
    needs = _needs("false", {"build-site": "skipped", "site-smoke": "skipped"})
    result = _run_decision(needs, event="pull_request")
    assert result.returncode == 0, result.stdout + result.stderr


def test_site_true_with_site_jobs_skipped_fails() -> None:
    needs = _needs("true", {"build-site": "skipped", "site-smoke": "skipped"})
    result = _run_decision(needs, event="pull_request")
    assert result.returncode != 0
    assert "build-site" in result.stdout
    assert "site-smoke" in result.stdout


def test_missing_site_output_with_site_jobs_skipped_fails() -> None:
    needs = _needs(None, {"build-site": "skipped", "site-smoke": "skipped"})
    result = _run_decision(needs, event="pull_request")
    assert result.returncode != 0
    assert "build-site" in result.stdout
    assert "site-smoke" in result.stdout


def test_empty_site_output_with_site_jobs_skipped_fails() -> None:
    needs = _needs("", {"build-site": "skipped", "site-smoke": "skipped"})
    result = _run_decision(needs, event="pull_request")
    assert result.returncode != 0
    assert "build-site" in result.stdout
    assert "site-smoke" in result.stdout


def test_unknown_site_output_with_site_jobs_skipped_fails() -> None:
    needs = _needs("True", {"build-site": "skipped", "site-smoke": "skipped"})
    result = _run_decision(needs, event="pull_request")
    assert result.returncode != 0
    assert "build-site" in result.stdout
    assert "site-smoke" in result.stdout


def test_build_site_failed_and_site_smoke_skipped_fails() -> None:
    needs = _needs("true", {"build-site": "failure", "site-smoke": "skipped"})
    result = _run_decision(needs, event="pull_request")
    assert result.returncode != 0
    assert "build-site" in result.stdout
    assert "site-smoke" in result.stdout


def test_failed_matrix_leg_fails() -> None:
    result = _run_decision(
        _needs("true", {"test-slow": "failure"}), event="pull_request"
    )
    assert result.returncode != 0
    assert "test-slow" in result.stdout


def test_cancelled_or_timed_out_job_fails() -> None:
    # GitHub reports a job exceeding timeout-minutes as cancelled.
    result = _run_decision(
        _needs("true", {"quality": "cancelled"}), event="pull_request"
    )
    assert result.returncode != 0
    assert "quality" in result.stdout


def test_push_with_conventional_commits_skipped_passes() -> None:
    needs = _needs(
        "false",
        {
            "build-site": "skipped",
            "site-smoke": "skipped",
            "conventional-commits": "skipped",
        },
    )
    result = _run_decision(needs, event="push")
    assert result.returncode == 0, result.stdout + result.stderr


def test_pr_with_conventional_commits_skipped_fails() -> None:
    needs = _needs(
        "false",
        {
            "build-site": "skipped",
            "site-smoke": "skipped",
            "conventional-commits": "skipped",
        },
    )
    result = _run_decision(needs, event="pull_request")
    assert result.returncode != 0
    assert "conventional-commits" in result.stdout


def test_detect_job_failed_fails() -> None:
    needs = _needs(
        "false",
        {
            "detect-site-inputs": "failure",
            "build-site": "skipped",
            "site-smoke": "skipped",
        },
    )
    result = _run_decision(needs, event="pull_request")
    assert result.returncode != 0
    assert "detect-site-inputs" in result.stdout


def test_unknown_result_fails() -> None:
    result = _run_decision(
        _needs("true", {"security": "neutral"}),
        event="pull_request",
    )
    assert result.returncode != 0
    assert "security" in result.stdout


def test_missing_result_fails() -> None:
    needs = _needs("true")
    del needs["quality"]["result"]
    result = _run_decision(needs, event="pull_request")
    assert result.returncode != 0
    assert "quality" in result.stdout


def test_unexpected_skip_fails() -> None:
    result = _run_decision(
        _needs("true", {"quality": "skipped"}), event="pull_request"
    )
    assert result.returncode != 0
    assert "quality" in result.stdout
