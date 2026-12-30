from __future__ import annotations

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.entities import User

_SETUP_LOCK = 7_304_001


class UserRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def count(self) -> int:
        return await self._session.scalar(select(func.count()).select_from(User)) or 0

    async def lock_setup(self) -> None:
        """Serializa a criação do primeiro administrador até o fim da transação."""
        await self._session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": _SETUP_LOCK})

    async def get(self, user_id: int) -> User | None:
        return await self._session.get(User, user_id)

    async def lock(self, user_id: int) -> None:
        await self._session.execute(select(User.id).where(User.id == user_id).with_for_update())

    async def by_email(self, email: str) -> User | None:
        return await self._session.scalar(select(User).where(User.email == email))

    async def all(self) -> list[User]:
        return list(await self._session.scalars(select(User).order_by(User.id)))

    def add(self, user: User) -> None:
        self._session.add(user)
