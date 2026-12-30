"""Dublês em memória para testar agentes sem banco nem rede."""

from __future__ import annotations

from collections import deque
from datetime import date
from pathlib import Path
from typing import Any

from agents.core.contracts import AgentRequest, AgentResult, ToolCall
from agents.core.llm import LLMRequest, LLMResponse, StreamCallback
from agents.core.registry import AgentRegistry
from agents.core.runtime import AgentRuntime
from agents.core.tools import Preview, ToolContext
from agents.tools import default_toolbox

TODAY = date(2026, 3, 15)


class ScriptedLLM:
    def __init__(self, *replies: LLMResponse | Exception) -> None:
        self.replies = deque(replies)
        self.requests: list[LLMRequest] = []

    async def chat(self, request: LLMRequest, on_text: StreamCallback | None = None) -> LLMResponse:
        self.requests.append(request)
        reply = self.replies.popleft()
        if isinstance(reply, Exception):
            raise reply
        if on_text:
            await on_text(reply.content)
        return reply


class RecordingObserver:
    def __init__(self) -> None:
        self.parents: dict[str, str | None] = {}
        self.results: dict[str, AgentResult] = {}
        self.events: list[tuple[str, str, dict[str, Any]]] = []

    async def started(self, agent: str, parent_id: str | None, request: AgentRequest, model: str) -> str:
        execution_id = f"{agent}-{len(self.parents)}"
        self.parents[execution_id] = parent_id
        return execution_id

    async def finished(self, execution_id: str, result: AgentResult) -> None:
        self.results[execution_id] = result

    async def event(
        self, execution_id: str, kind: str, message: str, data: dict[str, Any] | None = None
    ) -> None:
        self.events.append((execution_id, kind, data or {}))

    async def stream(self, execution_id: str, text: str) -> None:
        pass


class FixedApproval:
    def __init__(self, answer: bool = True) -> None:
        self.answer = answer
        self.previews: list[Preview] = []
        self.while_waiting = lambda: None

    async def request(
        self, execution_id: str, tool: str, arguments: dict[str, Any], preview: Preview
    ) -> bool:
        self.previews.append(preview)
        self.while_waiting()
        return self.answer


def text(content: str) -> LLMResponse:
    return LLMResponse(content=content)


def use(name: str, **arguments: Any) -> LLMResponse:
    return LLMResponse(content="", tool_calls=[ToolCall(name=name, arguments=arguments)])


def make_runtime(workspace: Path, llm: ScriptedLLM, **options: Any) -> AgentRuntime:
    toolbox = default_toolbox()
    context = options.pop("context", None) or ToolContext(workspace=workspace, today=TODAY)
    defaults: dict[str, Any] = {
        "registry": AgentRegistry(toolbox).discover(),
        "toolbox": toolbox,
        "llm": llm,
        "observer": RecordingObserver(),
        "approvals": FixedApproval(),
        "tools_context": context,
        "default_model": "fake:1b",
    }
    return AgentRuntime(**(defaults | options))
