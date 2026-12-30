# Arquitetura

## Visão geral

```text
Navegador (React)
   │  /api, cookie de sessão
   ▼
FastAPI ─── rotas ─── serviços ─── repositórios ─── PostgreSQL
                         │
                    TaskRunner (tarefas em segundo plano)
                         │  implementa Observer, ApprovalGate e FinanceStore
                         ▼
                    agents/core (AgentRuntime)
                         │
        Orquestrador ─► especialistas ─► ferramentas ─► pasta de trabalho
                         │
                    LLMProvider ─► Ollama
```

A dependência tem um só sentido: `backend` importa `agents`, e `agents` nunca importa `backend`. O sistema de agentes define protocolos, e o backend os implementa. Por isso os agentes são testados sem banco e sem rede.

| Pasta | Conteúdo |
| --- | --- |
| `agents/core` | Contratos, registro, permissões, execução e limites |
| `agents/tools` | Ferramentas: arquivos, análise estática, finanças e sandbox |
| `agents/<nome>` | Um agente: manifesto em `agent.py` e instruções em `prompt.md` |
| `backend/app` | API, persistência, autenticação, cliente Ollama e executor de tarefas |
| `frontend/src` | Interface |
| `infrastructure` | Dockerfiles, nginx e criação do banco |
| `workspace` | Pastas de trabalho dos usuários (fora do Git) |

## Caminho de uma tarefa

1. `POST /api/chat` valida o pedido, grava mensagem e tarefa e responde `202` na hora.
2. O `TaskRunner` inicia a execução depois que a transação foi confirmada.
3. O orquestrador pede ao modelo um plano em JSON, restrito por esquema aos agentes ativos. O plano é validado: até seis etapas, dependendo apenas de etapas anteriores.
4. Plano inválido não derruba a tarefa: a escolha passa a ser por palavras-chave do manifesto e, sem correspondência, o próprio orquestrador responde.
5. As etapas rodam em ordem. Cada uma recebe os resultados de que depende.
6. Com uma só etapa, o especialista recebe as palavras originais do usuário e sua resposta é devolvida sem outra chamada ao modelo. Com várias, o orquestrador consolida.
7. A interface consulta `GET /api/tasks/{id}` a cada segundo e mostra etapas, texto parcial e aprovações.

### Falhas

- Um agente que falha devolve um resultado estruturado, com código e mensagem. Só as etapas que dependiam dele são puladas, e a tarefa termina como **parcial**.
- Erros que atingiriam todas as etapas, como Ollama fora do ar, encerram o plano.
- Não há nova tentativa automática, porque a etapa pode ter gravado dados antes de falhar.
- Se a consolidação falhar, os resultados são exibidos em seções separadas.
- Tarefas interrompidas por reinício são marcadas como falha na partida seguinte.

## Banco de dados

```text
users ─┬─ conversations ── messages
       ├─ tasks ─┬─ executions (parent_id: quem delegou) ── agent_logs
       │         └─ approvals
       ├─ transactions
       └─ goals
agents    configuração de cada agente (ativo, modelo)
settings  configurações da plataforma
```

`transactions`, `goals` e `approvals` foram acrescentadas às entidades pedidas: sem elas, o Financeiro e a aprovação humana seriam simulados. Excluir uma conversa preserva as tarefas no histórico.

## Segurança

| Risco | Proteção |
| --- | --- |
| Agente agir além do papel | Ferramenta precisa estar no manifesto **e** ter a permissão correspondente, conferido na partida e em cada uso |
| Ação sensível sem consentimento | A ferramenta só roda após decisão gravada no banco. Decisão dupla, tardia ou de outro usuário é recusada |
| Aprovar uma coisa e executar outra | O estado do alvo é comparado antes e depois da decisão |
| Ler arquivos do computador | Caminhos resolvidos e confinados à pasta do usuário, inclusive por links simbólicos. `.env`, chaves e `.git` bloqueados |
| Comandos destrutivos | Não existe ferramenta de terminal. `run_code` é desligada por padrão e roda em contêiner sem rede, sem privilégios e somente leitura |
| Instruções escondidas em documentos | O prompt manda ignorá-las, o que **não é garantia**. A garantia são as permissões e a aprovação |
| Fontes inventadas | Links e DOIs ausentes do material consultado geram aviso. Autores e títulos inventados não são detectados |
| Resposta com HTML ou imagem maliciosa | HTML não é interpretado e imagens são removidas |
| Senhas e sessões | Argon2; cookie `HttpOnly` e `SameSite=Strict`; trocar a senha encerra as outras sessões |
| Requisição forjada por outra página | Verificação da origem em toda alteração |
| Consumo sem fim | Limites de chamadas, ferramentas, tempo, tarefas por usuário e tamanho de envio |
| Vazamento em logs | Logs JSON sem conteúdo de mensagens. As conversas ficam no banco, sem criptografia própria |

Para expor fora do computador, coloque HTTPS na frente, use `COOKIE_SECURE=true` e `ENVIRONMENT=production` e ajuste `ALLOWED_ORIGINS`.

## Decisões e limites conhecidos

- **Um processo só.** Fila, texto parcial e esperas de aprovação vivem na memória da API. Simplifica a instalação local, mas impede vários *workers*. Para crescer, o ponto de troca é o `TaskRunner`.
- **Etapas em sequência.** Em CPU, duas respostas simultâneas do mesmo modelo não terminam antes.
- **Espera na fila conta no tempo da tarefa.** Com muitas tarefas longas ao mesmo tempo, uma pode atingir o limite antes de começar.
- **Consulta periódica em vez de WebSocket.** Mais simples e resistente a quedas, com atraso de até um segundo.
- **Sem internet.** O Pesquisador trabalha com os documentos fornecidos.
- **Conexão do banco no `.env`.** A interface mostra e testa, mas não altera, pois essas configurações ficam no próprio banco.
- **Trocar o Ollama.** Implemente `LLMProvider` (`agents/core/llm.py`) e altere `TaskRunner.provider`.
