"""Pasta de trabalho de cada usuário e recebimento de arquivos."""

from __future__ import annotations

import asyncio
import contextlib
import os
import re
import unicodedata
from pathlib import Path

from fastapi import UploadFile

from agents.tools.workspace import is_secret, iter_files
from app.core.errors import AppError
from app.schemas.api import FileList, FileOut

MAX_LISTED = 500


class WorkspaceService:
    def __init__(self, root: Path, max_upload_bytes: int) -> None:
        self._root = root
        self._max_upload_bytes = max_upload_bytes

    def folder(self, user_id: int) -> Path:
        path = self._root / f"user-{user_id}"
        path.mkdir(parents=True, exist_ok=True)
        return path.resolve()

    async def files(self, user_id: int) -> FileList:
        def work() -> FileList:
            root = self.folder(user_id)
            files: list[FileOut] = []
            truncated = False
            for path in iter_files(root, root):
                if len(files) == MAX_LISTED:
                    truncated = True
                    break
                files.append(FileOut(path=str(path.relative_to(root)), size_bytes=path.stat().st_size))
            return FileList(folder=str(root), files=files, truncated=truncated)

        return await asyncio.to_thread(work)

    async def save(self, user_id: int, upload: UploadFile) -> FileOut:
        name = safe_name(upload.filename or "")
        target = self.folder(user_id) / "uploads" / name
        target.parent.mkdir(exist_ok=True)
        data = await upload.read(self._max_upload_bytes + 1)
        if len(data) > self._max_upload_bytes:
            raise AppError(413, "too_large", "O arquivo passa do limite permitido.")
        try:
            # "xb" falha se o arquivo já existir: um envio nunca substitui outro.
            await asyncio.to_thread(_create, target, data)
        except FileExistsError:
            raise AppError(
                409, "file_exists", f"Já existe um arquivo chamado {name}. Renomeie e envie."
            ) from None
        return FileOut(path=f"uploads/{name}", size_bytes=len(data))


def _create(target: Path, data: bytes) -> None:
    try:
        with target.open("xb") as file:
            file.write(data)
    except OSError as exc:
        if not isinstance(exc, FileExistsError):
            with contextlib.suppress(OSError):
                os.unlink(target)
        raise


def safe_name(raw: str) -> str:
    base = re.split(r"[\\/]", raw)[-1]
    name = re.sub(r"[^\w.\- ]", "_", unicodedata.normalize("NFC", base)).strip(" .")
    if not name:
        raise AppError(422, "invalid_name", "O nome do arquivo é inválido.")
    if is_secret(Path(name)) or is_secret(Path(base)):
        raise AppError(422, "secret_file", "Arquivos que costumam guardar segredos não são aceitos.")
    stem, dot, suffix = name.rpartition(".")
    return f"{stem[:100]}{dot}{suffix[:20]}" if dot else name[:120]
