from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.entities import Setting


class SettingsRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def all(self) -> dict[str, Any]:
        rows = await self._session.execute(select(Setting.key, Setting.value))
        return {key: value for key, value in rows}

    async def save(self, values: dict[str, Any], user_id: int) -> None:
        for key, value in values.items():
            changes = {"value": value, "updated_by": user_id, "updated_at": func.now()}
            await self._session.execute(
                insert(Setting)
                .values(key=key, **changes)
                .on_conflict_do_update(index_elements=[Setting.key], set_=changes)
            )
