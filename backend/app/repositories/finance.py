from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert

from agents.core.tools import GoalData, TransactionData
from app.database.session import SessionFactory
from app.models.entities import Goal, Transaction


class SqlFinanceStore:
    """Implementa `FinanceStore`. O usuário é fixado aqui; o modelo não consegue escolher outro."""

    def __init__(self, sessions: SessionFactory, user_id: int) -> None:
        self._sessions = sessions
        self._user_id = user_id

    async def add_transaction(
        self, kind: str, amount: Decimal, category: str, description: str, occurred_on: date
    ) -> TransactionData:
        async with self._sessions.begin() as session:
            row = Transaction(
                user_id=self._user_id,
                kind=kind,
                amount=amount,
                category=category,
                description=description,
                occurred_on=occurred_on,
            )
            session.add(row)
            await session.flush()
            return _transaction(row)

    async def list_transactions(
        self, start: date | None, end: date | None, category: str | None, limit: int | None
    ) -> list[TransactionData]:
        query = select(Transaction).where(Transaction.user_id == self._user_id)
        if start:
            query = query.where(Transaction.occurred_on >= start)
        if end:
            query = query.where(Transaction.occurred_on <= end)
        if category:
            query = query.where(func.lower(Transaction.category) == category.strip().lower())
        query = query.order_by(Transaction.occurred_on.desc(), Transaction.id.desc()).limit(limit)
        async with self._sessions() as session:
            return [_transaction(row) for row in await session.scalars(query)]

    async def get_transaction(self, transaction_id: int) -> TransactionData | None:
        async with self._sessions() as session:
            row = await session.scalar(
                select(Transaction).where(
                    Transaction.id == transaction_id, Transaction.user_id == self._user_id
                )
            )
            return _transaction(row) if row else None

    async def delete_transaction(self, transaction_id: int) -> bool:
        async with self._sessions.begin() as session:
            deleted = await session.scalar(
                delete(Transaction)
                .where(Transaction.id == transaction_id, Transaction.user_id == self._user_id)
                .returning(Transaction.id)
            )
            return deleted is not None

    async def save_goal(
        self, name: str, target_amount: Decimal, saved_amount: Decimal | None, due_date: date | None
    ) -> GoalData:
        changes: dict[str, object] = {"target_amount": target_amount}
        if saved_amount is not None:
            changes["saved_amount"] = saved_amount
        if due_date is not None:
            changes["due_date"] = due_date
        async with self._sessions.begin() as session:
            row = await session.scalar(
                insert(Goal)
                .values(user_id=self._user_id, name=name, **changes)
                .on_conflict_do_update(index_elements=[Goal.user_id, Goal.name], set_=changes)
                .returning(Goal)
            )
            assert row is not None  # noqa: S101 - RETURNING de um upsert sempre traz a linha
            return _goal(row)

    async def list_goals(self) -> list[GoalData]:
        async with self._sessions() as session:
            rows = await session.scalars(select(Goal).where(Goal.user_id == self._user_id).order_by(Goal.id))
            return [_goal(row) for row in rows]


def _transaction(row: Transaction) -> TransactionData:
    return TransactionData(
        id=row.id,
        kind=row.kind,
        amount=row.amount,
        category=row.category,
        description=row.description,
        occurred_on=row.occurred_on,
    )


def _goal(row: Goal) -> GoalData:
    return GoalData(
        id=row.id,
        name=row.name,
        target_amount=row.target_amount,
        saved_amount=row.saved_amount,
        due_date=row.due_date,
    )
