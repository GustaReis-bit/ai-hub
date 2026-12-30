"""Leitura e escrita de arquivos, sempre dentro da pasta de trabalho do usuário."""

from __future__ import annotations

import asyncio
import difflib
import hashlib
import os
import re
import tempfile
from collections.abc import Iterator
from pathlib import Path

from pydantic import BaseModel, Field
from pypdf import PdfReader
from pypdf.errors import PyPdfError

from agents.core.contracts import Permission
from agents.core.errors import ToolError
from agents.core.tools import Preview, Tool, ToolContext

MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_WRITE_CHARS = 200_000
PAGE_CHARS = 9_000
MAX_PDF_PAGES = 300
SKIPPED_DIRS = frozenset({".git", "node_modules", ".venv", "venv", "__pycache__", "dist", "build", ".next"})
SECRET_FILE = re.compile(
    r"^(\.env(\..*)?|.*\.(pem|key|p12|pfx|jks|keystore)|id_(rsa|dsa|ecdsa|ed25519).*|"
    r"\.netrc|\.npmrc|\.pypirc|\.pgpass|credentials(\.json)?)$",
    re.IGNORECASE,
)
SECRET_EXCEPTIONS = frozenset({".env.example", ".env.sample", ".env.template"})


def is_secret(path: Path) -> bool:
    return any(SECRET_FILE.match(part) and part not in SECRET_EXCEPTIONS for part in path.parts)


def resolve(workspace: Path, raw: str) -> Path:
    """Converte um caminho relativo em absoluto, barrando qualquer saída da pasta de trabalho."""
    if "\x00" in raw:
        raise ToolError("Caminho inválido.")
    root = workspace.resolve()
    candidate = Path(raw)
    if candidate.is_absolute():
        raise ToolError("Use caminhos relativos à pasta de trabalho.")
    # resolve() segue links simbólicos; um link para fora também é barrado.
    target = (root / candidate).resolve()
    if not target.is_relative_to(root):
        raise ToolError("Acesso negado: o caminho fica fora da pasta de trabalho.")
    relative = target.relative_to(root)
    if is_secret(relative):
        raise ToolError("Acesso negado: o arquivo pode conter segredos.")
    if ".git" in relative.parts:
        raise ToolError("Acesso negado: os dados internos do Git não podem ser acessados.")
    return target


def iter_files(root: Path, base: Path) -> Iterator[Path]:
    for folder, dirs, files in os.walk(base):
        dirs[:] = sorted(d for d in dirs if d not in SKIPPED_DIRS)
        for name in sorted(files):
            path = Path(folder, name)
            if not path.is_symlink() and not is_secret(path.relative_to(root)):
                yield path


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else "novo"


def read_text(path: Path) -> str:
    if not path.is_file():
        raise ToolError(f"Arquivo não encontrado: {path.name}")
    if path.stat().st_size > MAX_FILE_BYTES:
        raise ToolError(f"{path.name} passa do limite de {MAX_FILE_BYTES // 1024 // 1024} MB.")
    if path.suffix.lower() == ".pdf":
        return _read_pdf(path)
    data = path.read_bytes()
    if b"\x00" in data[:8192]:
        raise ToolError(f"{path.name} é um arquivo binário e não pode ser lido como texto.")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("latin-1")


def _read_pdf(path: Path) -> str:
    try:
        reader = PdfReader(path)
        pages = [
            f"[página {number}]\n{page.extract_text()}"
            for number, page in enumerate(reader.pages[:MAX_PDF_PAGES], start=1)
        ]
    except (PyPdfError, ValueError, KeyError, NotImplementedError) as exc:
        raise ToolError(f"Não foi possível ler o PDF {path.name}.") from exc
    text = "\n\n".join(pages)
    if len(re.sub(r"\[página \d+\]|\s", "", text)) == 0:
        raise ToolError(f"{path.name} não tem texto extraível (provavelmente é um PDF escaneado).")
    return text


class ListFilesArgs(BaseModel):
    path: str = Field(default=".", description="Pasta a listar, relativa à pasta de trabalho")


async def list_files(args: ListFilesArgs, ctx: ToolContext) -> str:
    def work() -> str:
        root = ctx.workspace.resolve()
        base = resolve(root, args.path)
        if not base.is_dir():
            raise ToolError(f"Pasta não encontrada: {args.path}")
        lines: list[str] = []
        for path in iter_files(root, base):
            if len(lines) == 300:
                lines.append("[... lista cortada em 300 arquivos; informe uma subpasta]")
                break
            lines.append(f"{path.relative_to(root)} ({path.stat().st_size} bytes)")
        return "\n".join(lines) or "A pasta está vazia."

    return await asyncio.to_thread(work)


class ReadFileArgs(BaseModel):
    path: str = Field(description="Arquivo a ler, relativo à pasta de trabalho")
    page: int = Field(default=1, ge=1, description="Parte do arquivo, quando ele é longo")


