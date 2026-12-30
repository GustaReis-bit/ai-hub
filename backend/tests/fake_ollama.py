"""Servidor que fala o protocolo HTTP do Ollama, para testar sem baixar um modelo.

Nos testes as respostas são enfileiradas. Fora deles, `python backend/tests/fake_ollama.py`
sobe um servidor na porta 11435 com respostas fixas por regra. Não é inteligência artificial.
"""

from __future__ import annotations

import asyncio
import json
import re
from collections import deque
from collections.abc import AsyncIterator
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse


def say(text: str) -> dict[str, Any]:
    return {"content": text}


def call(name: str, **arguments: Any) -> dict[str, Any]:
    return {"content": "", "tool_calls": [{"function": {"name": name, "arguments": arguments}}]}


def plan(*steps: tuple[str, str, list[int]], reply: str = "") -> dict[str, Any]:
    items = [
        {"id": i, "agent": agent, "instruction": text, "depends_on": deps}
        for i, (agent, text, deps) in enumerate(steps, start=1)
    ]
    return say(json.dumps({"steps": items, "direct_reply": reply}))


class FakeOllama:
    def __init__(self, delay: float = 0) -> None:
        self.replies: deque[dict[str, Any]] = deque()
        self.requests: list[dict[str, Any]] = []
        self.capabilities = ["completion", "tools"]
        self.models = ["fake:1b"]
        self.hold: asyncio.Event | None = None
        self.delay = delay
        self.app = FastAPI()
        self.app.get("/api/version")(self.version)
        self.app.get("/api/tags")(self.tags)
        self.app.post("/api/show", response_model=None)(self.show)
        self.app.post("/api/chat", response_model=None)(self.chat)

    async def version(self) -> dict[str, str]:
        return {"version": "0.0.0-fake"}

    async def tags(self) -> dict[str, Any]:
        details = {"parameter_size": "1B", "quantization_level": "Q4"}
        return {"models": [{"name": n, "size": 1_000_000_000, "details": details} for n in self.models]}

    async def show(self, request: Request) -> Any:
        if (await request.json())["model"] not in self.models:
            return JSONResponse({"error": "model not found"}, 404)
        return {"capabilities": self.capabilities}

    async def chat(self, request: Request) -> Any:
        body = await request.json()
        self.requests.append(body)
        if self.hold is not None:
            await self.hold.wait()
        reply = self.replies.popleft() if self.replies else rule_based(body)
        if "http_status" in reply:
            return JSONResponse({"error": reply["error"]}, reply["http_status"])
        return StreamingResponse(self._lines(reply), media_type="application/x-ndjson")

    async def _lines(self, reply: dict[str, Any]) -> AsyncIterator[str]:
        for piece in re.findall(r"\S+\s*|\s+", reply["content"]):
            await asyncio.sleep(self.delay)
            yield json.dumps({"message": {"role": "assistant", "content": piece}, "done": False}) + "\n"
        message = {"role": "assistant", "content": "", "tool_calls": reply.get("tool_calls", [])}
        yield (
            json.dumps({"message": message, "done": True, "prompt_eval_count": 10, "eval_count": 5}) + "\n"
        )


def rule_based(body: dict[str, Any]) -> dict[str, Any]:
    """Respostas previsíveis para usar a interface sem modelo."""
    last = body["messages"][-1]
    user = next(m["content"] for m in reversed(body["messages"]) if m["role"] == "user").casefold()
    if "format" in body:
        if "gastei" in user:
            return plan(("finance", "Registrar a despesa informada.", []))
        if "crie" in user and "revise" in user:
            return plan(
                ("developer", "Criar o arquivo saudacao.py.", []),
                ("code_reviewer", "Revisar o código da etapa anterior.", [1]),
            )
        return plan(reply="Resposta fixa do servidor falso: este não é um modelo de verdade.")
    tools = {t["function"]["name"] for t in body.get("tools", [])}
    if last["role"] == "tool":
        return say(f"Resultado da ferramenta:\n\n> {last['content']}")
    if "add_transaction" in tools and (amount := re.search(r"(\d+)(?:,(\d{2}))?", user)):
        value = f"{amount[1]}.{amount[2] or '00'}"
        return call("add_transaction", kind="despesa", amount=value, description="mercado")
    if "write_file" in tools and "saudacao.py" in user:
        code = 'def saudar(nome: str) -> str:\n    return f"Olá, {nome}!"\n'
        return call("write_file", path="saudacao.py", content=code)
    return say(
        "## Resposta fixa\n\nTexto do servidor falso, com **negrito**, `código` e uma tabela.\n\n"
        "| Item | Valor |\n| --- | --- |\n| A | 1 |\n\n```python\nprint('olá')\n```"
    )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(FakeOllama(delay=0.06).app, host="127.0.0.1", port=11435)
