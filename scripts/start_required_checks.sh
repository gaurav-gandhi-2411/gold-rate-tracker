#!/usr/bin/env bash
# Make sure the required checks have run on ONE exact commit of a Dependabot branch.
#
#   start_required_checks.sh <branch> <commit sha> <pr number>
#
# A push made with GITHUB_TOKEN starts no pull_request run that counts (GitHub holds it as
# "action_required"), so dependabot-lock-refresh.yml dispatches the checks itself. On 2026-12-21
# 23:10:15Z the lint dispatch for #5001, sent right after the push, was resolved to the commit BEFORE
# the push; lint and pwa-js then never ran on the new head, every later sweep said "NOTHING TO DO",
# and the PR was stuck. So: dispatch, then confirm that a run exists for this commit, else try again.
#
# Idempotent: a workflow that already has a real run on the commit is left alone. Any GitHub API
# failure exits non-zero (never "it is probably running").
set -euo pipefail

ref="$1"
sha="$2"
pr="$3"
repo="${GITHUB_REPOSITORY:?}"
wait_s="${CHECK_START_WAIT_S:-15}"
[[ "$sha" =~ ^[0-9a-f]{40}$ ]] || { echo "::error::not a full commit sha: $sha"; exit 1; }
[[ "$pr" =~ ^[0-9]+$ ]] || { echo "::error::not a PR number: $pr"; exit 1; }

runs_on_commit() {
  gh api "repos/$repo/actions/workflows/$1/runs?head_sha=$sha&per_page=50" \
    --jq '[.workflow_runs[] | select(.conclusion != "action_required")] | length'
}

ensure() {
  local wf="$1" n
  shift
  n=$(runs_on_commit "$wf")
  if [ "$n" -gt 0 ]; then
    echo "$wf: already has $n run(s) on ${sha:0:8}"
    return 0
  fi
  for try in 1 2 3; do
    gh workflow run "$wf" --repo "$repo" --ref "$ref" "$@"
    sleep "$wait_s"
    n=$(runs_on_commit "$wf")
    if [ "$n" -gt 0 ]; then
      echo "$wf: started on ${sha:0:8} (attempt $try)"
      return 0
    fi
    echo "$wf: attempt $try did not start a run on ${sha:0:8}"
  done
  echo "::error::$wf has no run on ${sha:0:8} after 3 dispatches; PR #$pr cannot merge until it does"
  return 1
}

ensure lint.yml
ensure scraper-dependency-guard.yml -f pr="$pr"
