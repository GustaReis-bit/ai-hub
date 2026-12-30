# API

Base: `http://localhost:8000/api` em desenvolvimento, ou `/api` pela interface. A documentação interativa fica em `/api/docs`, exceto com `ENVIRONMENT=production`.

## Autenticação

A sessão é um cookie `HttpOnly`. Exemplo com `curl`:

```bash
curl -c cookies.txt -H 'Content-Type: application/json' -d '{"email":"voce@example.com","password":"sua-senha"}' http://localhost:8000/api/auth/login
```

```bash
curl -b cookies.txt -H 'Content-Type: application/json' -d '{"message":"Explique recursão para iniciantes","agent":"educator"}' http://localhost:8000/api/chat
```

A resposta traz o `task_id`. Consulte até `finished_at` deixar de ser nulo:

```bash
curl -b cookies.txt http://localhost:8000/api/tasks/ID_DA_TAREFA
```

## Endpoints

Todos exigem login, exceto os marcados como públicos. **Admin** indica acesso só de administrador.

| Método e caminho | Função | Acesso |
| --- | --- | --- |
| `GET /health` | API e banco no ar | Público |
| `GET /auth/status` | Informa se falta criar o administrador | Público |
| `POST /auth/setup` | Cria o primeiro administrador | Público, uma vez |
| `POST /auth/login`, `POST /auth/logout` | Abre e encerra a sessão | Público |
| `POST /auth/password` | Troca a senha | |
| `GET /me`, `PATCH /me` | Perfil e preferências | |
| `GET /users`, `POST /users`, `PATCH /users/{id}` | Contas | Admin |
| `GET /agents` | Lista os agentes | |
| `PATCH /agents/{slug}` | `enabled` e `model` (`null` volta ao padrão) | Admin |
| `POST /chat` | Envia um pedido: `message`, `agent`, `conversation_id`, `model` | |
| `GET /conversations`, `GET` e `DELETE /conversations/{id}` | Conversas | |
| `GET /tasks` | Histórico: `status`, `agent`, `limit`, `offset` | |
| `GET /tasks/{id}` | Tarefa com execuções, aprovações e texto parcial | |
| `GET /tasks/{id}/logs` | Registro técnico | |
| `POST /tasks/{id}/cancel` | Cancela | |
| `GET /approvals` | Pedidos pendentes | |
| `POST /approvals/{id}` | Decide: `{"approve": true}` | |
| `GET /dashboard` | Resumo do painel | |
| `GET /ollama/status` | Conexão e modelos instalados | |
| `GET /settings` | Configurações | |
| `PATCH /settings` | Altera as configurações | Admin |
| `GET /settings/database` | Situação do banco | Admin |
| `GET /files`, `POST /files` | Pasta de trabalho e envio (`multipart`, campo `file`) | |

## Status de uma tarefa

| Status | Significado |
| --- | --- |
| `queued`, `running` | Em andamento |
| `waiting_approval` | Esperando uma decisão |
| `succeeded` | Concluída |
| `partial` | Há resultado, mas alguma etapa falhou ou ficou incompleta |
| `failed` | Sem resultado; veja `error_message` |
| `cancelled` | Cancelada |

## Erros

```json
{ "error": { "code": "agent_disabled", "message": "O agente Financeiro está desativado." } }
```

| HTTP | Códigos frequentes |
| --- | --- |
| 401 | `not_authenticated`, `invalid_credentials` |
| 403 | `admin_only`, `origin_denied` |
| 404 | `not_found`, também para itens de outro usuário |
| 409 | `model_not_selected`, `agent_disabled`, `conversation_busy`, `already_decided`, `task_finished` |
| 413, 422 | `too_large`, `invalid_input` |
| 429 | `too_many_attempts`, `too_many_tasks` |
| 503 | `database_unavailable` |

Navegadores enviam o cabeçalho `Origin`; ele precisa constar em `ALLOWED_ORIGINS` para alterações.
