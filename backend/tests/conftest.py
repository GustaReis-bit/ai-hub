from __future__ import annotations

import asyncio
import os
from collections.abc import AsyncIterator, Awaitable, Callable
from pathlib import Path
from typing import Any

import httpx
import pytest
from alembic.config import Config as AlembicConfig
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from alembic import command
from app.core.config import ROOT, Config
from app.database.session import SessionFactory, create_engine, create_session_factory
from app.main import create_app
from app.models.entities import Base
from tests.fake_ollama import FakeOllama

ORIGIN = "http://test"
ADMIN = {"name": "Ana", "email": "ana@example.com", "password": "senha-de-teste-1"}


def make_config(**overrides: Any) -> Config:
    values: dict[str, Any] = {
        "environment": "test",
        "log_level": "CRITICAL",
        "secret_key": SecretStr("x" * 40),
        "postgres_db": os.environ.get("TEST_POSTGRES_DB", "aihub_test"),
        "allowed_origins": [ORIGIN],
        "ollama_base_url": "http://ollama.test",
        "approval_timeout_seconds": 5,
        **overrides,
    }
    # Usuário, senha, endereço e porta do banco vêm do .env ou do ambiente.
    config = Config(**values)
    assert config.postgres_db.endswith("_test"), "os testes apagam dados; use um banco *_test"
    return config


@pytest.fixture(scope="session")
async def engine() -> AsyncIterator[AsyncEngine]:
    config = make_config()
    engine = create_engine(config.database_url)
    async with engine.begin() as connection:
        await connection.execute(text("DROP SCHEMA public CASCADE"))
        await connection.execute(text("CREATE SCHEMA public"))
    migrations = AlembicConfig(str(ROOT / "backend" / "alembic.ini"))
    migrations.attributes["url"] = config.database_url
    # As migrations reais criam o esquema; assim elas também são testadas.
    await asyncio.to_thread(command.upgrade, migrations, "head")
    yield engine
    await engine.dispose()


@pytest.fixture
async def sessions(engine: AsyncEngine) -> SessionFactory:
    tables = ", ".join(table.name for table in Base.metadata.sorted_tables)
    async with engine.begin() as connection:
        await connection.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
    return create_session_factory(engine)


@pytest.fixture
def ollama() -> FakeOllama:
    return FakeOllama()


class Hub:
    """Aplicação completa em execução, com banco real e Ollama falso."""

    def __init__(self, client: httpx.AsyncClient, app: Any, ollama: FakeOllama, workspace: Path) -> None:
        self.client, self.app, self.ollama, self.workspace = client, app, ollama, workspace

    async def ask(self, message: str, agent: str = "orchestrator", **extra: Any) -> dict[str, Any]:
        response = await self.client.post("/api/chat", json={"message": message, "agent": agent, **extra})
        assert response.status_code == 202, response.text
        return response.json()

    async def task(self, task_id: str) -> dict[str, Any]:
        return (await self.client.get(f"/api/tasks/{task_id}")).json()

    async def until(self, task_id: str, check: Callable[[dict[str, Any]], bool]) -> dict[str, Any]:
        async with asyncio.timeout(10):
            while not check(task := await self.task(task_id)):
                await asyncio.sleep(0.01)
        return task

    async def finish(self, task_id: str) -> dict[str, Any]:
        return await self.until(task_id, lambda t: t["finished_at"] is not None)

    async def run(self, message: str, agent: str = "orchestrator", **extra: Any) -> dict[str, Any]:
        return await self.finish((await self.ask(message, agent, **extra))["task_id"])

    def another_client(self) -> httpx.AsyncClient:
        transport = httpx.ASGITransport(app=self.app)
        return httpx.AsyncClient(transport=transport, base_url=ORIGIN, headers={"Origin": ORIGIN})


type HubFactory = Callable[..., Awaitable[Hub]]


@pytest.fixture
async def make_hub(sessions: SessionFactory, ollama: FakeOllama, tmp_path: Path) -> AsyncIterator[HubFactory]:
    stack: list[Any] = []

    async def build(**overrides: Any) -> Hub:
        app = create_app(
            make_config(workspace_dir=tmp_path, **overrides), httpx.ASGITransport(app=ollama.app)
        )
        lifespan = app.router.lifespan_context(app)
        await lifespan.__aenter__()
        stack.append(lifespan)
        hub = Hub(httpx.AsyncClient(), app, ollama, tmp_path / "user-1")
        hub.client = hub.another_client()
        stack.append(hub.client)
        return hub

    yield build
    for item in reversed(stack):
        await item.__aexit__(None, None, None)


@pytest.fixture
async def fresh_hub(make_hub: HubFactory) -> Hub:
    """Instalação nova, sem usuários."""
    return await make_hub()


async def configure(hub: Hub) -> Hub:
    assert (await hub.client.post("/api/auth/setup", json=ADMIN)).status_code == 201
    patched = await hub.client.patch("/api/settings", json={"default_model": "fake:1b"})
    assert patched.status_code == 200
    return hub


@pytest.fixture
async def hub(fresh_hub: Hub) -> Hub:
    """Instalação com administrador conectado e modelo selecionado."""
    return await configure(fresh_hub)
