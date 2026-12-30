"""Dependências compartilhadas pelos endpoints."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Config
from app.core.errors import AppError
from app.core.security import LoginLimiter, read_session_token
from app.models.entities import User
from app.repositories.users import UserRepository
from app.services.task_runner import TaskRunner
from app.services.workspace import WorkspaceService

SESSION_COOKIE = "aihub_session"


def _config(request: Request) -> Config:
    config: Config = request.app.state.config
    return config


def _runner(request: Request) -> TaskRunner:
    runner: TaskRunner = request.app.state.runner
    return runner


def _workspaces(request: Request) -> WorkspaceService:
    workspaces: WorkspaceService = request.app.state.workspaces
    return workspaces


def _limiter(request: Request) -> LoginLimiter:
    limiter: LoginLimiter = request.app.state.limiter
    return limiter


async def _session(request: Request) -> AsyncIterator[AsyncSession]:
    """Uma transação por requisição: confirma no sucesso e desfaz em qualquer erro."""
    async with request.app.state.sessions.begin() as session:
        yield session


ConfigDep = Annotated[Config, Depends(_config)]
RunnerDep = Annotated[TaskRunner, Depends(_runner)]
WorkspaceDep = Annotated[WorkspaceService, Depends(_workspaces)]
LimiterDep = Annotated[LoginLimiter, Depends(_limiter)]
# scope="function" confirma a transação antes de a resposta sair, e não depois.
SessionDep = Annotated[AsyncSession, Depends(_session, scope="function")]


async def _current_user(request: Request, session: SessionDep, config: ConfigDep) -> User:
    claims = read_session_token(request.cookies.get(SESSION_COOKIE, ""), config)
    user = await UserRepository(session).get(claims[0]) if claims else None
    if claims is None or user is None or not user.is_active or user.token_version != claims[1]:
        raise AppError(401, "not_authenticated", "Entre na sua conta para continuar.")
    return user


CurrentUser = Annotated[User, Depends(_current_user)]


async def _admin(user: CurrentUser) -> User:
    if user.role != "admin":
        raise AppError(403, "admin_only", "Só um administrador pode fazer isso.")
    return user


AdminUser = Annotated[User, Depends(_admin)]
