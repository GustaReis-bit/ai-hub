# Desenvolvimento

## Verificações

```bash
bash scripts/test.sh
```

Roda Ruff, mypy em modo estrito, os testes do backend com cobertura, ESLint, os testes da interface e o build. Para partes isoladas:

```bash
.venv/bin/python -m pytest backend/tests/test_orchestrator.py
```

```bash
npm --prefix frontend test
```

Os testes do backend usam o PostgreSQL de verdade, no banco `aihub_test`, que é **apagado e recriado** a cada execução. Eles se recusam a rodar em um banco cujo nome não termine em `_test`.

| Arquivo | Cobre |
| --- | --- |
| `test_agents.py` | Agentes, permissões, aprovação, limites e descoberta |
| `test_orchestrator.py` | Plano, dependências, falhas e consolidação |
| `test_tools.py` | Confinamento de arquivos, análise, cálculos e sandbox |
| `test_ollama.py` | Cliente e erros de conexão |
| `test_api.py` | Endpoints, acesso e fluxos completos |
| `test_database.py` | Restrições e migrations |

O teste de isolamento da sandbox é pulado se a imagem `python:3.13-slim` não existir.

## Interface sem modelo

`backend/tests/fake_ollama.py` fala o protocolo do Ollama com respostas fixas. Serve para trabalhar na interface. Não é um modelo.

```bash
PYTHONPATH=backend .venv/bin/python backend/tests/fake_ollama.py
```

Em **Ajustes**, aponte o endereço para `http://127.0.0.1:11435` e escolha `fake:1b`. Mensagens com "gastei 20" ou "crie e revise saudacao.py" acionam ferramentas e aprovação.

## Migrations

Altere `backend/app/models/entities.py`, gere, **leia o arquivo gerado** e aplique:

```bash
.venv/bin/python -m alembic -c backend/alembic.ini revision --autogenerate -m "descricao curta"
```

```bash
.venv/bin/python -m alembic -c backend/alembic.ini upgrade head
```

Um teste falha se as entidades e as migrations divergirem.

## Convenções

- Código em inglês; textos para o usuário, comentários e documentação em português.
- Rotas tratam HTTP, serviços coordenam, repositórios acessam o banco. Toda consulta a dados de usuário recebe o `user_id`.
- `agents/` não importa nada de `backend/`.
- Erros da API são `AppError`; erros esperados de ferramentas são `ToolError`.
- Cores e fontes da interface ficam em `frontend/src/styles/index.css`.

## Criar outro usuário

A interface ainda não tem essa tela. Use a API com a sessão de administrador (veja [API.md](API.md)):

```bash
curl -b cookies.txt -H 'Content-Type: application/json' -d '{"name":"Bia","email":"bia@example.com","password":"uma-senha-longa"}' http://localhost:8000/api/users
```

## Redefinir uma senha

Exige acesso ao computador. O comando pede a nova senha sem exibi-la:

```bash
PYTHONPATH=.:backend .venv/bin/python scripts/reset_password.py voce@example.com
```

## Logs

A API escreve uma linha JSON por evento, com `request_id`, também devolvido no cabeçalho `X-Request-ID`. O registro de cada tarefa aparece no Histórico, em "Registro técnico".
