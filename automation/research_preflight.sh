#!/usr/bin/env bash
# Runs inside the disposable container. Only the final summary goes to stdout.
set -euo pipefail
export HOME=/tmp/home
mkdir -p "$HOME"
cd /tmp
{
  git clone --local --no-hardlinks --no-checkout /controller source
  cd source
  git checkout --detach "$HEAD_SHA"
  test "$(git rev-parse HEAD)" = "$HEAD_SHA"
  python -I -m venv /tmp/venv
  export PATH="/tmp/venv/bin:$PATH"
  python -I -m pip install -q -r requirements.txt -r /controller/automation/security-requirements.txt
  if [[ "$EVALUATE" != true ]]; then
    python -I -m pip install -q -r /controller/requirements-dev.txt
    python -I -m mypy --config-file /controller/pyproject.toml
  fi
  export PYTHONSAFEPATH=1 PYTHONPATH=/controller AI_RESEARCH_WORKSPACE="$PWD"
  export GITHUB_OUTPUT=/tmp/result
  python -m automation.budget research-checks --mode daily --run-dir .ai-preflight
} >&2
cat /tmp/result
