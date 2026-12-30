"""Controle financeiro pessoal. Só registra e analisa: nunca movimenta dinheiro.

Todas as contas são feitas aqui, com Decimal. O modelo apenas interpreta o resultado.
"""

from __future__ import annotations

import re
import unicodedata
from calendar import monthrange
from collections import defaultdict
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, Field, model_validator

from agents.core.contracts import Permission
from agents.core.errors import ToolError
from agents.core.tools import FinanceStore, Preview, Tool, ToolContext, TransactionData

CENT = Decimal("0.01")
Money = Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=2)]

CATEGORY_TERMS: dict[str, tuple[str, ...]] = {
    "Alimentação": (
        "mercado",
        "supermercado",
        "restaurante",
        "lanche",
        "ifood",
        "padaria",
        "almoco",
        "jantar",
        "cafe",
        "pizza",
    ),
    "Transporte": (
        "uber",
        "99",
        "gasolina",
        "combustivel",
        "onibus",
        "metro",
        "estacionamento",
        "passagem",
        "pedagio",
    ),
    "Moradia": ("aluguel", "condominio", "luz", "energia", "agua", "internet", "gas", "iptu"),
    "Saúde": ("farmacia", "medico", "consulta", "exame", "dentista", "remedio", "academia"),
    "Educação": ("curso", "livro", "faculdade", "escola", "mensalidade", "apostila"),
    "Lazer": ("cinema", "netflix", "spotify", "jogo", "viagem", "show", "bar"),
    "Salário": ("salario", "pagamento", "holerite", "adiantamento"),
    "Renda extra": ("freela", "freelance", "venda", "comissao", "bico"),
}


def _plain(text: str) -> str:
    return "".join(
        c for c in unicodedata.normalize("NFD", text.casefold()) if unicodedata.category(c) != "Mn"
    )


def categorize(description: str) -> str:
    words = set("".join(c if c.isalnum() else " " for c in _plain(description)).split())
    for category, terms in CATEGORY_TERMS.items():
        if words.intersection(terms):
            return category
    return "Outros"


def brl(value: Decimal) -> str:
    text = f"{abs(value.quantize(CENT, ROUND_HALF_UP)):,.2f}"
    sign = "-" if value < 0 else ""
    return f"{sign}R$ {text.replace(',', '_').replace('.', ',').replace('_', '.')}"


def percent(part: Decimal, whole: Decimal) -> str:
    return f"{(part / whole * 100).quantize(Decimal('0.1'), ROUND_HALF_UP)}%".replace(".", ",")


NUMBER = re.compile(
    r"(?<![\w.,])(\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:[.,]\d+)?)(?:\s*(mil|k)\b)?", re.IGNORECASE
)


def amounts_in(text: str) -> set[Decimal]:
    """Números escritos pela pessoa, nos formatos 49,90, 49.90, 1.250,50, 1.250 e 2 mil."""
    found: set[Decimal] = set()
    for digits, thousands in NUMBER.findall(re.sub(r"(?i)r\$", " ", text)):
        if re.fullmatch(r"\d{1,3}(\.\d{3})+(,\d+)?", digits):
            digits = digits.replace(".", "")
        found.add(Decimal(digits.replace(",", ".")) * (1000 if thousands else 1))
    return found


def _check_amounts(ctx: ToolContext, *amounts: Decimal | None) -> None:
    """Recusa valores que a pessoa não escreveu: o modelo erra a vírgula e inventa números."""
    written = amounts_in(ctx.user_text)
    for amount in amounts:
        if amount is not None and amount != 0 and amount not in written:
            options = ", ".join(str(value) for value in sorted(written)) or "nenhum"
            raise ToolError(
                f"O valor {amount} não está no que o usuário escreveu, e nada foi gravado. "
                f"Números escritos por ele: {options}. Use o valor exato ou peça que ele o informe em algarismos."
            )


def _store(ctx: ToolContext) -> FinanceStore:
    if ctx.finance is None:
        raise ToolError("O armazenamento financeiro não está disponível.")
    return ctx.finance


def _line(item: TransactionData) -> str:
    sign = "+" if item.kind == "receita" else "-"
    when = item.occurred_on.strftime("%d/%m/%Y")
    return f"#{item.id} {when} {sign}{brl(item.amount)} [{item.category}] {item.description}"


