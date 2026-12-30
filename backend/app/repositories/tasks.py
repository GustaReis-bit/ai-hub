from __future__ import annotations

import uuid
from collections.abc import Sequence

from sqlalchemy import ColumnElement, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.entities import TASK_ACTIVE, AgentLog, Approval, Execution, Task


class TaskRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, task: Task) -> None:
        self._session.add(task)
        await self._session.flush()

    async def get(self, task_id: uuid.UUID, user_id: int, *, details: bool = False) -> Task | None:
        query = select(Task).where(Task.id == task_id, Task.user_id == user_id)
        if details:
            query = query.options(selectinload(Task.executions), selectinload(Task.approvals))
        return await self._session.scalar(query)

    async def for_conversation(self, conversation_id: uuid.UUID) -> Sequence[Task]:
        result = await self._session.scalars(
            select(Task)
            .where(Task.conversation_id == conversation_id)
            .order_by(Task.created_at)
            .options(selectinload(Task.executions), selectinload(Task.approvals))
        )
        return result.all()

    async def page(
        self, user_id: int, *, status: str | None, agent: str | None, limit: int, offset: int
    ) -> tuple[Sequence[Task], int]:
        filters: list[ColumnElement[bool]] = [Task.user_id == user_id]
        if status == "active":
            filters.append(Task.status.in_(TASK_ACTIVE))
        elif status:
            filters.append(Task.status == status)
        if agent:
            # Encontra também tarefas do orquestrador em que o agente participou.
            filters.append(Task.id.in_(select(Execution.task_id).where(Execution.agent_slug == agent)))
        total = await self._session.scalar(select(func.count()).select_from(Task).where(*filters)) or 0
        items = await self._session.scalars(
            select(Task).where(*filters).order_by(Task.created_at.desc()).limit(limit).offset(offset)
        )
        return items.all(), total

    async def count_active(self, user_id: int, conversation_id: uuid.UUID | None = None) -> int:
        query = select(func.count()).select_from(Task)
        query = query.where(Task.user_id == user_id, Task.status.in_(TASK_ACTIVE))
        if conversation_id is not None:
            query = query.where(Task.conversation_id == conversation_id)
        return await self._session.scalar(query) or 0

    async def counts(self, user_id: int) -> tuple[int, int, int]:
        """Ativas, total e com falha."""
        row = (
            await self._session.execute(
                select(
                    func.count().filter(Task.status.in_(TASK_ACTIVE)),
                    func.count(),
                    func.count().filter(Task.status == "failed"),
                ).where(Task.user_id == user_id)
            )
        ).one()
        return row[0], row[1], row[2]

    async def logs(self, task_id: uuid.UUID) -> Sequence[AgentLog]:
        result = await self._session.scalars(
            select(AgentLog)
            .join(Execution, Execution.id == AgentLog.execution_id)
            .where(Execution.task_id == task_id)
            .order_by(AgentLog.id)
        )
        return result.all()

    async def pending_approvals(self, user_id: int) -> Sequence[Approval]:
        result = await self._session.scalars(
            select(Approval)
            .join(Task, Task.id == Approval.task_id)
            .where(Task.user_id == user_id, Approval.status == "pending")
            .order_by(Approval.created_at)
        )
        return result.all()

    async def approval(self, approval_id: uuid.UUID, user_id: int) -> Approval | None:
        return await self._session.scalar(
            select(Approval)
            .join(Task, Task.id == Approval.task_id)
            .where(Approval.id == approval_id, Task.user_id == user_id)
        )

    async def settle_approval(
        self, approval_id: uuid.UUID, status: str, decided_by: int | None = None
    ) -> bool:
        """Decide uma aprovação pendente. Só a primeira decisão vale; as demais devolvem False."""
        settled = await self._session.scalar(
            update(Approval)
            .where(Approval.id == approval_id, Approval.status == "pending")
            .values(status=status, decided_by=decided_by, decided_at=func.now())
            .returning(Approval.id)
        )
        return settled is not None

    async def close_open_work(self, message: str, task_id: uuid.UUID | None = None) -> None:
        """Encerra execuções e aprovações abertas de uma tarefa, ou de todas se `task_id` for None."""
        executions = update(Execution).where(Execution.status == "running")
        approvals = update(Approval).where(Approval.status == "pending")
        if task_id is not None:
            executions = executions.where(Execution.task_id == task_id)
            approvals = approvals.where(Approval.task_id == task_id)
        await self._session.execute(
            executions.values(
                status="failed", error_code="interrupted", error_message=message, finished_at=func.now()
            )
        )
        await self._session.execute(approvals.values(status="expired", decided_at=func.now()))

    async def fail_interrupted(self) -> None:
        """Na partida, encerra o que ficou aberto quando o servidor parou."""
        message = "O servidor foi reiniciado durante a execução. Envie o pedido de novo."
        await self._session.execute(
            update(Task)
            .where(Task.status.in_(TASK_ACTIVE))
            .values(status="failed", error_code="interrupted", error_message=message, finished_at=func.now())
        )
        await self.close_open_work(message)
