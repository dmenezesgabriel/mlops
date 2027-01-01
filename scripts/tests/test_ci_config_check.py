from __future__ import annotations

from pathlib import Path
from typing import Any

from ci_config_check import (
    AGGREGATE_JOB_ID,
    DEPLOY_JOB_ID,
    SLOW_TEST_JOB_ID,
    check_repository,
    validate_aggregate_needs,
    validate_deploy_job,
    validate_deploy_permissions,
    validate_slow_matrix,
    validate_test_partition,
)

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_partition_accepts_disjoint_cover() -> None:
    assert validate_test_partition(["a", "b", "c"], ["a", "b"], ["c"]) == []


def test_partition_rejects_package_missing_from_both_groups() -> None:
    errors = validate_test_partition(["a", "b", "c"], ["a"], ["c"])
    assert any("missing from fast and slow" in error for error in errors)
    assert any("'b'" in error for error in errors)


def test_partition_rejects_overlap_between_groups() -> None:
    errors = validate_test_partition(["a", "b"], ["a", "b"], ["b"])
    assert any("both fast and slow" in error for error in errors)


def test_partition_rejects_package_outside_packages() -> None:
    errors = validate_test_partition(["a"], ["a"], ["ghost"])
    assert any("outside PACKAGES" in error for error in errors)


def test_partition_rejects_duplicate_package() -> None:
    errors = validate_test_partition(["a", "a"], ["a"], [])
    assert any("more than once" in error for error in errors)


def _slow_workflow(packages: list[str]) -> dict[str, Any]:
    include = [{"package": package} for package in packages]
    return {
        "jobs": {
            SLOW_TEST_JOB_ID: {
                "strategy": {"matrix": {"include": include}},
            }
        }
    }


def test_slow_matrix_accepts_makefile_list() -> None:
    assert validate_slow_matrix(_slow_workflow(["a", "b"]), ["a", "b"]) == []


def test_slow_matrix_rejects_different_list() -> None:
    errors = validate_slow_matrix(_slow_workflow(["a"]), ["a", "b"])
    assert any("differ from Makefile" in error for error in errors)
    assert any("'b'" in error for error in errors)


def test_slow_matrix_rejects_missing_job() -> None:
    errors = validate_slow_matrix({"jobs": {}}, ["a"])
    assert any(SLOW_TEST_JOB_ID in error for error in errors)


def _needs_workflow(job_ids: list[str], needs: object) -> dict[str, Any]:
    jobs: dict[str, Any] = {job_id: {} for job_id in job_ids}
    jobs[AGGREGATE_JOB_ID] = {"needs": needs}
    return {"jobs": jobs}


def test_aggregate_needs_accepts_every_job() -> None:
    workflow = _needs_workflow(["a", "b"], ["a", "b"])
    assert validate_aggregate_needs(workflow) == []


def test_aggregate_needs_rejects_job_missing_from_needs() -> None:
    workflow = _needs_workflow(["a", "b"], ["a"])
    errors = validate_aggregate_needs(workflow)
    assert any("missing jobs" in error for error in errors)
    assert any("'b'" in error for error in errors)


def test_aggregate_needs_rejects_unknown_job() -> None:
    workflow = _needs_workflow(["a"], ["a", "ghost"])
    errors = validate_aggregate_needs(workflow)
    assert any("unknown or self" in error for error in errors)


def test_aggregate_needs_rejects_missing_aggregate_job() -> None:
    errors = validate_aggregate_needs({"jobs": {"a": {}}})
    assert any(AGGREGATE_JOB_ID in error for error in errors)


def test_aggregate_needs_exempts_direct_and_transitive_dependents() -> None:
    workflow = _needs_workflow(["a"], ["a"])
    workflow["jobs"]["direct"] = {"needs": AGGREGATE_JOB_ID}
    workflow["jobs"]["transitive"] = {"needs": ["direct"]}
    assert validate_aggregate_needs(workflow) == []


def test_aggregate_needs_still_requires_unrelated_jobs() -> None:
    workflow = _needs_workflow(["a"], ["a"])
    workflow["jobs"]["direct"] = {"needs": AGGREGATE_JOB_ID}
    workflow["jobs"]["unrelated"] = {}
    errors = validate_aggregate_needs(workflow)
    assert any("missing jobs" in error for error in errors)
    assert any("'unrelated'" in error for error in errors)


def test_aggregate_needs_rejects_dependent_job_listed_in_needs() -> None:
    workflow = _needs_workflow(["a"], ["a"])
    workflow["jobs"]["direct"] = {"needs": AGGREGATE_JOB_ID}
    workflow["jobs"][AGGREGATE_JOB_ID]["needs"] = ["a", "direct"]
    errors = validate_aggregate_needs(workflow)
    assert any("unknown or self" in error for error in errors)
    assert any("'direct'" in error for error in errors)


def _permissions_workflow(jobs: dict[str, Any]) -> dict[str, Any]:
    return {"permissions": {}, "jobs": jobs}


def test_deploy_permissions_accepts_only_deploy_with_write() -> None:
    workflow = _permissions_workflow(
        {
            "build-site": {"permissions": {"contents": "read"}},
            DEPLOY_JOB_ID: {
                "permissions": {
                    "pages": "write",
                    "id-token": "write",
                }
            },
        }
    )
    assert validate_deploy_permissions(workflow) == []


def test_deploy_permissions_rejects_other_job_pages_write() -> None:
    workflow = _permissions_workflow(
        {"build-site": {"permissions": {"pages": "write"}}}
    )
    errors = validate_deploy_permissions(workflow)
    assert any(
        "'build-site'" in error and "pages" in error for error in errors
    )


def test_deploy_permissions_rejects_other_job_id_token_write() -> None:
    workflow = _permissions_workflow(
        {"security": {"permissions": {"id-token": "write"}}}
    )
    errors = validate_deploy_permissions(workflow)
    assert any(
        "'security'" in error and "id-token" in error for error in errors
    )


def test_deploy_permissions_rejects_workflow_write_all() -> None:
    workflow = _permissions_workflow({})
    workflow["permissions"] = "write-all"
    errors = validate_deploy_permissions(workflow)
    assert any("write-all" in error for error in errors)


def test_deploy_job_requires_aggregate_dependency() -> None:
    workflow = _permissions_workflow(
        {DEPLOY_JOB_ID: {"needs": ["build-site"]}}
    )
    errors = validate_deploy_job(workflow)
    assert any(AGGREGATE_JOB_ID in error for error in errors)


def test_deploy_job_accepts_aggregate_dependency() -> None:
    workflow = _permissions_workflow(
        {DEPLOY_JOB_ID: {"needs": [AGGREGATE_JOB_ID, "build-site"]}}
    )
    assert validate_deploy_job(workflow) == []


def test_deploy_job_rejects_missing_deploy_job() -> None:
    errors = validate_deploy_job(_permissions_workflow({}))
    assert any(DEPLOY_JOB_ID in error for error in errors)


def test_repository_configuration_is_valid() -> None:
    assert check_repository(REPO_ROOT) == []
