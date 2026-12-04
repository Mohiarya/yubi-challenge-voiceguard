#!/usr/bin/env bash
# One-command local start without Docker: API on :8000, dashboard on :8501.
set -euo pipefail
cd "$(dirname "$0")"

PYTHON="${PYTHON:-$(command -v python3.12 || command -v python3)}"
"$PYTHON" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 12) else "Python 3.12+ is required")'
[ -d .venv ] || "$PYTHON" -m venv .venv
if ! cmp -s requirements.txt .venv/.installed 2>/dev/null; then
  .venv/bin/python -m ensurepip --upgrade >/dev/null 2>&1 || true
  .venv/bin/python -m pip install -q -r requirements.txt
  cp requirements.txt .venv/.installed
fi

export PYTHONPATH="$PWD/src"
API_PORT="${API_PORT:-8000}"
UI_PORT="${UI_PORT:-8501}"
export VOICEGUARD_API_URL="http://127.0.0.1:$API_PORT"

.venv/bin/python -m uvicorn voiceguard.api.app:create_app --factory --port "$API_PORT" &
API_PID=$!
trap 'kill $API_PID 2>/dev/null || true' EXIT INT TERM

.venv/bin/python scripts/load_sample.py

echo "API docs:  $VOICEGUARD_API_URL/docs"
echo "Dashboard: http://localhost:$UI_PORT"
.venv/bin/python -m streamlit run src/dashboard/app.py --server.address=127.0.0.1 --server.port="$UI_PORT"
