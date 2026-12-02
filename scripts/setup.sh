#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ ! -x .venv/bin/python ]]; then
  "${PYTHON:-python3}" -m venv .venv
fi
.venv/bin/python -m pip install -r backend/requirements-dev.txt
(
  cd backend
  ../.venv/bin/python -m app.cli init-env
  ../.venv/bin/python -m alembic upgrade head
  ../.venv/bin/python -m app.cli seed
)
(cd frontend && npm ci)

