#!/usr/bin/env bash
# Sobe banco, Ollama (se instalado), API (porta 8000) e interface (porta 5173). Ctrl+C encerra tudo, menos o banco.
set -euo pipefail
cd "$(dirname "$0")/.."
[ -f .env ] || { echo "Execute antes: bash scripts/setup.sh"; exit 1; }

docker compose up -d --wait db
.venv/bin/python -m alembic -c backend/alembic.ini upgrade head

trap 'kill 0' EXIT
# Inicia o Ollama só se ele estiver instalado e ainda não estiver no ar. Ctrl+C também o encerra.
if command -v ollama >/dev/null && ! curl -s -o /dev/null -m 2 http://127.0.0.1:11434/api/version; then
  OLLAMA_HOST=127.0.0.1:11434 ollama serve >/dev/null 2>&1 &
fi
.venv/bin/python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000 &
npm --prefix frontend run dev &
wait -n
