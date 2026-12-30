from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from agents.core.contracts import AgentManifest
from app.models.entities import Agent, Execution


class AgentRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def sync(self, manifests: Sequence[AgentManifest]) -> None:
        """Espelha os agentes do código no banco sem tocar em `enabled` e `model`."""
        await self._session.execute(
            update(Agent).where(Agent.slug.not_in([m.slug for m in manifests])).values(installed=False)
        )
        for manifest in manifests:
            fields = {
                "name": manifest.name,
                "description": manifest.description,
                "specialty": manifest.specialty,
                "installed": True,
            }
            await self._session.execute(
                insert(Agent)
                .values(slug=manifest.slug, **fields)
                .on_conflict_do_update(index_elements=[Agent.slug], set_=fields)
            )

    async def all(self) -> list[Agent]:
        return list(await self._session.scalars(select(Agent).where(Agent.installed).order_by(Agent.slug)))

    async def get(self, slug: str) -> Agent | None:
        agent = await self._session.get(Agent, slug)
        return agent if agent is not None and agent.installed else None

    async def execution_counts(self) -> dict[str, tuple[int, int]]:
        """Total de execuções e quantas estão em andamento, por agente."""
        rows = await self._session.execute(
            select(
                Execution.agent_slug,
                func.count(),
                func.count().filter(Execution.status == "running"),
            ).group_by(Execution.agent_slug)
        )
        return {slug: (total, running) for slug, total, running in rows}
