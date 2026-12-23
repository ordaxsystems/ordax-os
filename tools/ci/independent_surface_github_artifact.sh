#!/usr/bin/env bash
# Reuse a canonical producer artifact across GitHub Actions branch/PR cache scopes.
set -euo pipefail
case "${1:-}" in
  -h|--help)
    echo 'usage: independent_surface_github_artifact.sh <out> <commit> <branch> <github-output>'
    echo 'Env: GITHUB_REPOSITORY GH_TOKEN RUNNER_TEMP'
    exit 0
    ;;
esac
out="$1"
commit="$2"
branch="$3"
github_output="$4"
repo="$GITHUB_REPOSITORY"
: "$GH_TOKEN"
: "$RUNNER_TEMP"
[[ "$commit" =~ ^[0-9a-f]{40}$ ]] || { echo 'Invalid integration commit' >&2; exit 1; }
[[ "$branch" =~ ^[a-zA-Z0-9._/-]+$ ]] || { echo 'Invalid producer branch' >&2; exit 1; }
[[ "$repo" =~ ^[a-zA-Z0-9_.-]+/[a-zA-Z0-9_.-]+$ ]] || { echo 'Invalid repository' >&2; exit 1; }
command -v gh >/dev/null || { echo 'GitHub CLI is required for artifact reuse' >&2; exit 1; }
scratch=$(mktemp -d "$RUNNER_TEMP/ordax-surface-handoff.XXXXXXXX")
trap 'rm -rf -- "$scratch"' EXIT
# Explicit main push producer runs are as trusted as owner-dispatched runs.
# Query each event separately: PR noise must never crowd out trusted results.
gh api --method GET "repos/$repo/actions/workflows/independent-surface-runtime.yml/runs" -f event=workflow_dispatch -f per_page=100 > "$scratch/manual-runs.json"
gh api --method GET "repos/$repo/actions/workflows/independent-surface-runtime.yml/runs" -f event=push -f per_page=100 > "$scratch/main-runs.json"
python3 - "$scratch/manual-runs.json" "$scratch/main-runs.json" "$branch" "$repo" > "$scratch/candidates" <<'PY'
import json
from pathlib import Path
import re
import sys

manual_source, main_source, preferred_branch, repo = sys.argv[1:]
manual_items = json.loads(Path(manual_source).read_text(encoding="utf-8"))["workflow_runs"]
main_items = json.loads(Path(main_source).read_text(encoding="utf-8"))["workflow_runs"]
items = manual_items + main_items
candidates = []
for item in items:
    sha = item.get("head_sha", "")
    if not isinstance(sha, str) or not re.fullmatch(r"[0-9a-f]{40}", sha):
        continue
    event = item.get("event")
    # Public PR artifacts can never become trusted. Automated pushes are
    # accepted only from canonical main, not arbitrary feature branches.
    if event not in ("workflow_dispatch", "push"):
        continue
    if event == "push" and item.get("head_branch") != "main":
        continue
    if (item.get("head_repository") or {}).get("full_name") != repo:
        continue
    status, conclusion = item.get("status"), item.get("conclusion")
    # The Surface build uploads its verified EROFS before the independent QEMU
    # job finishes. Do not make an unrelated OS consumer wait for that job.
    # An in-progress run is eligible only for a trusted canonical main push;
    # the actual artifact still requires exact fingerprint and SHA verification.
    finished = status == "completed" and conclusion == "success"
    main_push = event == "push" and item.get("head_branch") == "main"
    published_main = main_push and status == "in_progress" and conclusion is None
    # The independent QEMU job may fail after the producer has uploaded a
    # verified EROFS. Permit that run only after proving buildroot-surface
    # itself succeeded, then validate the exact artifact bytes. An
    # owner-dispatched producer is as trusted as a canonical main push
    # here: the same build-job proof and byte verification decide.
    failed_qemu = (main_push or event == "workflow_dispatch") and status == "completed" and conclusion == "failure"
    if not (finished or published_main or failed_qemu):
        continue
    run_id = item.get("id")
    if type(run_id) is int and run_id > 0:
        candidates.append((item.get("head_branch") == preferred_branch, run_id, sha, failed_qemu))

# Prefer caller's branch when available, but permit a trusted owner-dispatch
# producer from another branch after squash/merge. Acceptance is decided only
# by the content-addressed verifier below against current inputs/environment.
for preferred in (True, False):
    for same_branch, run_id, sha, failed_qemu in candidates:
        if same_branch is preferred:
            print(run_id, sha, "check-build-job" if failed_qemu else "trusted-run")
