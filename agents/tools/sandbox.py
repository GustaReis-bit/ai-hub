"""Execução de código em contêiner descartável. Desligada por padrão; sempre pede aprovação."""

from __future__ import annotations

import shlex
from typing import Literal

from pydantic import BaseModel, Field

from agents.core.contracts import Permission
from agents.core.errors import ToolError
from agents.core.tools import Preview, Tool, ToolContext


class RunCodeArgs(BaseModel):
    runtime: Literal["python", "node"] = Field(description="Interpretador")
    args: list[str] = Field(
        min_length=1,
        max_length=20,
        description='Argumentos do interpretador. Ex.: ["-m", "unittest", "discover"] ou ["app.py"]',
    )


async def preview_run(args: RunCodeArgs, ctx: ToolContext) -> Preview:
    command = shlex.join([args.runtime, *args.args])
    return Preview(
        summary=f"Executar: {command}",
        detail=f"{command}\n\nContêiner descartável, sem rede, com a pasta de trabalho em modo somente leitura.",
        fingerprint=command,
    )


async def run_code(args: RunCodeArgs, ctx: ToolContext) -> str:
    if ctx.sandbox is None:
        raise ToolError("A execução de código está desligada.")
    return await ctx.sandbox.run(args.runtime, args.args, ctx.workspace)


TOOLS = [
    Tool(
        "run_code",
        "Executa Python ou Node em contêiner isolado, por exemplo para rodar testes. Exige aprovação.",
        RunCodeArgs,
        Permission.RUN_CODE,
        run_code,
        preview=preview_run,
        available=lambda ctx: ctx.sandbox is not None,
    )
]
