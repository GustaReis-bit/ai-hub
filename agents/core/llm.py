"""Contrato com o provedor de modelos. Trocar o Ollama é implementar `LLMProvider`."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any, Protocol

from pydantic import BaseModel, Field

from agents.core.contracts import ChatMessage, ToolCall

StreamCallback = Callable[[str], Awaitable[None]]


class LLMRequest(BaseModel):
    model: str
    messages: list[ChatMessage]
    tools: list[dict[str, Any]] = Field(default_factory=list)
    json_schema: dict[str, Any] | None = None
    temperature: float = 0.3
    num_ctx: int = 8192


class LLMResponse(BaseModel):
    content: str
    tool_calls: list[ToolCall] = Field(default_factory=list)
    tools_supported: bool = True
    """False quando o modelo não aceita ferramentas e respondeu sem elas."""
    prompt_tokens: int = 0
    output_tokens: int = 0


class LLMProvider(Protocol):
    async def chat(self, request: LLMRequest, on_text: StreamCallback | None = None) -> LLMResponse: ...