PY
# Use the canonical input list, not a second copy of the fingerprint policy.
python3 tools/ci/independent_surface_component_cache.py list-inputs > "$scratch/inputs"
mapfile -t producer_inputs < "$scratch/inputs"
test "${#producer_inputs[@]}" -gt 0
while read -r run_id producer_sha trust_kind; do
  if [ "$trust_kind" = check-build-job ]; then
    gh api --method GET "repos/$repo/actions/runs/$run_id/jobs" -f per_page=100 > "$scratch/producer-jobs.json"
    if ! python3 - "$scratch/producer-jobs.json" <<'PY'
import json
from pathlib import Path
import sys

jobs = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))["jobs"]
matching = [job for job in jobs if job.get("name") == "buildroot-surface"
            and job.get("status") == "completed"
            and job.get("conclusion") == "success"]
sys.exit(0 if len(matching) == 1 else 1)
PY
    then
      echo "Skipping producer $run_id: Surface build job not approved"
      continue
    fi
  fi
  # A known producer whose build inputs differ cannot supply the current
  # EROFS. Skip before artifact listing/download. Unknown Git history
  # (e.g. squashed branch) still gets the original content verification.
  if git cat-file -e "$producer_sha^{commit}" 2>/dev/null &&
     git cat-file -e "$commit^{commit}" 2>/dev/null; then
    if git diff --quiet "$producer_sha" "$commit" -- "${producer_inputs[@]}"; then
      :
    else
      rc=$?
      if [ "$rc" -ne 1 ]; then
        echo 'Unable to compare known Surface producer inputs' >&2
        exit "$rc"
      fi
      echo "Skipping producer $run_id: build inputs differ"
      continue
    fi
  fi
  name="ordax-independent-surface-runtime-$run_id"
  gh api --method GET "repos/$repo/actions/runs/$run_id/artifacts" \
    -f per_page=100 > "$scratch/artifacts.json"
  if ! python3 - "$scratch/artifacts.json" "$name" <<'PY'
import json
from pathlib import Path
import sys
items = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))["artifacts"]
valid = [a for a in items if a.get("name") == sys.argv[2] and
         not a.get("expired") and a.get("size_in_bytes", 0) > 0]
sys.exit(0 if len(valid) == 1 else 1)
PY
  then
    continue
  fi
  mkdir -p "$scratch/artifact"
  gh run download "$run_id" --repo "$repo" --name "$name" --dir "$scratch/artifact"
  stage="$scratch/artifact/ordax-independent-surface"
  test -d "$stage" && test ! -L "$stage" || {
    echo 'Canonical Surface producer archive has no expected directory' >&2
    exit 1
  }
  if python3 tools/ci/independent_surface_component_cache.py compatible-inputs --out "$stage"; then
    :
  else
    rc=$?
    if [ "$rc" -ne 3 ]; then
      exit "$rc"
    fi
    # An older, well-formed but incompatible producer is not corruption
    # of the requested artifact. Try the next candidate without publishing it.
    rm -rf -- "$scratch/artifact"
    echo "Skipping producer $run_id: cached identity differs"
    continue
  fi
  python3 tools/ci/independent_surface_component_cache.py verify \
    --out "$stage" --integration-commit "$commit" --cache-hit true --consumer \
    --receipt "$scratch/verified-before-move.json" >/dev/null
  if [ -e "$out" ] || [ -L "$out" ]; then
    test -d "$out" && test ! -L "$out" && \
      test -z "$(find "$out" -mindepth 1 -maxdepth 1 -print -quit)" || {
      echo 'Refusing to replace an existing Surface output' >&2
      exit 1
    }
    rmdir "$out"
  fi
  mv -- "$stage" "$out"
  python3 tools/ci/independent_surface_component_cache.py verify \
    --out "$out" --integration-commit "$commit" --cache-hit true --consumer \
    --receipt "$scratch/verified-after-move.json" >/dev/null
  printf 'hit=true\nproducer_run_id=%s\n' "$run_id" >> "$github_output"
  echo "Verified canonical Surface restored from GitHub producer run $run_id"
  exit 0
done < "$scratch/candidates"
printf 'hit=false\n' >> "$github_output"
echo 'No exact verified GitHub producer artifact is available; retaining fail-closed gate.'