class AddTransactionArgs(BaseModel):
    kind: Literal["receita", "despesa"]
    amount: Money = Field(description="Valor positivo em reais, com ponto decimal. Ex.: 49.90")
    description: str = Field(min_length=1, max_length=200)
    category: str | None = Field(default=None, max_length=60, description="Omita para classificar sozinho")
    occurred_on: date | None = Field(default=None, description="AAAA-MM-DD. Omita se foi hoje")


async def add_transaction(args: AddTransactionArgs, ctx: ToolContext) -> str:
    _check_amounts(ctx, args.amount)
    category = (args.category or "").strip() or categorize(args.description)
    saved = await _store(ctx).add_transaction(
        args.kind, args.amount, category, args.description.strip(), args.occurred_on or ctx.today
    )
    return f"Registrado: {_line(saved)}"


class Period(BaseModel):
    start: date | None = Field(default=None, description="Início, AAAA-MM-DD")
    end: date | None = Field(default=None, description="Fim, AAAA-MM-DD")

    @model_validator(mode="after")
    def _ordered(self) -> Period:
        if self.start and self.end and self.start > self.end:
            raise ValueError("o início é posterior ao fim")
        return self


class ListTransactionsArgs(Period):
    category: str | None = None
    limit: int = Field(default=50, ge=1, le=200)


async def list_transactions(args: ListTransactionsArgs, ctx: ToolContext) -> str:
    items = await _store(ctx).list_transactions(args.start, args.end, args.category, args.limit)
    if not items:
        return "Nenhuma movimentação encontrada."
    note = f"\n[mostrando no máximo {args.limit}]" if len(items) == args.limit else ""
    return "\n".join(_line(item) for item in items) + note


class SummaryArgs(Period):
    """Sem datas, resume o mês atual."""


def _totals(items: list[TransactionData]) -> tuple[Decimal, Decimal, dict[str, Decimal]]:
    income = sum((i.amount for i in items if i.kind == "receita"), Decimal(0))
    by_category: dict[str, Decimal] = defaultdict(Decimal)
    for item in items:
        if item.kind == "despesa":
            by_category[item.category] += item.amount
    return income, sum(by_category.values(), Decimal(0)), dict(by_category)


def _previous(start: date, end: date) -> tuple[date, date]:
    """Período anterior comparável: o mesmo trecho do mês passado ou igual número de dias."""
    if start.day == 1 and (start.year, start.month) == (end.year, end.month):
        before = start - timedelta(days=1)
        days = monthrange(before.year, before.month)[1]
        whole_month = end.day == monthrange(end.year, end.month)[1]
        return before.replace(day=1), before if whole_month else before.replace(day=min(end.day, days))
    last = start - timedelta(days=1)
    return last - (end - start), last


async def finance_summary(args: SummaryArgs, ctx: ToolContext) -> str:
    end = args.end or ctx.today
    start = args.start or end.replace(day=1)
    if start > end:
        raise ToolError("O início do período é posterior ao fim.")
    store = _store(ctx)
    items = await store.list_transactions(start, end, None, None)
    everything = await store.list_transactions(None, None, None, None)
    if not everything:
        return "Ainda não há movimentações registradas."
    income, spent, by_category = _totals(items)
    all_income, all_spent, _ = _totals(everything)
    lines = [
        f"Período: {start:%d/%m/%Y} a {end:%d/%m/%Y} ({len(items)} movimentações)",
        f"Receitas: {brl(income)}",
        f"Despesas: {brl(spent)}",
        f"Resultado do período: {brl(income - spent)}",
        f"Saldo acumulado de todos os registros: {brl(all_income - all_spent)}",
    ]
    if income > 0:
        lines.append(f"Despesas sobre receitas: {percent(spent, income)}")
    if spent > 0:
        before_start, before_end = _previous(start, end)
        _, before_spent, before_categories = _totals(
            await store.list_transactions(before_start, before_end, None, None)
        )
        lines.append(f"Comparação com {before_start:%d/%m/%Y} a {before_end:%d/%m/%Y}: {brl(before_spent)}")
        lines.append("Despesas por categoria:")
        for name, total in sorted(by_category.items(), key=lambda pair: -pair[1]):
            lines.append(
                f"- {name}: {brl(total)} ({percent(total, spent)}); antes {brl(before_categories.get(name, Decimal(0)))}"
            )
        biggest = sorted((i for i in items if i.kind == "despesa"), key=lambda i: -i.amount)[:3]
        lines.append("Maiores despesas: " + "; ".join(_line(i) for i in biggest))
    return "\n".join(lines)


