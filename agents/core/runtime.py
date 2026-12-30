"""Execução dos agentes: permissões, aprovação, limites e tratamento de erros."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Protocol

from agents.core.contracts import (
    AgentError,
    AgentManifest,
    AgentRequest,
    AgentResult,
    ChatMessage,
    Permission,
    ResultStatus,
    ToolCall,
    ToolOutcome,
)
from agents.core.errors import (
    AgentDisabled,
    AgentSystemError,
    BudgetExceeded,
    LLMTimeout,
    ModelNotSelected,
    PermissionDenied,
    ToolError,
)
from agents.core.llm import LLMProvider, LLMRequest, LLMResponse
from agents.core.registry import AgentRegistry
from agents.core.tools import Preview, Tool, Toolbox, ToolContext, clip

logger = logging.getLogger(__name__)

# Estimativa conservadora para português; evita estourar a janela e perder o prompt de sistema.
CHARS_PER_TOKEN = 3
OUTPUT_RESERVE = 0.25
WRITE_PERMISSIONS = frozenset({Permission.WRITE_FILES, Permission.WRITE_FINANCE})


class Observer(Protocol):
    """Recebe o que acontece durante a execução para persistir e exibir."""

    async def started(self, agent: str, parent_id: str | None, request: AgentRequest, model: str) -> str: ...
    async def finished(self, execution_id: str, result: AgentResult) -> None: ...
    async def event(
        self, execution_id: str, kind: str, message: str, data: dict[str, Any] | None = None
    ) -> None: ...
    async def stream(self, execution_id: str, text: str) -> None: ...


class ApprovalGate(Protocol):
    async def request(
        self, execution_id: str, tool: str, arguments: dict[str, Any], preview: Preview
    ) -> bool:
        """Espera a decisão humana. Devolve False se for recusada ou expirar."""
        ...


@dataclass(frozen=True)
class AgentSettings:
    """Configuração de um agente feita pelo administrador."""

    enabled: bool = True
    model: str | None = None


@dataclass
class Budget:
    """Limites de uma tarefa inteira, incluindo os agentes delegados."""

    max_llm_calls: int = 40
    max_tool_calls: int = 60
    active_seconds: float = 1800
    clock: Callable[[], float] = time.monotonic
    llm_calls: int = 0
    tool_calls: int = 0
    _started: float = field(init=False)
    _paused: float = 0

    def __post_init__(self) -> None:
        self._started = self.clock()

    def exclude(self, seconds: float) -> None:
        """Desconta o tempo em que a tarefa esperou uma pessoa."""
        self._paused += seconds

    def remaining(self) -> float:
        left = self.active_seconds - (self.clock() - self._started - self._paused)
        if left <= 0:
            raise BudgetExceeded("A tarefa atingiu o tempo máximo de execução.")
        return left

    def spend_llm(self) -> None:
        if self.llm_calls >= self.max_llm_calls:
            raise BudgetExceeded("A tarefa atingiu o limite de chamadas ao modelo.")
        self.llm_calls += 1

    def spend_tool(self) -> None:
        if self.tool_calls >= self.max_tool_calls:
            raise BudgetExceeded("A tarefa atingiu o limite de uso de ferramentas.")
        self.tool_calls += 1


@dataclass
class AgentRuntime:
    """Ambiente de uma tarefa. Criado uma vez por tarefa e descartado ao final."""

    registry: AgentRegistry
    toolbox: Toolbox
    llm: LLMProvider
    observer: Observer
    approvals: ApprovalGate
    tools_context: ToolContext
    default_model: str | None = None
    model_override: str | None = None
    num_ctx: int = 8192
    agent_settings: Mapping[str, AgentSettings] = field(default_factory=dict)
    budget: Budget = field(default_factory=Budget)

    def enabled_agents(self) -> list[AgentManifest]:
        return [m for m in self.registry.manifests() if self.settings_for(m.slug).enabled]

    def settings_for(self, slug: str) -> AgentSettings:
        return self.agent_settings.get(slug, AgentSettings())

    def model_for(self, manifest: AgentManifest) -> str:
        model = (
            self.model_override
            or self.settings_for(manifest.slug).model
            or manifest.default_model
            or self.default_model
        )
        if not model:
            raise ModelNotSelected("Nenhum modelo foi selecionado. Escolha um em Configurações.")
        return model

    async def invoke(self, slug: str, request: AgentRequest, parent_id: str | None = None) -> AgentResult:
        """Executa um agente. Falhas viram um resultado estruturado; só cancelamento propaga."""
        execution_id: str | None = None
        try:
            agent = self.registry.get(slug)
            if not self.settings_for(slug).enabled:
                raise AgentDisabled(f"O agente {agent.manifest.name} está desativado.")
            model = self.model_for(agent.manifest)
            execution_id = await self.observer.started(slug, parent_id, request, model)
            result = await agent.run(request, AgentSession(self, agent.manifest, execution_id, model))
        except AgentSystemError as exc:
            result = _failure(slug, exc.code, str(exc))
        except Exception:
            logger.exception("falha inesperada no agente", extra={"agent": slug})
            result = _failure(slug, "internal_error", "O agente falhou por um erro interno. Veja os logs.")
        if execution_id is not None:
            await self.observer.finished(execution_id, result)
        return result


def _failure(slug: str, code: str, message: str) -> AgentResult:
    return AgentResult(agent=slug, status=ResultStatus.FAILED, error=AgentError(code=code, message=message))


class AgentSession:
    """Acesso controlado de um agente ao modelo, às ferramentas e aos outros agentes."""

    def __init__(self, runtime: AgentRuntime, manifest: AgentManifest, execution_id: str, model: str) -> None:
        self._runtime = runtime
        self._manifest = manifest
        self._writes_done: dict[str, ToolOutcome] = {}
        self._reads_done: dict[str, ToolOutcome] = {}
        self.execution_id = execution_id
        self.model = model

    @property
    def today(self) -> date:
        return self._runtime.tools_context.today

    def _tools(self) -> list[Tool]:
        found = (self._runtime.toolbox.get(name) for name in self._manifest.tools)
        return [t for t in found if t is not None and t.available(self._runtime.tools_context)]

    def has_tools(self) -> bool:
        return bool(self._tools())

    async def chat(
        self,
        messages: list[ChatMessage],
        *,
        history_length: int = 0,
        use_tools: bool = False,
        json_schema: dict[str, Any] | None = None,
        stream: bool = True,
    ) -> LLMResponse:
        budget = self._runtime.budget
        budget.spend_llm()
        tools = [tool.schema() for tool in self._tools()] if use_tools else []
        num_ctx = self._runtime.num_ctx
        overhead = len(json.dumps(tools, ensure_ascii=False)) if tools else 0
        allowed = int(num_ctx * CHARS_PER_TOKEN * (1 - OUTPUT_RESERVE)) - overhead
        request = LLMRequest(
            model=self.model,
            messages=fit_messages(messages, allowed, history_length),
            tools=tools,
            json_schema=json_schema,
            temperature=self._manifest.temperature,
            num_ctx=num_ctx,
        )

        async def forward(text: str) -> None:
            await self._runtime.observer.stream(self.execution_id, text)

        started = time.monotonic()
        try:
            async with asyncio.timeout(budget.remaining()):
                response = await self._runtime.llm.chat(request, forward if stream else None)
        except TimeoutError as exc:
            raise LLMTimeout("O modelo não terminou dentro do tempo máximo da tarefa.") from exc
        await self._runtime.observer.event(
            self.execution_id,
            "llm_call",
            f"Modelo {self.model} respondeu",
            {
                "duration_ms": round((time.monotonic() - started) * 1000),
                "prompt_tokens": response.prompt_tokens,
                "output_tokens": response.output_tokens,
                "tool_calls": [call.name for call in response.tool_calls],
            },
        )
        return response

    async def use_tool(self, call: ToolCall) -> ToolOutcome:
        """Executa uma ferramenta. Erros esperados voltam ao modelo como resultado."""
        self._runtime.budget.spend_tool()
        # Modelos pequenos às vezes repetem a mesma chamada; repetir duplicaria registros.
        key = json.dumps([call.name, call.arguments], sort_keys=True, ensure_ascii=False, default=str)
        previous = self._writes_done.get(key) or self._reads_done.get(key)
        if previous is not None:
            note = "Chamada idêntica já executada; não foi repetida. Resultado anterior:\n"
            return previous.model_copy(update={"output": note + previous.output})

        approved: bool | None = None
        writes = False
        try:
            tool = self._authorize(call.name)
            writes = tool.permission in WRITE_PERMISSIONS
            args = tool.parse(call.arguments)
            if tool.preview is not None:
                approved = await self._approve(tool, args, call)
                if not approved:
                    raise ToolError("A ação não foi aprovada pela pessoa responsável. Não tente de novo.")
            output = clip(await tool.handler(args, self._runtime.tools_context))
            outcome = ToolOutcome(
                tool=call.name, arguments=call.arguments, ok=True, output=output, approved=approved
            )
        except (ToolError, PermissionDenied) as exc:
            outcome = ToolOutcome(
                tool=call.name, arguments=call.arguments, ok=False, output=f"ERRO: {exc}", approved=approved
            )
        if writes and outcome.ok:
            self._reads_done.clear()  # o que foi lido antes pode ter mudado
        if outcome.ok or approved is False:
            (self._writes_done if writes else self._reads_done)[key] = outcome
        await self._runtime.observer.event(
            self.execution_id,
            "tool_call",
            f"{call.name}: {'concluída' if outcome.ok else 'falhou'}",
            {
                "arguments": call.arguments,
                "ok": outcome.ok,
                "approved": approved,
                "output": outcome.output[:2000],
            },
        )
        return outcome

    def _authorize(self, name: str) -> Tool:
        tool = self._runtime.toolbox.get(name)
        if tool is None or name not in self._manifest.tools:
            raise PermissionDenied(f"O agente {self._manifest.name} não pode usar '{name}'.")
        if tool.permission not in self._manifest.permissions:
            raise PermissionDenied(f"'{name}' exige a permissão '{tool.permission}'.")
        if not tool.available(self._runtime.tools_context):
            raise ToolError(f"'{name}' está desligada nesta instalação.")
        return tool

    async def _approve(self, tool: Tool, args: Any, call: ToolCall) -> bool:
        assert tool.preview is not None  # noqa: S101 - garantido por quem chama
        context = self._runtime.tools_context
        preview = await tool.preview(args, context)
        started = time.monotonic()
        try:
            approved = await self._runtime.approvals.request(
                self.execution_id, tool.name, call.arguments, preview
            )
        finally:
            self._runtime.budget.exclude(time.monotonic() - started)
        # A aprovação vale para o que a pessoa viu. Se o alvo mudou na espera, ela caduca.
        if approved and (await tool.preview(args, context)).fingerprint != preview.fingerprint:
            raise ToolError("O alvo mudou depois da análise; a aprovação não vale mais. Analise de novo.")
        return approved

    async def delegate(self, slug: str, request: AgentRequest) -> AgentResult:
        if Permission.DELEGATE not in self._manifest.permissions:
            raise PermissionDenied(f"O agente {self._manifest.name} não pode acionar outros agentes.")
        if slug == self._manifest.slug:
            raise PermissionDenied("Um agente não pode delegar para si mesmo.")
        return await self._runtime.invoke(slug, request, parent_id=self.execution_id)

    def colleagues(self) -> list[AgentManifest]:
        return [m for m in self._runtime.enabled_agents() if m.slug != self._manifest.slug]

    async def event(self, kind: str, message: str, data: dict[str, Any] | None = None) -> None:
        await self._runtime.observer.event(self.execution_id, kind, message, data)


def fit_messages(messages: list[ChatMessage], allowed: int, history_length: int) -> list[ChatMessage]:
    """Faz a conversa caber na janela: descarta o histórico antigo e encurta textos longos.

    O prompt de sistema nunca é cortado. `history_length` conta as mensagens logo após ele.
    """
    result = list(messages)

    def excess() -> int:
        return (
            sum(len(m.content) + sum(len(str(c.arguments)) for c in m.tool_calls) for m in result) - allowed
        )

    while history_length > 0 and excess() > 0:
        result.pop(1)
        history_length -= 1
    for keep in (1500, 400):
        for index, message in enumerate(result):
            over = excess()
            if over <= 0:
                return result
            if message.role == "system" or len(message.content) <= keep:
                continue
            size = max(keep, len(message.content) - over - 60)
            if size < len(message.content):
                result[index] = message.model_copy(update={"content": clip(message.content, size)})
    return result
