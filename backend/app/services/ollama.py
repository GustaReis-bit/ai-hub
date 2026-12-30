"""Cliente do Ollama. Implementa o contrato `LLMProvider` usado pelos agentes."""

from __future__ import annotations

import asyncio
import json
import re
import shutil
from typing import Any

import httpx
from pydantic import BaseModel, Field

from agents.core.contracts import ChatMessage, ToolCall
from agents.core.errors import LLMError, LLMTimeout, LLMUnavailable, ModelNotFound
from agents.core.llm import LLMRequest, LLMResponse, StreamCallback

THINKING = re.compile(r"<think>.*?(</think>|$)", re.DOTALL)


class OllamaModel(BaseModel):
    name: str
    size_bytes: int = 0
    parameters: str | None = None
    quantization: str | None = None


class OllamaStatus(BaseModel):
    base_url: str
    installed: bool | None
    """Presença do programa neste computador. None quando o endereço é de outra máquina."""
    reachable: bool
    version: str | None = None
    models: list[OllamaModel] = Field(default_factory=list)
    error: str | None = None


class OllamaClient:
    def __init__(self, http: httpx.AsyncClient, base_url: str, gate: asyncio.Semaphore) -> None:
        self._http = http
        self.base_url = base_url.rstrip("/")
        self._gate = gate
        self._capabilities: dict[str, frozenset[str] | None] = {}

    async def status(self) -> OllamaStatus:
        local = httpx.URL(self.base_url).host in {"localhost", "127.0.0.1", "::1"}
        installed = shutil.which("ollama") is not None if local else None
        try:
            version, tags = await asyncio.gather(
                self._http.get(f"{self.base_url}/api/version", timeout=4),
                self._http.get(f"{self.base_url}/api/tags", timeout=4),
            )
            version.raise_for_status()
            tags.raise_for_status()
            models = [
                OllamaModel(
                    name=item["name"],
                    size_bytes=item.get("size") or 0,
                    parameters=(item.get("details") or {}).get("parameter_size"),
                    quantization=(item.get("details") or {}).get("quantization_level"),
                )
                for item in tags.json().get("models") or []
            ]
            number = version.json().get("version")
        except httpx.TransportError:
            return OllamaStatus(
                base_url=self.base_url, installed=installed, reachable=False, error=self._offline()
            )
        except (httpx.HTTPStatusError, ValueError, KeyError, TypeError, AttributeError):
            return OllamaStatus(
                base_url=self.base_url,
                installed=installed,
                reachable=False,
                error=f"O serviço em {self.base_url} respondeu, mas não parece ser o Ollama.",
            )
        # Se o serviço local responde, ele está instalado, mesmo fora do PATH deste processo.
        return OllamaStatus(
            base_url=self.base_url, installed=local or None, reachable=True, version=number, models=models
        )

    def _offline(self) -> str:
        return f"Não foi possível conectar ao Ollama em {self.base_url}."

    async def _capabilities_of(self, model: str) -> frozenset[str] | None:
        """Recursos do modelo. None quando o Ollama é antigo e não informa."""
        if model not in self._capabilities:
            response = await self._http.post(f"{self.base_url}/api/show", json={"model": model}, timeout=15)
            if response.status_code == 404:
                raise ModelNotFound(f"O modelo {model} não está instalado no Ollama.")
            listed = response.json().get("capabilities") if response.is_success else None
            self._capabilities[model] = frozenset(listed) if listed else None
        return self._capabilities[model]

    async def chat(self, request: LLMRequest, on_text: StreamCallback | None = None) -> LLMResponse:
        try:
            async with self._gate:
                capabilities = await self._capabilities_of(request.model)
                tools = request.tools
                if tools and capabilities is not None and "tools" not in capabilities:
                    tools = []
                try:
                    response = await self._stream(request, tools, capabilities, on_text)
                except _ToolsRejected:
                    tools = []
                    response = await self._stream(request, tools, capabilities, on_text)
                response.tools_supported = bool(tools) or not request.tools
                return response
        except httpx.TimeoutException as exc:
            raise LLMTimeout("O modelo ficou tempo demais sem responder.") from exc
        except httpx.TransportError as exc:
            raise LLMUnavailable(self._offline()) from exc
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            raise LLMError("O Ollama devolveu uma resposta em formato inesperado.") from exc

    async def _stream(
        self,
        request: LLMRequest,
        tools: list[dict[str, Any]],
        capabilities: frozenset[str] | None,
        on_text: StreamCallback | None,
    ) -> LLMResponse:
        payload: dict[str, Any] = {
            "model": request.model,
            "messages": [_encode(message) for message in request.messages],
            "stream": True,
            "options": {"temperature": request.temperature, "num_ctx": request.num_ctx},
        }
        if tools:
            payload["tools"] = tools
        if request.json_schema is not None:
            payload["format"] = request.json_schema
        if capabilities and "thinking" in capabilities:
            # O raciocínio estendido multiplica o tempo de resposta em CPU.
            payload["think"] = False

        text: list[str] = []
        calls: list[ToolCall] = []
        final: dict[str, Any] = {}
        async with self._http.stream("POST", f"{self.base_url}/api/chat", json=payload) as response:
            if response.is_error:
                await response.aread()
                raise _http_error(response, request.model, bool(tools))
            async for line in response.aiter_lines():
                if not line.strip():
                    continue
                chunk = json.loads(line)
                if error := chunk.get("error"):
                    raise LLMError(f"O Ollama interrompeu a resposta: {error}")
                message = chunk.get("message") or {}
                for call in message.get("tool_calls") or []:
                    function = call["function"]
                    arguments = function.get("arguments") or {}
                    if isinstance(arguments, str):
                        arguments = json.loads(arguments)
                    calls.append(ToolCall(name=function["name"], arguments=arguments))
                if piece := message.get("content"):
                    text.append(piece)
                    if on_text is not None:
                        await on_text(THINKING.sub("", "".join(text)).strip())
                if chunk.get("done"):
                    final = chunk
        if not final:
            raise LLMError("A resposta do Ollama terminou antes da hora.")
        return LLMResponse(
            content=THINKING.sub("", "".join(text)).strip(),
            tool_calls=calls,
            prompt_tokens=final.get("prompt_eval_count") or 0,
            output_tokens=final.get("eval_count") or 0,
        )


class _ToolsRejected(Exception):
    pass


def _http_error(response: httpx.Response, model: str, sent_tools: bool) -> Exception:
    try:
        detail = str(response.json().get("error", ""))
    except (ValueError, AttributeError):
        detail = ""
    if sent_tools and response.status_code == 400 and "does not support tools" in detail:
        return _ToolsRejected()
    if response.status_code == 404:
        return ModelNotFound(f"O modelo {model} não está instalado no Ollama.")
    if "memory" in detail.lower():
        return LLMError(f"Memória insuficiente para o modelo {model}. Escolha um modelo menor. ({detail})")
    return LLMError(f"O Ollama recusou o pedido (HTTP {response.status_code}). {detail}".strip())


def _encode(message: ChatMessage) -> dict[str, Any]:
    encoded: dict[str, Any] = {"role": message.role, "content": message.content}
    if message.tool_calls:
        encoded["tool_calls"] = [
            {"function": {"name": call.name, "arguments": call.arguments}} for call in message.tool_calls
        ]
    if message.tool_name:
        encoded["tool_name"] = message.tool_name
    return encoded
