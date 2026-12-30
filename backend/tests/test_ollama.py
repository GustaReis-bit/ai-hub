from __future__ import annotations

import asyncio

import httpx
import pytest

from agents.core.contracts import ChatMessage
from agents.core.errors import LLMError, LLMTimeout, LLMUnavailable, ModelNotFound
from agents.core.llm import LLMRequest
from app.services.ollama import OllamaClient
from tests.fake_ollama import FakeOllama, call, say

TOOL = {"type": "function", "function": {"name": "t", "description": "", "parameters": {}}}


def client(transport: httpx.AsyncBaseTransport, url: str = "http://ollama.test") -> OllamaClient:
    return OllamaClient(httpx.AsyncClient(transport=transport), url, asyncio.Semaphore(1))


def request(**extra) -> LLMRequest:
    return LLMRequest(model="fake:1b", messages=[ChatMessage(role="user", content="oi")], **extra)


def failing(error: type[httpx.TransportError]) -> httpx.MockTransport:
    def handler(_: httpx.Request) -> httpx.Response:
        raise error("falha")

    return httpx.MockTransport(handler)


async def test_status_lists_models(ollama: FakeOllama) -> None:
    status = await client(httpx.ASGITransport(app=ollama.app)).status()
    assert status.reachable
    assert status.installed is None  # outra máquina: não dá para saber
    assert [m.name for m in status.models] == ["fake:1b"]


async def test_status_when_offline() -> None:
    status = await client(failing(httpx.ConnectError), "http://127.0.0.1:1").status()
    assert not status.reachable
    assert status.models == []
    assert "Não foi possível conectar" in (status.error or "")


async def test_status_when_another_service_answers() -> None:
    page = httpx.MockTransport(lambda _: httpx.Response(200, text="<html>"))
    status = await client(page).status()
    assert not status.reachable
    assert "não parece ser o Ollama" in (status.error or "")


async def test_chat_streams_and_reads_tool_calls(ollama: FakeOllama) -> None:
    ollama.replies += [say("uma resposta longa"), call("t", a=1)]
    api = client(httpx.ASGITransport(app=ollama.app))
    seen: list[str] = []

    async def collect(text: str) -> None:
        seen.append(text)

    first = await api.chat(request(), collect)
    assert first.content == "uma resposta longa"
    assert seen == ["uma", "uma resposta", "uma resposta longa"]
    assert (first.prompt_tokens, first.output_tokens) == (10, 5)
    second = await api.chat(request(tools=[TOOL]))
    assert (second.tool_calls[0].name, second.tool_calls[0].arguments) == ("t", {"a": 1})


async def test_reasoning_is_removed(ollama: FakeOllama) -> None:
    ollama.replies.append(say("<think>pensando alto</think>resposta"))
    assert (await client(httpx.ASGITransport(app=ollama.app)).chat(request())).content == "resposta"


async def test_model_without_tool_support(ollama: FakeOllama) -> None:
    ollama.capabilities = ["completion"]
    ollama.replies.append(say("oi"))
    response = await client(httpx.ASGITransport(app=ollama.app)).chat(request(tools=[TOOL]))
    assert not response.tools_supported
    assert "tools" not in ollama.requests[0]


async def test_old_server_that_rejects_tools(ollama: FakeOllama) -> None:
    ollama.capabilities = []
    ollama.replies += [{"http_status": 400, "error": "fake:1b does not support tools"}, say("oi")]
    response = await client(httpx.ASGITransport(app=ollama.app)).chat(request(tools=[TOOL]))
    assert (response.content, response.tools_supported) == ("oi", False)


async def test_missing_model(ollama: FakeOllama) -> None:
    ollama.models = []
    with pytest.raises(ModelNotFound, match="não está instalado"):
        await client(httpx.ASGITransport(app=ollama.app)).chat(request())


async def test_out_of_memory_is_explained(ollama: FakeOllama) -> None:
    ollama.replies.append({"http_status": 500, "error": "model requires more system memory"})
    with pytest.raises(LLMError, match="Memória insuficiente"):
        await client(httpx.ASGITransport(app=ollama.app)).chat(request())


@pytest.mark.parametrize(
    ("transport_error", "expected"),
    [
        (httpx.ConnectError, LLMUnavailable),
        (httpx.ReadTimeout, LLMTimeout),
        (httpx.ReadError, LLMUnavailable),
    ],
)
async def test_connection_errors(transport_error, expected) -> None:
    with pytest.raises(expected):
        await client(failing(transport_error)).chat(request())


@pytest.mark.parametrize("body", ['{"message": {"content": "meia"}}', "lixo", '{"error": "parou"}'])
async def test_broken_stream_is_an_error_not_a_short_answer(body: str) -> None:
    def handler(incoming: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={}) if "show" in incoming.url.path else httpx.Response(200, text=body)

    with pytest.raises(LLMError):
        await client(httpx.MockTransport(handler)).chat(request())