async def read_file(args: ReadFileArgs, ctx: ToolContext) -> str:
    def work() -> str:
        path = resolve(ctx.workspace, args.path)
        text = read_text(path)
        ctx.read_files[str(path)] = digest(path)
        total = max(1, -(-len(text) // PAGE_CHARS))
        if args.page > total:
            raise ToolError(f"{args.path} tem só {total} parte(s).")
        body = text[(args.page - 1) * PAGE_CHARS : args.page * PAGE_CHARS]
        header = f"[{args.path} - parte {args.page} de {total}]\n" if total > 1 else ""
        return header + (body or "[arquivo vazio]")

    return await asyncio.to_thread(work)


class SearchFilesArgs(BaseModel):
    text: str = Field(min_length=2, max_length=200, description="Texto a procurar (sem regex)")
    path: str = Field(default=".", description="Pasta onde procurar")


async def search_files(args: SearchFilesArgs, ctx: ToolContext) -> str:
    def work() -> str:
        root = ctx.workspace.resolve()
        base = resolve(root, args.path)
        needle = args.text.casefold()
        hits: list[str] = []
        for path in iter_files(root, base):
            try:
                content = read_text(path)
            except ToolError:
                continue
            for number, line in enumerate(content.splitlines(), start=1):
                if needle in line.casefold():
                    hits.append(f"{path.relative_to(root)}:{number}: {line.strip()[:200]}")
                    if len(hits) == 80:
                        return "\n".join([*hits, "[... busca cortada em 80 resultados]"])
        return "\n".join(hits) or "Nenhum resultado."

    return await asyncio.to_thread(work)


class WriteFileArgs(BaseModel):
    path: str = Field(description="Arquivo a criar ou substituir, relativo à pasta de trabalho")
    content: str = Field(max_length=MAX_WRITE_CHARS, description="Conteúdo completo do arquivo")


def _check_write(args: WriteFileArgs, ctx: ToolContext) -> Path:
    path = resolve(ctx.workspace, args.path)
    if path == ctx.workspace.resolve() or path.is_dir():
        raise ToolError("Informe um arquivo, não uma pasta.")
    if path.suffix.lower() == ".pdf":
        raise ToolError("Não é possível gravar PDF. Use .md ou .txt.")
    if path.exists():
        seen = ctx.read_files.get(str(path))
        if seen is None:
            raise ToolError(f"{args.path} já existe. Leia com read_file antes de alterar.")
        if seen != digest(path):
            raise ToolError(f"{args.path} mudou desde a leitura. Leia de novo antes de alterar.")
    return path


async def preview_write(args: WriteFileArgs, ctx: ToolContext) -> Preview:
    def work() -> Preview:
        path = _check_write(args, ctx)
        exists = path.exists()
        before = read_text(path).splitlines() if exists else []
        diff = difflib.unified_diff(
            before, args.content.splitlines(), f"atual/{args.path}", f"novo/{args.path}", lineterm=""
        )
        return Preview(
            summary=f"{'Substituir' if exists else 'Criar'} o arquivo {args.path}",
            detail="\n".join(diff) or "(sem mudança de conteúdo)",
            fingerprint=digest(path),
        )

    return await asyncio.to_thread(work)


async def write_file(args: WriteFileArgs, ctx: ToolContext) -> str:
    def work() -> str:
        path = _check_write(args, ctx)
        path.parent.mkdir(parents=True, exist_ok=True)
        # Grava ao lado e renomeia: uma falha no meio não corrompe o arquivo original.
        handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=".aihub-")
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as file:
                file.write(args.content)
            os.chmod(temporary, path.stat().st_mode & 0o777 if path.exists() else 0o644)
            os.replace(temporary, path)
        except BaseException:
            Path(temporary).unlink(missing_ok=True)
            raise
        # Verificação: relê do disco em vez de confiar na escrita.
        if path.read_text(encoding="utf-8") != args.content.replace("\r\n", "\n").replace("\r", "\n"):
            raise ToolError("A verificação falhou: o conteúdo gravado difere do enviado.")
        ctx.read_files[str(path)] = digest(path)
        return f"Arquivo gravado e verificado: {args.path} ({path.stat().st_size} bytes)."

    return await asyncio.to_thread(work)


TOOLS = [
    Tool(
        "list_files",
        "Lista os arquivos da pasta de trabalho do usuário.",
        ListFilesArgs,
        Permission.READ_FILES,
        list_files,
    ),
    Tool(
        "read_file",
        "Lê um arquivo de texto, código ou PDF. Arquivos longos vêm em partes.",
        ReadFileArgs,
        Permission.READ_FILES,
        read_file,
    ),
    Tool(
        "search_files",
        "Procura um texto em todos os arquivos e devolve arquivo, linha e trecho.",
        SearchFilesArgs,
        Permission.READ_FILES,
        search_files,
    ),
    Tool(
        "write_file",
        "Cria ou substitui um arquivo. A pessoa vê a diferença e precisa aprovar.",
        WriteFileArgs,
        Permission.WRITE_FILES,
        write_file,
        preview=preview_write,
    ),
]
