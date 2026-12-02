#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
for command in python3 node npm ffmpeg ffprobe; do
  command -v "$command" >/dev/null || { printf 'Missing prerequisite: %s\n' "$command" >&2; exit 1; }
done
test -x .venv/bin/python || python3 -m venv .venv
.venv/bin/python -m pip install 'pip==26.3'
.venv/bin/python -m pip install -r backend/requirements-dev.txt
for directory in backend frontend; do
  test -e "$directory/.env" || cp "$directory/.env.example" "$directory/.env"
done
(cd frontend && npm ci)
(
  cd backend
  ../.venv/bin/python -m alembic upgrade head
  if [[ "${1:-}" == "--prepare-model" ]]; then ../.venv/bin/python -m scripts.download_models; fi
)
