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
    validate_lock_coverage,
    validate_slow_matrix,
    validate_test_partition,
    validate_workflow_lock_coverage,
)
from dependency_locks import tracked_dependency_locks
from site_test_support import commit_files, init_git_repository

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


def _lock_coverage_inputs() -> tuple[list[str], list[str], dict[str, str]]:
    tracked = [
        "uv.lock",
        "requirements/telco.txt",
        "requirements/unscanned.txt",
    ]
    osv = ["uv.lock", "requirements.txt:requirements/telco.txt"]
    unscanned = {"requirements/unscanned.txt": "G-357: cannot fix"}
    return tracked, osv, unscanned


def test_lock_coverage_accepts_covered_and_unscanned_locks() -> None:
    tracked, osv, unscanned = _lock_coverage_inputs()
    assert validate_lock_coverage(tracked, osv, unscanned) == []


def test_lock_coverage_rejects_tracked_lock_missing_from_lists() -> None:
    tracked, osv, unscanned = _lock_coverage_inputs()
    tracked = tracked + ["requirements/new.txt"]
    errors = validate_lock_coverage(tracked, osv, unscanned)
    assert any(
        "missing from osv_lockfiles and UNSCANNED_LOCKS" in error
        and "requirements/new.txt" in error
        for error in errors
    )


def test_lock_coverage_rejects_stale_osv_entry() -> None:
    tracked, osv, unscanned = _lock_coverage_inputs()
    osv = osv + ["requirements/deleted.txt"]
    errors = validate_lock_coverage(tracked, osv, unscanned)
    assert any(
        "osv_lockfiles entries have no tracked lock file" in error
        and "requirements/deleted.txt" in error
        for error in errors
    )


def test_lock_coverage_rejects_stale_unscanned_entry() -> None:
    tracked, osv, unscanned = _lock_coverage_inputs()
    unscanned = {
        **unscanned,
        "requirements/deleted.txt": "G-357: cannot fix",
    }
    errors = validate_lock_coverage(tracked, osv, unscanned)
    assert any(
        "UNSCANNED_LOCKS entries have no tracked lock file" in error
        and "requirements/deleted.txt" in error
        for error in errors
    )


def test_lock_coverage_rejects_lock_in_both_lists() -> None:
    tracked, osv, unscanned = _lock_coverage_inputs()
    unscanned = {**unscanned, "uv.lock": "G-357: cannot fix"}
    errors = validate_lock_coverage(tracked, osv, unscanned)
    assert any(
        "both osv_lockfiles and UNSCANNED_LOCKS" in error
        and "uv.lock" in error
        for error in errors
    )


def test_lock_coverage_rejects_duplicate_osv_entry() -> None:
    tracked, osv, unscanned = _lock_coverage_inputs()
    osv = osv + ["requirements.txt:uv.lock"]
    errors = validate_lock_coverage(tracked, osv, unscanned)
    assert any(
        "duplicate locks" in error and "uv.lock" in error for error in errors
    )


def test_lock_coverage_rejects_unscanned_entry_without_reason() -> None:
    tracked, osv, unscanned = _lock_coverage_inputs()
    unscanned = {**unscanned, "requirements/unscanned.txt": "  "}
    errors = validate_lock_coverage(tracked, osv, unscanned)
    assert any(
        "UNSCANNED_LOCKS entries have no reason" in error
        and "requirements/unscanned.txt" in error
        for error in errors
    )


def test_workflow_lock_coverage_requires_osv_lockfiles_value() -> None:
    errors = validate_workflow_lock_coverage(
        {"jobs": {"security": {"with": {}}}},
        ["uv.lock"],
        {},
    )
    assert any(
        "security.yml" in error and "osv_lockfiles" in error
        for error in errors
    )


def test_tracked_dependency_locks_derive_from_git(tmp_path: Path) -> None:
    repository = tmp_path / "repo"
    init_git_repository(repository)
    commit_files(
        repository,
        {
            "uv.lock": "version = 1\n",
            "app/package-lock.json": "{}\n",
            "requirements/locked.txt": "pkg==1 \\\n    --hash=sha256:abc\n",
            "requirements/plain.txt": "pkg==1\n",
            "licenses/OFL.txt": "license text\n",
        },
        "add locks",
    )
    assert tracked_dependency_locks(repository) == [
        "app/package-lock.json",
        "requirements/locked.txt",
        "uv.lock",
    ]
