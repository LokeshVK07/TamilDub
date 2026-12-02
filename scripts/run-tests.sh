#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
(
  cd backend
  ../.venv/bin/python -m ruff check .
  ../.venv/bin/python -m ruff format --check .
  ../.venv/bin/python -m alembic check
  ../.venv/bin/python -m pytest -m 'not (real_model or real_dubbing or live_openai)'
)
(
  cd frontend
  npm run lint
  npm run typecheck
  npm test
  npm run build
  if [[ "${1:-}" == "--browser" ]]; then npm run e2e; fi
)
