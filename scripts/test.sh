#!/usr/bin/env bash
# Executa todas as verificações do projeto. Usa o banco aihub_test, nunca o principal.
set -euo pipefail
cd "$(dirname "$0")/.."
docker compose up -d --wait db
.venv/bin/python -m ruff check .
.venv/bin/python -m mypy
.venv/bin/python -m pytest --cov --cov-report=term
npm --prefix frontend run lint
npm --prefix frontend test
npm --prefix frontend run build
