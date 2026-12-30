from __future__ import annotations

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, BackgroundTasks, Query

from app.api.deps import ConfigDep, CurrentUser, RunnerDep, SessionDep
from app.core.errors import AppError, not_found
from app.models.entities import Message, Task
from app.repositories.agents import AgentRepository
from app.repositories.conversations import ConversationRepository
from app.repositories.tasks import TaskRepository
from app.repositories.users import UserRepository
from app.schemas.api import (
    ApprovalDecision,
    ApprovalOut,
    ChatIn,
    ChatOut,
    ConversationDetail,
    ConversationOut,
    LogOut,
    MessageOut,
    TaskOut,
    TaskPage,
    TaskSummary,
)
from app.services.settings import load_settings
from app.services.task_runner import TaskRunner

router = APIRouter()


def _task(task: Task, runner: TaskRunner) -> TaskOut:
    view = TaskOut.model_validate(task)
    view.live = runner.live(task.id)
    return view


@router.post("/chat", status_code=202, tags=["Conversas"])
async def send_message(
    data: ChatIn,
    user: CurrentUser,
    session: SessionDep,
    runner: RunnerDep,
    config: ConfigDep,
    background: BackgroundTasks,
) -> ChatOut:
    """Cria a tarefa e responde na hora. Acompanhe por GET /tasks/{task_id}."""
    agent = await AgentRepository(session).get(data.agent)
    if agent is None:
        raise not_found("O agente")
    if not agent.enabled:
        raise AppError(409, "agent_disabled", f"O agente {agent.name} está desativado.")
    settings = await load_settings(session, config)
    if not (data.model or agent.model or settings.default_model):
        raise AppError(409, "model_not_selected", "Nenhum modelo selecionado. Escolha um em Configurações.")

    conversations, tasks = ConversationRepository(session), TaskRepository(session)
    # Segura a linha do usuário para que dois envios simultâneos não furem os limites.
    await UserRepository(session).lock(user.id)
    if await tasks.count_active(user.id) >= config.max_active_tasks_per_user:
        raise AppError(
            429, "too_many_tasks", "Você já tem muitas tarefas em andamento. Aguarde uma terminar."
        )
    if data.conversation_id is None:
        title = " ".join(data.message.split())
        conversation = await conversations.create(user.id, title if len(title) <= 80 else f"{title[:79]}…")
    else:
        found = await conversations.get(data.conversation_id, user.id)
        if found is None:
            raise not_found("A conversa")
        conversation = found
        if await tasks.count_active(user.id, conversation.id):
            raise AppError(
                409, "conversation_busy", "Aguarde a resposta atual antes de enviar outra mensagem."
            )

    task = Task(
        user_id=user.id,
        conversation_id=conversation.id,
        agent_slug=agent.slug,
        model=data.model,
        instruction=data.message,
    )
    await tasks.add(task)
    await conversations.add_message(
        Message(conversation_id=conversation.id, task_id=task.id, role="user", content=data.message)
    )
    # Roda depois da confirmação da transação; antes disso a tarefa não existe para outras sessões.
    background.add_task(_submit, runner, task.id)
    return ChatOut(conversation_id=conversation.id, task_id=task.id)


async def _submit(runner: TaskRunner, task_id: uuid.UUID) -> None:
    runner.submit(task_id)


@router.get("/conversations", tags=["Conversas"])
async def list_conversations(user: CurrentUser, session: SessionDep) -> list[ConversationOut]:
    found = await ConversationRepository(session).recent(user.id)
    return [ConversationOut.model_validate(item) for item in found]


@router.get("/conversations/{conversation_id}", tags=["Conversas"])
async def get_conversation(
    conversation_id: uuid.UUID, user: CurrentUser, session: SessionDep, runner: RunnerDep
) -> ConversationDetail:
    conversations = ConversationRepository(session)
    conversation = await conversations.get(conversation_id, user.id)
    if conversation is None:
        raise not_found("A conversa")
    return ConversationDetail(
        id=conversation.id,
        title=conversation.title,
        updated_at=conversation.updated_at,
        messages=[MessageOut.model_validate(m) for m in await conversations.messages(conversation_id)],
        tasks=[_task(t, runner) for t in await TaskRepository(session).for_conversation(conversation_id)],
    )


@router.delete("/conversations/{conversation_id}", status_code=204, tags=["Conversas"])
async def delete_conversation(conversation_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> None:
    """Exclui a conversa e as mensagens. As tarefas continuam no histórico."""
    conversations = ConversationRepository(session)
    conversation = await conversations.get(conversation_id, user.id)
    if conversation is None:
        raise not_found("A conversa")
    if await TaskRepository(session).count_active(user.id, conversation_id):
        raise AppError(409, "conversation_busy", "Cancele a tarefa em andamento antes de excluir a conversa.")
    await conversations.delete(conversation)


@router.get("/tasks", tags=["Tarefas"])
async def list_tasks(
    user: CurrentUser,
    session: SessionDep,
    status: Literal[
        "active", "queued", "running", "waiting_approval", "succeeded", "partial", "failed", "cancelled"
    ]
    | None = None,
    agent: Annotated[str | None, Query(max_length=40)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> TaskPage:
    items, total = await TaskRepository(session).page(
        user.id, status=status, agent=agent, limit=limit, offset=offset
    )
    return TaskPage(items=[TaskSummary.model_validate(item) for item in items], total=total)


@router.get("/tasks/{task_id}", tags=["Tarefas"])
async def get_task(task_id: uuid.UUID, user: CurrentUser, session: SessionDep, runner: RunnerDep) -> TaskOut:
    task = await TaskRepository(session).get(task_id, user.id, details=True)
    if task is None:
        raise not_found("A tarefa")
    return _task(task, runner)


@router.get("/tasks/{task_id}/logs", tags=["Tarefas"])
async def get_logs(task_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> list[LogOut]:
    tasks = TaskRepository(session)
    if await tasks.get(task_id, user.id) is None:
        raise not_found("A tarefa")
    return [LogOut.model_validate(log) for log in await tasks.logs(task_id)]


@router.post("/tasks/{task_id}/cancel", status_code=204, tags=["Tarefas"])
async def cancel_task(task_id: uuid.UUID, user: CurrentUser, session: SessionDep, runner: RunnerDep) -> None:
    if await TaskRepository(session).get(task_id, user.id) is None:
        raise not_found("A tarefa")
    if not await runner.cancel(task_id):
        raise AppError(409, "task_finished", "A tarefa já terminou.")


@router.get("/approvals", tags=["Aprovações"])
async def list_approvals(user: CurrentUser, session: SessionDep) -> list[ApprovalOut]:
    """Pedidos que esperam a sua decisão."""
    pending = await TaskRepository(session).pending_approvals(user.id)
    return [ApprovalOut.model_validate(item) for item in pending]


@router.post("/approvals/{approval_id}", status_code=204, tags=["Aprovações"])
async def decide_approval(
    approval_id: uuid.UUID,
    data: ApprovalDecision,
    user: CurrentUser,
    session: SessionDep,
    runner: RunnerDep,
) -> None:
    if await TaskRepository(session).approval(approval_id, user.id) is None:
        raise not_found("O pedido de aprovação")
    if not await runner.decide(approval_id, data.approve, user.id):
        raise AppError(409, "already_decided", "Esse pedido já foi decidido ou expirou.")
