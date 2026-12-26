#!/usr/bin/env bash
# Runs inside the disposable container. Only the final summary goes to stdout.
set -euo pipefail
export HOME=/tmp/home
mkdir -p "$HOME"
stage=20
trap 'exit "$stage"' ERR
export PATH="/prepared/venv/bin:$PATH"
if [[ "$1" == prepare ]]; then
  # Only the trusted checkout exists in this networked phase.
  cd /controller
  stage=21
  python -I -m venv /prepared/venv
  hash -r  # Resolve python again now that the virtual environment exists.
  requirements=(-r requirements.txt -r automation/security-requirements.txt)
  if [[ "$EVALUATE" != true ]]; then requirements+=(-r requirements-dev.txt); fi
  python -I -m pip install -q "${requirements[@]}" >&2
  stage=25
  timeout 120 python -I -m pip_audit --format json > /prepared/dependencies.json 2>/dev/null
  exit 0
fi

cd /tmp
{
  git clone --local --no-hardlinks --no-checkout /snapshot source
  cd source
  git checkout --detach "$HEAD_SHA"
  test "$(git rev-parse HEAD)" = "$HEAD_SHA"
  # Never install from a different dependency specification.
  for spec in requirements.txt requirements-play.txt public_web/requirements.txt automation/requirements.txt; do
    cmp "/controller/$spec" "$spec"
  done
  export AI_RESEARCH_OFFLINE=1
  if [[ "$1" == research && "$EVALUATE" != true ]]; then
    stage=22
    python -I -m mypy --config-file /controller/pyproject.toml
  fi
  export PYTHONSAFEPATH=1 PYTHONPATH=/controller AI_RESEARCH_WORKSPACE="$PWD"
  trap - ERR
  if [[ "$1" == baseline ]]; then export GITHUB_OUTPUT=/tmp/result; fi
  python -m automation.budget research-checks --mode daily --run-dir .ai-preflight
} >&2
if [[ "$1" == baseline ]]; then cat /tmp/result; fi
