#!/usr/bin/env bash
# Prints the commit SHA of the latest successful github-pages deployment.
#
# Exit 0 with the SHA on stdout, exit 3 when the API answered and no
# successful deployment exists, or exit 1 when the API cannot be read.
# GH_TOKEN supplies the token; GITHUB_REPOSITORY names the repository.
set -euo pipefail

repository="${GITHUB_REPOSITORY:?GITHUB_REPOSITORY is not set}"

fail() { echo "latest-deployed-commit: $*" >&2; exit 1; }

deployments="$(gh api "repos/${repository}/deployments?environment=github-pages&per_page=100")" ||
    fail "could not list github-pages deployments"
jq -e 'type == "array"' >/dev/null 2>&1 <<<"$deployments" ||
    fail "unexpected deployments response (expected a JSON array)"
jq -e 'all(.[]; (.id | type) == "number" and (.sha | type) == "string")' \
    >/dev/null 2>&1 <<<"$deployments" ||
    fail "unexpected deployment entries (expected id and sha)"

while IFS=$'\t' read -r deployment_id sha; do
    statuses="$(gh api "repos/${repository}/deployments/${deployment_id}/statuses?per_page=100")" ||
        fail "could not read statuses for deployment ${deployment_id}"
    jq -e 'type == "array"' >/dev/null 2>&1 <<<"$statuses" ||
        fail "unexpected statuses response for deployment ${deployment_id}"
    if jq -e 'any(.[]; .state == "success")' >/dev/null 2>&1 <<<"$statuses"; then
        printf '%s\n' "$sha"
        exit 0
    fi
done < <(jq -r 'sort_by(.id) | reverse | .[] | [.id, .sha] | @tsv' <<<"$deployments")

exit 3
