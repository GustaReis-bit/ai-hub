from __future__ import annotations

from fastapi import APIRouter, UploadFile
from sqlalchemy import text

from app.api.deps import AdminUser, ConfigDep, CurrentUser, RunnerDep, SessionDep, WorkspaceDep
from app.repositories.agents import AgentRepository
from app.repositories.tasks import TaskRepository
from app.schemas.api import (
    AppSettings,
    Dashboard,
    DatabaseInfo,
    FileList,
    FileOut,
    SettingsPatch,
    TaskSummary,
)
from app.services.ollama import OllamaStatus
from app.services.settings import load_settings, update_settings

router = APIRouter(tags=["Sistema"])


@router.get("/health")
async def health(session: SessionDep) -> dict[str, str]:
    await session.execute(text("SELECT 1"))
    return {"status": "ok"}


@router.get("/dashboard")
async def dashboard(
    user: CurrentUser, session: SessionDep, runner: RunnerDep, config: ConfigDep
) -> Dashboard:
    agents = await AgentRepository(session).all()
    tasks = TaskRepository(session)
    active, total, failed = await tasks.counts(user.id)
    recent, _ = await tasks.page(user.id, status=None, agent=None, limit=8, offset=0)
    settings = await load_settings(session, config)
    return Dashboard(
        agents_total=len(agents),
        agents_enabled=sum(agent.enabled for agent in agents),
        tasks_active=active,
        tasks_total=total,
        tasks_failed=failed,
        pending_approvals=len(await tasks.pending_approvals(user.id)),
        recent=[TaskSummary.model_validate(task) for task in recent],
        ollama=await runner.llm(settings.ollama_base_url).status(),
        default_model=settings.default_model,
    )


@router.get("/ollama/status")
async def ollama_status(
    _: CurrentUser, session: SessionDep, runner: RunnerDep, config: ConfigDep
) -> OllamaStatus:
    settings = await load_settings(session, config)
    return await runner.llm(settings.ollama_base_url).status()


@router.get("/settings")
async def get_settings(_: CurrentUser, session: SessionDep, config: ConfigDep) -> AppSettings:
    return await load_settings(session, config)


@router.patch("/settings")
async def patch_settings(
    data: SettingsPatch, admin: AdminUser, session: SessionDep, config: ConfigDep
) -> AppSettings:
    await update_settings(session, data, admin.id)
    return await load_settings(session, config)


@router.get("/settings/database")
async def database_info(_: AdminUser, session: SessionDep, config: ConfigDep) -> DatabaseInfo:
    """Situação do banco. A conexão é definida no .env; a senha nunca é devolvida."""
    row = (
        await session.execute(
            text(
                "SELECT current_setting('server_version'), pg_database_size(current_database()), "
                "(SELECT version_num FROM alembic_version)"
            )
        )
    ).one()
    return DatabaseInfo(
        connected=True,
        host=config.postgres_host,
        port=config.postgres_port,
        database=config.postgres_db,
        user=config.postgres_user,
        server_version=row[0],
        size_bytes=row[1],
        migration=row[2],
    )


@router.get("/files")
async def list_files(user: CurrentUser, workspaces: WorkspaceDep) -> FileList:
    return await workspaces.files(user.id)


@router.post("/files", status_code=201)
async def upload_file(file: UploadFile, user: CurrentUser, workspaces: WorkspaceDep) -> FileOut:
    return await workspaces.save(user.id, file)
