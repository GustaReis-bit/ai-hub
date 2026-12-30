# Instalação

Instruções para Ubuntu. O projeto foi desenvolvido e testado no Ubuntu 26.04.

## 1. Requisitos

| Programa | Versão | Conferir |
| --- | --- | --- |
| Python | 3.12 ou mais novo | `python3 --version` |
| Node.js | 22 ou mais novo | `node --version` |
| Docker com Compose | atual | `docker compose version` |
| Ollama | atual | `ollama --version` |

Python, Docker e utilitários:

```bash
sudo apt update && sudo apt install -y python3-venv docker.io docker-compose-v2 openssl curl
```

Para usar o Docker sem `sudo`, entre no grupo `docker` e reinicie a sessão. Esse grupo dá poderes equivalentes aos de administrador.

```bash
sudo usermod -aG docker "$USER"
```

Node.js: use o pacote do Ubuntu se a versão servir, ou siga <https://nodejs.org/en/download>.

## 2. AI Hub

```bash
bash scripts/setup.sh
```

O script cria o `.env` com segredos aleatórios, o ambiente Python em `.venv`, as dependências da interface, o banco em Docker e as tabelas. Ele não usa `sudo`, não baixa modelos e não sobrescreve um `.env` existente.

```bash
bash scripts/dev.sh
```

Abra <http://localhost:5173>. Na primeira visita, crie a conta de administrador.

## 3. Ollama

O instalador oficial pede `sudo` e cria um serviço do sistema. Leia o script antes, se quiser: <https://ollama.com/install.sh>.

```bash
curl -fsSL https://ollama.com/install.sh | sh
```

```bash
systemctl status ollama
```

### Sem `sudo`, só na sua conta

Foi assim que o projeto foi testado (Ollama 0.40.22). Baixe `ollama-linux-amd64.tar.zst` em <https://github.com/ollama/ollama/releases>, confira o SHA-256 publicado e extraia:

```bash
mkdir -p ~/.local/share/ollama && tar --zstd -xf ollama-linux-amd64.tar.zst -C ~/.local/share/ollama
```

```bash
ln -s ~/.local/share/ollama/bin/ollama ~/.local/bin/ollama
```

Nesse modo não há serviço do sistema: `scripts/dev.sh` inicia o Ollama junto com a plataforma. Para remover, apague `~/.local/share/ollama`, `~/.local/bin/ollama` e `~/.ollama` (modelos).

### Escolher um modelo

O modelo precisa caber na memória livre, com folga para o contexto. Prefira modelos que aceitem **ferramentas** (marcados com *tools* em <https://ollama.com/library>). Sem isso, os agentes conversam, mas não leem arquivos nem registram dados, e a interface avisa.

| Memória total | Sugestão inicial |
| --- | --- |
| 8 GB | `qwen3:1.7b` ou `llama3.2:3b` |
| 16 GB | `qwen3:8b` |
| 32 GB ou GPU dedicada | `qwen3:14b` ou maior |

Só `qwen3:1.7b` foi testado neste projeto; os demais são pontos de partida. Modelos pequenos erram mais ao planejar e ao usar ferramentas.

```bash
bash scripts/pull-model.sh qwen3:1.7b
```

O script mostra espaço livre e memória e só baixa depois da sua confirmação. Em seguida, abra **Ajustes**, escolha o modelo padrão e salve.

Em computadores com 8 GB, feche programas pesados e use a janela de contexto de 4096 em **Ajustes**.

## 4. Alternativa: tudo em Docker

Depois de criar o `.env` (etapa 2), com o Ollama também em contêiner:

```bash
docker compose --profile app --profile ollama up -d --build
```

```bash
docker compose exec ollama ollama pull qwen3:1.7b
```

Abra <http://localhost:3000>. A imagem do Ollama é grande (vários GB).

Para usar o Ollama já instalado no Ubuntu, ele precisa aceitar conexões vindas do Docker. Rode `sudo systemctl edit ollama` e adicione:

```ini
[Service]
Environment="OLLAMA_HOST=172.17.0.1:11434"
```

Depois rode `sudo systemctl restart ollama`, defina `DOCKER_OLLAMA_BASE_URL=http://172.17.0.1:11434` no `.env` e suba só com `--profile app`. Evite `0.0.0.0`, que expõe o Ollama à rede sem senha. Com essa mudança, o comando `ollama` no terminal precisa de `OLLAMA_HOST=172.17.0.1:11434` na frente. Esta variante ainda não foi testada neste projeto.

A execução de código (`SANDBOX_ENABLED`) não funciona nesse modo: o contêiner não tem acesso ao Docker do computador, por segurança.

## 5. Executar código em sandbox (opcional)

Permite ao Desenvolvedor rodar testes, sempre com aprovação, em um contêiner sem rede e sem escrita:

```bash
docker pull python:3.13-slim
```

```bash
docker pull node:24-alpine
```

No `.env`, use `SANDBOX_ENABLED=true` e reinicie.

## Problemas comuns

**"Não foi possível conectar ao Ollama".** Confira com `curl http://127.0.0.1:11434/api/version` e, se preciso, `sudo systemctl restart ollama`.

**"Memória insuficiente para o modelo".** Escolha um modelo menor ou reduza a janela de contexto em **Ajustes**.

**Respostas muito lentas.** É esperado sem GPU. Falar direto com um agente evita a etapa de planejamento do orquestrador.

**"O modelo ficou tempo demais sem responder".** Aumente `OLLAMA_IDLE_TIMEOUT_SECONDS` no `.env`.

**Porta ocupada.** O banco usa 5433 (`POSTGRES_PORT`), a interface em Docker usa 3000 (`FRONTEND_PORT`). Ao mudar a porta da interface, inclua a nova origem em `ALLOWED_ORIGINS`.

**Trocar a senha do banco.** Mudar `POSTGRES_PASSWORD` não altera um banco já criado. Troque também dentro dele, com `ALTER ROLE`.

**Esqueci a senha da conta.** Outro administrador não consegue redefini-la pela interface. Veja "Redefinir uma senha" em [DEVELOPMENT.md](DEVELOPMENT.md).

## Backup e remoção

```bash
mkdir -p backups && docker compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB"' > "backups/aihub-$(date +%F).sql"
```

`docker compose down` para os contêineres e mantém os dados. `docker compose down -v` **apaga o banco para sempre**.
