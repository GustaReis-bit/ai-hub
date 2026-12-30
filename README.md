# AI Hub

Plataforma multiagentes de inteligência artificial que roda no seu computador. Um orquestrador interpreta o pedido, aciona os especialistas certos, acompanha cada etapa e devolve uma resposta única. Os modelos são locais, pelo [Ollama](https://ollama.com), sem API paga e sem enviar conversas para fora.

## O que ela faz

| Agente | Especialidade | Pode alterar algo? |
| --- | --- | --- |
| Orquestrador | Planeja, delega e consolida | Não |
| Desenvolvedor | Código, bugs, testes e arquitetura | Arquivos, com aprovação |
| Financeiro | Receitas, despesas, saldo e metas | Registros financeiros; excluir exige aprovação |
| Educacional | Planos de aula, provas e explicações | Arquivos, com aprovação |
| Pesquisador | Documentos, PDFs, comparações e relatórios | Arquivos, com aprovação |
| Revisor de Código | Qualidade, segurança e desempenho | Não, só leitura |

- **Aprovação humana de verdade.** O agente para e mostra a diferença do arquivo. Se o arquivo mudar enquanto você decide, a aprovação perde a validade.
- **Acesso limitado.** Os agentes só enxergam a pasta de trabalho do usuário. Arquivos de segredos são bloqueados.
- **Contas feitas em código.** O modelo interpreta os números do Financeiro, mas quem calcula é o Python, com decimais exatos.
- **Tudo registrado.** Plano, ferramentas usadas, tempo e resultado de cada agente ficam no histórico.
- **Extensível.** Um agente novo é uma pasta com dois arquivos. Nada mais muda.

## Começar

No Ubuntu, com Docker, Python 3.12+ e Node 22+:

```bash
bash scripts/setup.sh
```

```bash
bash scripts/dev.sh
```

Abra <http://localhost:5173> e crie a conta de administrador. Para os agentes responderem, instale o Ollama e um modelo: [docs/INSTALLATION.md](docs/INSTALLATION.md).

## Tecnologias

Python, FastAPI, SQLAlchemy, Alembic e PostgreSQL no backend. React, TypeScript e Tailwind CSS na interface. Docker na infraestrutura. Ollama nos modelos.

## Documentação

- [Instalação](docs/INSTALLATION.md): requisitos, Ollama, modelos, Docker e problemas comuns
- [Arquitetura](docs/ARCHITECTURE.md): componentes, fluxo de uma tarefa, segurança e limites
- [Agentes](docs/AGENTS.md): o que cada um faz e como criar outro
- [API](docs/API.md): endpoints, autenticação e exemplos
- [Desenvolvimento](docs/DEVELOPMENT.md): testes, migrations e convenções
- [Progresso](docs/PROGRESS.md): o que foi feito, verificado e o que falta
