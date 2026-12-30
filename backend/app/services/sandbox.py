"""Execução de código em contêiner descartável e sem privilégios."""

from __future__ import annotations

import asyncio
import contextlib
import os
import uuid
from pathlib import Path

from agents.core.errors import ToolError

MAX_OUTPUT_BYTES = 64_000


class DockerSandbox:
    def __init__(self, images: dict[str, str], timeout: float) -> None:
        self._images = images
        self._timeout = timeout

    def command(self, runtime: str, args: list[str], workspace: Path, name: str) -> list[str]:
        source = str(workspace.resolve())
        if "," in source:
            raise ToolError("O caminho da pasta de trabalho não pode conter vírgula.")
        return [
            "docker", "create", "--name", name,
            "--pull", "never",
            "--network", "none",
            "--read-only", "--tmpfs", "/tmp:rw,size=64m",  # noqa: S108 - /tmp do contêiner
            "--memory", "512m", "--memory-swap", "512m", "--cpus", "1", "--pids-limit", "128",
            "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
            "--user", f"{os.getuid()}:{os.getgid()}",
            "--mount", f"type=bind,src={source},dst=/work,readonly",
            "--workdir", "/work",
            "--env", "PYTHONDONTWRITEBYTECODE=1", "--env", "HOME=/tmp",
            "--entrypoint", runtime,
            self._images[runtime],
            *args,
        ]  # fmt: skip

    async def run(self, runtime: str, args: list[str], workspace: Path) -> str:
        name = f"aihub-sandbox-{uuid.uuid4().hex[:12]}"
        job = asyncio.create_task(self._create_and_start(runtime, args, workspace, name))
        try:
            # A criação não é interrompida: cancelá-la no meio deixaria um contêiner órfão.
            process = await asyncio.shield(job)
        except asyncio.CancelledError:
            await asyncio.shield(self._discard(job, name))
            raise
        try:
            async with asyncio.timeout(self._timeout):
                output = await self._read(process)
                code = await process.wait()
        except TimeoutError as exc:
            raise ToolError(f"A execução passou de {self._timeout:g} segundos e foi encerrada.") from exc
        finally:
            await asyncio.shield(self._discard(job, name))
        return f"Código de saída: {code} ({'sucesso' if code == 0 else 'falha'})\n{output or '(sem saída)'}"

    async def _create_and_start(
        self, runtime: str, args: list[str], workspace: Path, name: str
    ) -> asyncio.subprocess.Process:
        created, output = await _docker(*self.command(runtime, args, workspace, name))
        if created != 0:
            raise ToolError(
                f"O Docker não criou o contêiner. Confira se a imagem {self._images[runtime]} foi baixada. {output}"
            )
        return await asyncio.create_subprocess_exec(
            "docker", "start", "--attach", name,
            stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
        )  # fmt: skip

    @staticmethod
    async def _discard(job: asyncio.Task[asyncio.subprocess.Process], name: str) -> None:
        try:
            process = await job
        except ToolError:
            return
        # Primeiro o cliente: assim nenhum "start" chega depois da remoção.
        if process.returncode is None:
            with contextlib.suppress(ProcessLookupError):
                process.kill()
            await process.wait()
        await _docker("docker", "rm", "-f", name)

    @staticmethod
    async def _read(process: asyncio.subprocess.Process) -> str:
        assert process.stdout is not None  # noqa: S101 - garantido por PIPE
        kept = bytearray()
        while chunk := await process.stdout.read(8192):
            # Continua lendo após o limite para o processo não travar com o pipe cheio.
            kept += chunk[: max(0, MAX_OUTPUT_BYTES - len(kept))]
        return kept.decode(errors="replace").strip()


async def _docker(*command: str) -> tuple[int, str]:
    try:
        process = await asyncio.create_subprocess_exec(
            *command,
            stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
        )  # fmt: skip
    except FileNotFoundError as exc:
        raise ToolError("O Docker não está instalado; não é possível executar código.") from exc
    output, _ = await process.communicate()
    return process.returncode or 0, output.decode(errors="replace").strip()
