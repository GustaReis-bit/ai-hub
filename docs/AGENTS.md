# Agentes

## Anatomia

Cada agente é uma pasta em `agents/` com:

- `agent.py`: o manifesto (identidade, ferramentas, permissões, limites) e a variável `AGENT`;
- `prompt.md`: as instruções de comportamento;
- `__init__.py`: vazio.

O registro encontra os agentes na partida e recusa manifestos incoerentes, como uma ferramenta sem a permissão exigida.

| Campo do manifesto | Uso |
| --- | --- |
| `slug` | Identificador fixo. Não mude depois: o histórico aponta para ele |
| `name`, `description`, `specialty`, `capabilities` | Interface e escolha feita pelo orquestrador |
| `keywords` | Escolha de reserva, quando o modelo devolve um plano inválido |
| `tools`, `permissions` | O que ele pode usar |
| `default_model` | Modelo próprio (opcional) |
| `temperature`, `max_iterations` | Variação das respostas e limite de rodadas de ferramentas |

O modelo usado segue esta ordem: o escolhido na mensagem, o definido na Central de Agentes, o do manifesto, o padrão em Ajustes.

## Agentes incluídos

| Agente | Ferramentas | Verificação da resposta |
| --- | --- | --- |
| `orchestrator` | Nenhuma; só delega | Plano validado antes de executar |
| `developer` | Arquivos, análise, sintaxe, `run_code` | Avisa se gravou código sem executar |
| `finance` | Movimentações, resumo, metas | Recusa gravar valores que a pessoa não escreveu; avisa sobre valores ou registros inventados |
| `educator` | Arquivos | |
| `researcher` | Arquivos e PDFs | Avisa sobre links e DOIs fora do material |
| `code_reviewer` | Leitura e análise | Sem permissão de escrita |

Se o pedido cita arquivos, ou consulta finanças, e o modelo responde sem usar ferramentas, ele é cobrado uma vez. Se insistir, a tarefa termina como parcial, com aviso. O orquestrador também corrige a rota quando o modelo ignora palavras-chave claras do pedido.

## Ferramentas

| Ferramenta | Permissão | Aprovação |
| --- | --- | --- |
| `list_files`, `read_file`, `search_files` | `read_files` | |
| `analyze_code`, `check_syntax` | `read_files` | |
| `write_file` | `write_files` | Sim |
| `run_code` | `run_code` | Sim |
| `list_transactions`, `finance_summary`, `list_goals` | `read_finance` | |
| `add_transaction`, `save_goal` | `write_finance` | |
| `delete_transaction` | `write_finance` | Sim |

PDFs escaneados não têm texto extraível e são recusados com explicação. `analyze_code` usa regras simples para Python, JavaScript, TypeScript e Java; aponta suspeitas, não substitui uma ferramenta dedicada.

## Criar um agente

Exemplo: um tradutor. Crie `agents/translator/__init__.py` vazio e os dois arquivos abaixo.

`agents/translator/agent.py`:

```python
from agents.core.base import BaseAgent
from agents.core.contracts import AgentManifest, Permission


class TranslatorAgent(BaseAgent):
    manifest = AgentManifest(
        slug="translator",
        name="Tradutor",
        description="Traduz textos e documentos preservando tom e formatação.",
        specialty="tradução",
        capabilities=("Traduzir textos", "Traduzir documentos"),
        keywords=("traduzir", "traduza", "tradução"),
        tools=("read_file",),
        permissions=frozenset({Permission.READ_FILES}),
    )


AGENT = TranslatorAgent()
```

`agents/translator/prompt.md`:

```markdown
Traduza com fidelidade. Se o idioma de destino não for informado, pergunte.
```

Reinicie a API. O agente aparece na interface, no chat e nos planos do orquestrador.

Para verificações próprias, sobrescreva `review_output`, que devolve avisos exibidos ao usuário. Veja `agents/researcher/agent.py`.

## Criar uma ferramenta

1. Em `agents/tools/`, defina um modelo Pydantic com os argumentos e uma função `async` que recebe `(args, ctx)` e devolve texto. Erros esperados são `ToolError`.
2. Declare um `Tool` e inclua-o na lista `TOOLS` do módulo. Módulos novos entram em `agents/tools/__init__.py`.
3. Se ela altera ou apaga algo importante, defina `preview`. Isso a torna sensível e obriga a aprovação.
4. Para caminhos de arquivos, use sempre `resolve()` de `agents/tools/workspace.py`.

A ferramenta só enxerga o que está em `ToolContext`.
