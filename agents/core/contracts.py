"""Contratos de dados trocados entre usuário, orquestrador, agentes e modelo."""

from __future__ import annotations

from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Permission(StrEnum):
    """O que um agente pode fazer. Toda ferramenta exige exatamente uma permissão."""

    READ_FILES = "read_files"
    WRITE_FILES = "write_files"
    RUN_CODE = "run_code"
    READ_FINANCE = "read_finance"
    WRITE_FINANCE = "write_finance"
    DELEGATE = "delegate"


class ResultStatus(StrEnum):
    SUCCEEDED = "succeeded"
    PARTIAL = "partial"
    FAILED = "failed"


class AgentManifest(BaseModel):
    """Identidade e limites de um agente."""

    model_config = ConfigDict(frozen=True)

    slug: str = Field(pattern=r"^[a-z][a-z0-9_]{1,39}$")
    name: str = Field(min_length=1, max_length=80)
    description: str = Field(min_length=1, max_length=400)
    specialty: str = Field(min_length=1, max_length=200)
    capabilities: tuple[str, ...] = ()
    keywords: tuple[str, ...] = ()
    """Termos usados na escolha de agente quando o modelo não devolve um plano válido."""
    tools: tuple[str, ...] = ()
    permissions: frozenset[Permission] = frozenset()
    default_model: str | None = None
    temperature: float = Field(default=0.3, ge=0, le=2)
    max_iterations: int = Field(default=8, ge=1, le=30)


class ChatMessage(BaseModel):
    role: Literal["system", "user", "assistant", "tool"]
    content: str = ""
    tool_calls: list[ToolCall] = Field(default_factory=list)
    tool_name: str | None = None


class ToolCall(BaseModel):
    name: str
    arguments: dict[str, Any] = Field(default_factory=dict)


class ToolOutcome(BaseModel):
    """Registro do que uma ferramenta de fato fez, independente do texto do modelo."""

    tool: str
    arguments: dict[str, Any]
    ok: bool
    output: str
    approved: bool | None = None
    """None quando a ferramenta não exige aprovação."""


class StepContext(BaseModel):
    """Resultado de uma etapa anterior, repassado pelo orquestrador à seguinte."""

    agent: str
    instruction: str
    output: str


class AgentRequest(BaseModel):
    instruction: str = Field(min_length=1)
    history: list[ChatMessage] = Field(default_factory=list)
    context: list[StepContext] = Field(default_factory=list)


class AgentError(BaseModel):
    code: str
    message: str


class AgentResult(BaseModel):
    agent: str
    status: ResultStatus
    output: str = ""
    tools: list[ToolOutcome] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    error: AgentError | None = None

    @model_validator(mode="after")
    def _failed_has_error(self) -> AgentResult:
        if self.status is ResultStatus.FAILED and self.error is None:
            raise ValueError("um resultado com falha precisa informar o erro")
        return self


class PlanStep(BaseModel):
    id: int = Field(ge=1)
    agent: str
    instruction: str = Field(min_length=1)
    depends_on: list[int] = Field(default_factory=list)


class ExecutionPlan(BaseModel):
    """Plano do orquestrador. Sem etapas, `direct_reply` responde ao usuário."""

    steps: list[PlanStep] = Field(default_factory=list, max_length=6)
    direct_reply: str = ""

    @model_validator(mode="after")
    def _valid_graph(self) -> ExecutionPlan:
        seen: set[int] = set()
        for step in self.steps:
            if step.id in seen:
                raise ValueError(f"etapa repetida: {step.id}")
            # Só depender de etapas anteriores torna ciclos impossíveis.
            if not set(step.depends_on) <= seen:
                raise ValueError(f"a etapa {step.id} depende de uma etapa que não veio antes")
            seen.add(step.id)
        if not self.steps and not self.direct_reply.strip():
            raise ValueError("o plano não tem etapas nem resposta")
        return self


ChatMessage.model_rebuild()
