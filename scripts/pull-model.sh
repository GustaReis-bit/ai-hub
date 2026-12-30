#!/usr/bin/env bash
# Baixa um modelo do Ollama depois de mostrar espaço e memória e pedir confirmação.
# Uso: bash scripts/pull-model.sh qwen3:1.7b
set -euo pipefail
model="${1:?Informe o modelo. Exemplo: bash scripts/pull-model.sh qwen3:1.7b}"
command -v ollama >/dev/null || { echo "Ollama não instalado. Veja docs/INSTALLATION.md"; exit 1; }
ollama list >/dev/null || { echo "O serviço do Ollama não respondeu. Tente: sudo systemctl start ollama"; exit 1; }

dir="${OLLAMA_MODELS:-/usr/share/ollama/.ollama/models}"
[ -d "$dir" ] || dir="$HOME"
free_gb=$(df -BG --output=avail "$dir" | tail -1 | tr -dc '0-9')
mem_gb=$(awk '/MemTotal/ {printf "%.1f", $2/1048576}' /proc/meminfo)

echo "Modelo:            $model (tamanho em https://ollama.com/library/${model%%:*})"
echo "Espaço livre:      ${free_gb} GB em $dir"
echo "Memória do sistema: ${mem_gb} GB"
[ "$free_gb" -ge 10 ] || { echo "Menos de 10 GB livres. Download cancelado."; exit 1; }
read -rp "Baixar agora? [s/N] " answer
[[ "$answer" =~ ^[sS]$ ]] || { echo "Cancelado."; exit 0; }
ollama pull "$model"
