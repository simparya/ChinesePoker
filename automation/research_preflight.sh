#!/usr/bin/env bash
# Runs inside the disposable container. Only the final summary goes to stdout.
set -euo pipefail
export HOME=/tmp/home
mkdir -p "$HOME"
stage=20
trap 'exit "$stage"' ERR
cd /tmp
{
  git clone --local --no-hardlinks --no-checkout /controller source
  cd source
  git checkout --detach "$HEAD_SHA"
  test "$(git rev-parse HEAD)" = "$HEAD_SHA"
  stage=21
  python -I -m venv /tmp/venv
  export PATH="/tmp/venv/bin:$PATH"
  python -I -m pip install -q -r requirements.txt -r /controller/automation/security-requirements.txt
  if [[ "$1" == research && "$EVALUATE" != true ]]; then
    python -I -m pip install -q -r /controller/requirements-dev.txt
    stage=22
    python -I -m mypy --config-file /controller/pyproject.toml
  fi
  export PYTHONSAFEPATH=1 PYTHONPATH=/controller AI_RESEARCH_WORKSPACE="$PWD"
  trap - ERR
  if [[ "$1" == baseline ]]; then export GITHUB_OUTPUT=/tmp/result; fi
  python -m automation.budget research-checks --mode daily --run-dir .ai-preflight
} >&2
if [[ "$1" == baseline ]]; then cat /tmp/result; fi
