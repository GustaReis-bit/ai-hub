"""Ponto de entrada da API."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from fastapi import APIRouter, FastAPI

from agents.core.registry import AgentRegistry
from agents.tools import default_toolbox
from app.api.routes import agents, auth, chat, system
from app.core.config import Config, get_config
from app.core.errors import install_error_handlers
from app.core.logging import configure_logging
from app.core.middleware import RequestGuard
from app.core.security import LoginLimiter
from app.database.session import create_engine, create_session_factory
from app.services.task_runner import TaskRunner
from app.services.workspace import WorkspaceService

logger = logging.getLogger(__name__)
MULTIPART_OVERHEAD = 64 * 1024


def create_app(
    config: Config | None = None, llm_transport: httpx.AsyncBaseTransport | None = None
) -> FastAPI:
    """`llm_transport` permite aos testes trocar a rede por um Ollama falso."""
    config = config or get_config()
    configure_logging(config.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        engine = create_engine(config.database_url)
        timeout = httpx.Timeout(10, read=config.ollama_idle_timeout_seconds)
        # trust_env=False: um proxy do sistema não deve receber conversas locais.
        async with httpx.AsyncClient(timeout=timeout, trust_env=False, transport=llm_transport) as http:
            toolbox = default_toolbox()
            workspaces = WorkspaceService(config.workspace_dir, config.max_upload_mb * 1024 * 1024)
            app.state.config = config
            app.state.limiter = LoginLimiter()
            app.state.workspaces = workspaces
            app.state.sessions = create_session_factory(engine)
            app.state.runner = TaskRunner(
                config, app.state.sessions, AgentRegistry(toolbox).discover(), toolbox, workspaces, http
            )
            await app.state.runner.start()
            logger.info("AI Hub iniciado", extra={"agents": len(app.state.runner.registry.manifests())})
            try:
                yield
            finally:
                await app.state.runner.stop()
                await engine.dispose()

    docs = config.environment != "production"
    app = FastAPI(
        title="AI Hub",
        version="0.1.0",
        lifespan=lifespan,
        docs_url="/api/docs" if docs else None,
        redoc_url=None,
        openapi_url="/api/openapi.json" if docs else None,
    )
    app.add_middleware(
        RequestGuard,
        allowed_origins=config.allowed_origins,
        max_body_bytes=config.max_upload_mb * 1024 * 1024 + MULTIPART_OVERHEAD,
    )
    install_error_handlers(app)
    api = APIRouter(prefix="/api")
    for module in (auth, agents, chat, system):
        api.include_router(module.router)
    app.include_router(api)
    return app


def __getattr__(name: str) -> FastAPI:
    """Cria `app` só quando o uvicorn pede, para que importar o módulo não exija .env."""
    if name == "app":
        return create_app()
    raise AttributeError(name)
