#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
case "${1:-frontend}" in
  frontend) cd frontend && exec npm run dev ;;
  api) cd backend && exec ../.venv/bin/python -m app.serve ;;
  worker) cd backend && exec ../.venv/bin/python -m app.workers.runner ;;
  *) printf 'Usage: %s {api|worker|frontend}\n' "$0" >&2; exit 2 ;;
esac
