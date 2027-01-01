#!/usr/bin/env python3
"""Fail CI when test groups, the slow matrix, or aggregate needs drift.

Usage: uv run python scripts/ci_config_check.py
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
WORKFLOW_PATH = REPO_ROOT / ".github" / "workflows" / "ci.yml"
AGGREGATE_JOB_ID = "ci-result"
SLOW_TEST_JOB_ID = "test-slow"


def read_make_test_groups(root: Path) -> dict[str, list[str]]:
    result = subprocess.run(
        ["make", "--no-print-directory", "print-test-groups"],
        cwd=root,
        capture_output=True,
        text=True,
        check=True,
    )
    groups: dict[str, list[str]] = {}
    for line in result.stdout.splitlines():
        key, separator, value = line.partition("=")
        if separator:
            groups[key] = value.split()
    return groups


def _list_duplicates(values: list[str]) -> list[str]:
    seen: set[str] = set()
    duplicates: set[str] = set()
    for value in values:
        if value in seen:
            duplicates.add(value)
        seen.add(value)
    return sorted(duplicates)


def validate_test_partition(
    packages: list[str], fast: list[str], slow: list[str]
) -> list[str]:
    errors: list[str] = []
    missing = sorted(set(packages) - set(fast) - set(slow))
    if missing:
        errors.append(
            f"test packages missing from fast and slow groups: {missing}"
        )
    overlap = sorted(set(fast) & set(slow))
    if overlap:
        errors.append(f"test packages in both fast and slow groups: {overlap}")
    unexpected = sorted((set(fast) | set(slow)) - set(packages))
    if unexpected:
        errors.append(
            f"test groups list packages outside PACKAGES: {unexpected}"
        )
    duplicates = sorted(
        set(
            _list_duplicates(packages)
            + _list_duplicates(fast)
            + _list_duplicates(slow)
        )
    )
    if duplicates:
        errors.append(f"test packages listed more than once: {duplicates}")
    return errors


def _matrix_packages(job: dict[str, Any]) -> list[str] | None:
    matrix = job.get("strategy", {}).get("matrix", {})
    include = matrix.get("include")
    if isinstance(include, list):
        packages: list[str] = []
        for entry in include:
            if not isinstance(entry, dict) or "package" not in entry:
                return None
            packages.append(str(entry["package"]))
        return packages
    values = matrix.get("package")
    if isinstance(values, list):
        return [str(value) for value in values]
    return None


def validate_slow_matrix(
    workflow: dict[str, Any], slow: list[str]
) -> list[str]:
    job = workflow.get("jobs", {}).get(SLOW_TEST_JOB_ID)
    if job is None:
        return [
            f"job {SLOW_TEST_JOB_ID!r} not found in {WORKFLOW_PATH.name}; "
            "expected the slow-test matrix job"
        ]
    matrix_packages = _matrix_packages(job)
    if matrix_packages is None:
        return [
            f"job {SLOW_TEST_JOB_ID!r} has no package matrix; "
            f"expected packages {slow!r}"
        ]
    if matrix_packages != slow:
        return [
            f"{SLOW_TEST_JOB_ID} matrix packages {matrix_packages!r} differ "
            f"from Makefile SLOW_TEST_PACKAGES {slow!r}"
        ]
    return []


def _normalize_needs(raw_needs: object) -> list[str] | None:
    if isinstance(raw_needs, str):
        return [raw_needs]
    if isinstance(raw_needs, list):
        return [str(item) for item in raw_needs]
    if raw_needs is None:
        return []
    return None


def validate_aggregate_needs(workflow: dict[str, Any]) -> list[str]:
    jobs = workflow.get("jobs", {})
    aggregate = jobs.get(AGGREGATE_JOB_ID)
    if aggregate is None:
        return [f"aggregate job {AGGREGATE_JOB_ID!r} not found"]
    needs = _normalize_needs(aggregate.get("needs"))
    if needs is None:
        return [
            f"aggregate job {AGGREGATE_JOB_ID!r} has malformed needs: "
            f"{aggregate.get('needs')!r}"
        ]
    expected = [job_id for job_id in jobs if job_id != AGGREGATE_JOB_ID]
    errors: list[str] = []
    missing = sorted(set(expected) - set(needs))
    if missing:
        errors.append(
            f"{AGGREGATE_JOB_ID} needs is missing jobs: {missing}; "
            f"expected {expected!r}"
        )
    extra = sorted(set(needs) - set(expected))
    if extra:
        errors.append(
            f"{AGGREGATE_JOB_ID} needs references unknown or self jobs: "
            f"{extra}; expected {expected!r}"
        )
    duplicates = _list_duplicates(needs)
    if duplicates:
        errors.append(
            f"{AGGREGATE_JOB_ID} needs lists duplicate jobs: {duplicates}"
        )
    return errors


def check_repository(root: Path = REPO_ROOT) -> list[str]:
    groups = read_make_test_groups(root)
    expected_keys = ["packages", "fast", "slow"]
    missing_keys = [key for key in expected_keys if key not in groups]
    if missing_keys:
        return [
            f"make print-test-groups output missing {missing_keys}; "
            f"expected keys {expected_keys!r}"
        ]
    workflow_path = root / ".github" / "workflows" / "ci.yml"
    workflow = yaml.safe_load(workflow_path.read_text(encoding="utf-8"))
    errors = validate_test_partition(
        groups["packages"], groups["fast"], groups["slow"]
    )
    errors += validate_slow_matrix(workflow, groups["slow"])
    errors += validate_aggregate_needs(workflow)
    return errors


def main() -> int:
    errors = check_repository(REPO_ROOT)
    if not errors:
        print(
            "CI config check passed: test groups, slow matrix, and "
            "aggregate needs are in sync"
        )
        return 0
    for error in errors:
        print(f"CI config check failed: {error}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
