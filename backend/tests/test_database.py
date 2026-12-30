"""Esquema, restrições e migrations no PostgreSQL."""

from __future__ import annotations

import asyncio
from datetime import date
from decimal import Decimal

import pytest
from alembic.config import Config as AlembicConfig
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine

from alembic import command
from app.core.config import ROOT
from app.database.session import SessionFactory
from app.models.entities import Agent, Task, Transaction, User
from app.repositories.finance import SqlFinanceStore
from tests.conftest import make_config


async def add_user(sessions: SessionFactory) -> int:
    async with sessions.begin() as session:
        user = User(name="Ana", email="ana@example.com", password_hash="hash")
        session.add(user)
        session.add(Agent(slug="a", name="A", description="d", specialty="s"))
        await session.flush()
        return user.id


async def test_models_match_the_migrations(engine: AsyncEngine) -> None:
    config = AlembicConfig(str(ROOT / "backend" / "alembic.ini"))
    config.attributes["url"] = make_config().database_url
    await asyncio.to_thread(command.check, config)


async def test_database_refuses_invalid_values(sessions: SessionFactory) -> None:
    user_id = await add_user(sessions)
    invalid = [
        Task(user_id=user_id, agent_slug="a", instruction="x", status="inventado"),
        Task(user_id=user_id, agent_slug="nao_existe", instruction="x"),
        User(name="Outra", email="ana@example.com", password_hash="h"),
        Transaction(
            user_id=user_id, kind="despesa", amount=Decimal(-1), category="c", description="d",
            occurred_on=date(2026, 1, 1),
        ),
    ]  # fmt: skip
    for row in invalid:
        with pytest.raises(IntegrityError):
            async with sessions.begin() as session:
                session.add(row)


async def test_deleting_a_user_removes_their_data(sessions: SessionFactory) -> None:
    user_id = await add_user(sessions)
    store = SqlFinanceStore(sessions, user_id)
    await store.add_transaction("receita", Decimal("1.10"), "c", "d", date(2026, 1, 1))
    async with sessions.begin() as session:
        await session.execute(text("DELETE FROM users"))
        assert (await session.scalars(select(Transaction))).all() == []


async def test_goal_update_keeps_what_was_not_informed(sessions: SessionFactory) -> None:
    store = SqlFinanceStore(sessions, await add_user(sessions))
    await store.save_goal("Viagem", Decimal(1000), Decimal(250), date(2026, 12, 1))
    updated = await store.save_goal("Viagem", Decimal(2000), None, None)
    assert (updated.target_amount, updated.saved_amount) == (Decimal(2000), Decimal(250))
    assert updated.due_date == date(2026, 12, 1)
    assert len(await store.list_goals()) == 1
