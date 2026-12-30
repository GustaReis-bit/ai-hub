#!/usr/bin/env bash
# Prepara o ambiente de desenvolvimento. Pode ser executado mais de uma vez.
# Não instala pacotes do sistema, não baixa modelos e não sobrescreve o .env.
set -euo pipefail
cd "$(dirname "$0")/.."

missing=0
for cmd in python3 node npm docker openssl; do
  command -v "$cmd" >/dev/null || { echo "Falta: $cmd (veja docs/INSTALLATION.md)"; missing=1; }
done
[ "$missing" -eq 0 ] || exit 1

if [ ! -f .env ]; then
  (umask 077 && sed \
    -e "s|^SECRET_KEY=.*|SECRET_KEY=$(openssl rand -hex 32)|" \
    -e "s|^POSTGRES_PASSWORD=.*|POSTGRES_PASSWORD=$(openssl rand -hex 24)|" \
    .env.example > .env)
  echo "Criado .env com segredos aleatórios."
else
  echo ".env já existe; mantido."
fi

[ -d .venv ] || python3 -m venv .venv
.venv/bin/python -m pip install -q -r backend/requirements-dev.txt
npm --prefix frontend ci --no-fund --no-audit
docker compose up -d --wait db
.venv/bin/python -m alembic -c backend/alembic.ini upgrade head

echo "Pronto. Inicie com: bash scripts/dev.sh"
command -v ollama >/dev/null || echo "Aviso: Ollama não encontrado. Sem ele os agentes não respondem (docs/INSTALLATION.md)."
