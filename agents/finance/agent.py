import re

from agents.core.base import BaseAgent
from agents.core.contracts import AgentManifest, AgentRequest, Permission, ToolOutcome
from agents.tools.finance import amounts_in, brl

# Números ou consultas a registros: sem ferramenta, a resposta seria inventada.
NEEDS_RECORDS = re.compile(
    r"\d|\b(saldo|gast\w+|despesas?|receitas?|metas?|relat[óo]rio|movimenta\w+|economizar)\b", re.IGNORECASE
)
MONEY = re.compile(r"R\$\s*(\d+(?:[.,]\d+)*)")


class FinanceAgent(BaseAgent):
    manifest = AgentManifest(
        slug="finance",
        name="Financeiro",
        description="Registra receitas e despesas, calcula saldo, analisa gastos e acompanha metas.",
        specialty="finanças pessoais",
        capabilities=(
            "Registrar e categorizar movimentações",
            "Calcular saldo",
            "Identificar padrões de consumo",
            "Criar relatórios",
            "Acompanhar metas",
            "Sugerir economias",
        ),
        keywords=(
            "gastei",
            "gasto",
            "gastos",
            "despesa",
            "despesas",
            "receita",
            "receitas",
            "salário",
            "saldo",
            "recebi",
            "paguei",
            "dinheiro",
            "economizar",
            "orçamento",
            "meta",
            "reais",
            "finanças",
            "r$",
        ),
        tools=(
            "add_transaction",
            "list_transactions",
            "finance_summary",
            "delete_transaction",
            "save_goal",
            "list_goals",
        ),
        permissions=frozenset({Permission.READ_FINANCE, Permission.WRITE_FINANCE}),
        temperature=0.1,
    )

    def tool_reminder(self, request: AgentRequest) -> str | None:
        if not NEEDS_RECORDS.search(request.instruction):
            return None
        return (
            "Comece chamando uma ferramenta. Para registrar, chame add_transaction. Para saldo ou gastos, "
            "chame finance_summary. Para metas, use save_goal ou list_goals. Só depois responda."
        )

    def review_output(self, output: str, request: AgentRequest, outcomes: list[ToolOutcome]) -> list[str]:
        warnings: list[str] = []
        claims = any(word in output.casefold() for word in ("registrad", "registrei", "salvei", "excluí"))
        changed = any(
            o.ok and o.tool in {"add_transaction", "delete_transaction", "save_goal"} for o in outcomes
        )
        consulted = any(o.ok for o in outcomes)
        if claims and not changed and not consulted:
            warnings.append("A resposta fala em registro, mas nada foi gravado nesta execução.")
        sources = [
            request.instruction,
            *(m.content for m in request.history),
            *(c.output for c in request.context),
        ]
        sources += [o.output for o in outcomes if o.ok]
        known = amounts_in("\n".join(sources))
        unknown = sorted(value for value in amounts_in(" ".join(MONEY.findall(output))) if value not in known)
        if unknown:
            listed = ", ".join(brl(value) for value in unknown)
            warnings.append(f"Valores que não vieram dos seus registros, não confie neles: {listed}.")
        return warnings


AGENT = FinanceAgent()
