#!/usr/bin/env bash
# Run the linters, then the type checks and tests against both supported server versions.
set -euo pipefail
cd "$(dirname "$0")/.."

uv sync --quiet
UV_PROJECT_ENVIRONMENT=.venv-dev uv sync --quiet --no-default-groups --group dev --group server-dev

.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/codespell

if command -v pnpm > /dev/null; then
  for page in web/*/; do
    echo "== ${page%/}"
    (cd "$page" && pnpm install --frozen-lockfile --silent && pnpm check > /dev/null)
  done
else
  echo "Skipped the pages of House DJ and House Party: pnpm is not installed"
fi

check() {
  local env=$1
  echo "== $env"
  "$env/bin/python" -m mypy --python-executable "$env/bin/python" --cache-dir "$env/.mypy_cache"
  "$env/bin/python" -m pytest -q -n 5 -o "cache_dir=$env/.pytest_cache"
}

check .venv > .venv/check.log 2>&1 &
stable=$!
check .venv-dev > .venv-dev/check.log 2>&1 &
dev=$!
status=0
wait "$stable" || status=1
wait "$dev" || status=1
if [ "$status" -eq 0 ]; then
  tail -n 1 .venv/check.log .venv-dev/check.log
else
  cat .venv/check.log .venv-dev/check.log
fi
exit "$status"