class DeleteTransactionArgs(BaseModel):
    transaction_id: int = Field(ge=1, description="Número mostrado após # na listagem")


async def preview_delete(args: DeleteTransactionArgs, ctx: ToolContext) -> Preview:
    item = await _store(ctx).get_transaction(args.transaction_id)
    if item is None:
        raise ToolError(f"A movimentação #{args.transaction_id} não existe.")
    return Preview("Excluir uma movimentação financeira", _line(item), item.model_dump_json())


async def delete_transaction(args: DeleteTransactionArgs, ctx: ToolContext) -> str:
    if not await _store(ctx).delete_transaction(args.transaction_id):
        raise ToolError(f"A movimentação #{args.transaction_id} não existe.")
    return f"Movimentação #{args.transaction_id} excluída."


class SaveGoalArgs(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    target_amount: Money = Field(description="Valor total da meta em reais")
    saved_amount: Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=2)] | None = Field(
        default=None, description="Total já guardado. Omita para manter o atual"
    )
    due_date: date | None = Field(default=None, description="Prazo, AAAA-MM-DD")


async def save_goal(args: SaveGoalArgs, ctx: ToolContext) -> str:
    _check_amounts(ctx, args.target_amount, args.saved_amount)
    goal = await _store(ctx).save_goal(
        args.name.strip(), args.target_amount, args.saved_amount, args.due_date
    )
    return f"Meta salva: {goal.name}, {brl(goal.saved_amount)} de {brl(goal.target_amount)}."


class NoArgs(BaseModel):
    pass


async def list_goals(args: NoArgs, ctx: ToolContext) -> str:
    goals = await _store(ctx).list_goals()
    if not goals:
        return "Nenhuma meta cadastrada."
    lines: list[str] = []
    for goal in goals:
        missing = max(goal.target_amount - goal.saved_amount, Decimal(0))
        text = (
            f"{goal.name}: {brl(goal.saved_amount)} de {brl(goal.target_amount)} "
            f"({percent(goal.saved_amount, goal.target_amount)}), faltam {brl(missing)}"
        )
        if goal.due_date:
            text += f", prazo {goal.due_date:%d/%m/%Y}"
            months = (goal.due_date.year - ctx.today.year) * 12 + goal.due_date.month - ctx.today.month
            if missing and goal.due_date < ctx.today:
                text += " (vencido)"
            elif missing:
                text += f", guardar {brl(missing / max(months, 1))} por mês"
        lines.append(text)
    return "\n".join(lines)


TOOLS = [
    Tool(
        "add_transaction",
        "Registra uma receita ou despesa no controle pessoal. Não movimenta dinheiro.",
        AddTransactionArgs,
        Permission.WRITE_FINANCE,
        add_transaction,
    ),
    Tool(
        "list_transactions",
        "Lista as movimentações registradas, das mais recentes às mais antigas.",
        ListTransactionsArgs,
        Permission.READ_FINANCE,
        list_transactions,
    ),
    Tool(
        "finance_summary",
        "Calcula saldo, totais por categoria e comparação com o período anterior. Sem datas, usa o mês atual.",
        SummaryArgs,
        Permission.READ_FINANCE,
        finance_summary,
    ),
    Tool(
        "delete_transaction",
        "Exclui uma movimentação. Exige aprovação.",
        DeleteTransactionArgs,
        Permission.WRITE_FINANCE,
        delete_transaction,
        preview=preview_delete,
    ),
    Tool(
        "save_goal",
        "Cria uma meta de economia ou atualiza a que tiver o mesmo nome.",
        SaveGoalArgs,
        Permission.WRITE_FINANCE,
        save_goal,
    ),
    Tool(
        "list_goals",
        "Mostra as metas com progresso, quanto falta e quanto guardar por mês.",
        NoArgs,
        Permission.READ_FINANCE,
        list_goals,
    ),
]
