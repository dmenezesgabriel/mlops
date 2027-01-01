#!/usr/bin/env bash
# Writes deploy=true|false to $GITHUB_OUTPUT for the master Pages deploy job.
#
# A run may deploy only when the last successful github-pages deployment is an
# ancestor of (or equal to) this commit, or when there is no successful
# deployment yet. An API failure is fail-closed: no output, exit 1 to turn the
# guard job red. Usage: check-pages-deploy-order.sh [head-commit]
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
head="${1:-HEAD}"
output="${GITHUB_OUTPUT:?GITHUB_OUTPUT is not set}"

emit() { echo "deploy=$1" >> "$output"; }

set +e
deployed="$("$script_dir/latest-deployed-commit.sh")"
status=$?
set -e

case "$status" in
    0) ;;
    3)
        echo "No successful github-pages deployment exists; allowing deploy of ${head}"
        emit true
        exit 0
        ;;
    *)
        echo "Could not determine latest github-pages deployment (exit ${status}); failing closed" >&2
        exit 1
        ;;
esac

if ! git rev-parse --verify --quiet "${deployed}^{commit}" >/dev/null; then
    echo "Skipping deploy: last deployed commit ${deployed} is unknown in local history"
    emit false
    exit 0
fi

if git merge-base --is-ancestor "$deployed" "$head"; then
    echo "Allowing deploy: last deployed commit ${deployed} is an ancestor of or equal to ${head}"
    emit true
    exit 0
fi

if git merge-base --is-ancestor "$head" "$deployed"; then
    echo "Skipping deploy: last deployed commit ${deployed} is newer than ${head}"
    emit false
    exit 0
fi

echo "Skipping deploy: last deployed commit ${deployed} is unrelated to ${head}"
emit false
