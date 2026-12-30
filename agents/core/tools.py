"""Definição e validação de ferramentas."""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any, Protocol

from pydantic import BaseModel, ValidationError

from agents.core.contracts import Permission
from agents.core.errors import ToolError

MAX_TOOL_OUTPUT = 12_000


class TransactionData(BaseModel):
    id: int
    kind: str
    amount: Decimal
    category: str
    description: str
    occurred_on: date


class GoalData(BaseModel):
    id: int
    name: str
    target_amount: Decimal
    saved_amount: Decimal
    due_date: date | None


class FinanceStore(Protocol):
    """Acesso aos dados financeiros já restrito ao usuário da tarefa."""

    async def add_transaction(
        self, kind: str, amount: Decimal, category: str, description: str, occurred_on: date
    ) -> TransactionData: ...
    async def list_transactions(
        self, start: date | None, end: date | None, category: str | None, limit: int | None
    ) -> list[TransactionData]: ...
    async def get_transaction(self, transaction_id: int) -> TransactionData | None: ...
    async def delete_transaction(self, transaction_id: int) -> bool: ...
    async def save_goal(
        self, name: str, target_amount: Decimal, saved_amount: Decimal | None, due_date: date | None
    ) -> GoalData: ...
    async def list_goals(self) -> list[GoalData]: ...


class Sandbox(Protocol):
    async def run(self, runtime: str, args: list[str], workspace: Path) -> str: ...


@dataclass
class ToolContext:
    """Tudo o que uma ferramenta enxerga. Não existe acesso fora daqui."""

    workspace: Path
    today: date
    finance: FinanceStore | None = None
    sandbox: Sandbox | None = None
    user_text: str = ""
    """O que a pessoa escreveu, sem passar pelo modelo. Serve para conferir valores."""
    read_files: dict[str, str] = field(default_factory=dict)
    """Arquivos lidos na execução e o hash do conteúdo visto pelo agente."""


@dataclass(frozen=True)
class Preview:
    """O que a pessoa vê antes de aprovar. `fingerprint` identifica o estado avaliado."""

    summary: str
    detail: str
    fingerprint: str


type Handler = Callable[[Any, ToolContext], Awaitable[str]]
type Previewer = Callable[[Any, ToolContext], Awaitable[Preview]]


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    args_model: type[BaseModel]
    permission: Permission
    handler: Handler
    preview: Previewer | None = None
    """Quando definido, a ferramenta é sensível e só roda com aprovação humana."""
    available: Callable[[ToolContext], bool] = lambda _ctx: True

    @property
    def sensitive(self) -> bool:
        return self.preview is not None

    def schema(self) -> dict[str, Any]:
        parameters = self.args_model.model_json_schema()
        parameters.pop("title", None)
        return {
            "type": "function",
            "function": {"name": self.name, "description": self.description, "parameters": parameters},
        }

    def parse(self, arguments: dict[str, Any]) -> BaseModel:
        try:
            return self.args_model.model_validate(arguments)
        except ValidationError as exc:
            problems = "; ".join(
                f"{'.'.join(map(str, e['loc'])) or 'argumentos'}: {e['msg']}" for e in exc.errors()
            )
            raise ToolError(f"Argumentos inválidos para {self.name}: {problems}") from exc


class Toolbox:
    def __init__(self, tools: Iterable[Tool]) -> None:
        self._tools: dict[str, Tool] = {}
        for tool in tools:
            if tool.name in self._tools:
                raise ValueError(f"ferramenta duplicada: {tool.name}")
            self._tools[tool.name] = tool

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    def all(self) -> list[Tool]:
        return list(self._tools.values())


def clip(text: str, limit: int = MAX_TOOL_OUTPUT) -> str:
    if len(text) <= limit:
        return text
    return f"{text[:limit]}\n[... saída cortada: {len(text) - limit} caracteres omitidos]"
