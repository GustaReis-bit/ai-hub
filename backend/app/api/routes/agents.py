from __future__ import annotations

from fastapi import APIRouter

from agents.core.registry import ORCHESTRATOR
from app.api.deps import AdminUser, ConfigDep, CurrentUser, RunnerDep, SessionDep
from app.core.errors import AppError, not_found
from app.models.entities import Agent
from app.repositories.agents import AgentRepository
from app.schemas.api import AgentOut, AgentPatch, ToolInfo
from app.services.settings import load_settings
from app.services.task_runner import TaskRunner

router = APIRouter(prefix="/agents", tags=["Agentes"])


def _view(row: Agent, runner: TaskRunner, default_model: str | None, counts: tuple[int, int]) -> AgentOut:
    manifest = runner.registry.get(row.slug).manifest
    tools = [tool for name in manifest.tools if (tool := runner.toolbox.get(name))]
    return AgentOut(
        slug=row.slug,
        name=row.name,
        description=row.description,
        specialty=row.specialty,
        capabilities=list(manifest.capabilities),
        tools=[ToolInfo(name=t.name, description=t.description, sensitive=t.sensitive) for t in tools],
        permissions=sorted(manifest.permissions),
        enabled=row.enabled,
        model=row.model,
        effective_model=row.model or manifest.default_model or default_model,
        executions=counts[0],
        running=counts[1],
    )


@router.get("")
async def list_agents(
    _: CurrentUser, session: SessionDep, runner: RunnerDep, config: ConfigDep
) -> list[AgentOut]:
    agents = AgentRepository(session)
    counts = await agents.execution_counts()
    settings = await load_settings(session, config)
    rows = sorted(await agents.all(), key=lambda a: (a.slug != ORCHESTRATOR, a.name))
    return [_view(row, runner, settings.default_model, counts.get(row.slug, (0, 0))) for row in rows]


@router.patch("/{slug}")
async def update_agent(
    slug: str, data: AgentPatch, _: AdminUser, session: SessionDep, runner: RunnerDep, config: ConfigDep
) -> AgentOut:
    """Ativa, desativa ou define um modelo próprio. `model: null` volta ao modelo padrão."""
    agents = AgentRepository(session)
    row = await agents.get(slug)
    if row is None:
        raise not_found("O agente")
    if data.enabled is not None:
        if slug == ORCHESTRATOR and not data.enabled:
            raise AppError(409, "orchestrator_required", "O orquestrador não pode ser desativado.")
        row.enabled = data.enabled
    if "model" in data.model_fields_set:
        row.model = data.model
    await session.flush()
    settings = await load_settings(session, config)
    counts = await agents.execution_counts()
    return _view(row, runner, settings.default_model, counts.get(slug, (0, 0)))
