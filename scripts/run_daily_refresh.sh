#!/bin/zsh
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

cd "$PROJECT_ROOT"

if [[ ! -x ".venv/bin/python" ]]; then
  echo "Virtual environment missing: $PROJECT_ROOT/.venv/bin/python" >&2
  exit 1
fi

mkdir -p "$PROJECT_ROOT/data"
".venv/bin/python" "$PROJECT_ROOT/scripts/daily_refresh.py" >> "$PROJECT_ROOT/data/daily_refresh.log" 2>&1
