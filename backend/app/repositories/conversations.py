from __future__ import annotations

import uuid

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.entities import Conversation, Message


class ConversationRepository:
    """Toda leitura exige o dono, para que ninguém acesse a conversa de outra pessoa."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create(self, user_id: int, title: str) -> Conversation:
        conversation = Conversation(user_id=user_id, title=title)
        self._session.add(conversation)
        await self._session.flush()
        return conversation

    async def get(self, conversation_id: uuid.UUID, user_id: int) -> Conversation | None:
        return await self._session.scalar(
            select(Conversation).where(Conversation.id == conversation_id, Conversation.user_id == user_id)
        )

    async def recent(self, user_id: int, limit: int = 100) -> list[Conversation]:
        query = (
            select(Conversation)
            .where(Conversation.user_id == user_id)
            .order_by(Conversation.updated_at.desc())
            .limit(limit)
        )
        return [*await self._session.scalars(query)]

    async def delete(self, conversation: Conversation) -> None:
        await self._session.delete(conversation)

    async def messages(
        self, conversation_id: uuid.UUID, *, before_id: int | None = None, last: int = 200
    ) -> list[Message]:
        query = select(Message).where(Message.conversation_id == conversation_id)
        if before_id is not None:
            query = query.where(Message.id < before_id)
        found = [*await self._session.scalars(query.order_by(Message.id.desc()).limit(last))]
        return found[::-1]

    async def add_message(self, message: Message) -> None:
        self._session.add(message)
        await self._session.execute(
            update(Conversation)
            .where(Conversation.id == message.conversation_id)
            .values(updated_at=func.now())
        )
        await self._session.flush()
