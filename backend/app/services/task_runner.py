"""Execução das tarefas em segundo plano, com persistência, aprovação e cancelamento."""

from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy import select, update

from agents.core.contracts import AgentRequest, AgentResult, ChatMessage
from agents.core.llm import LLMProvider
from agents.core.registry import AgentRegistry
from agents.core.runtime import AgentRuntime, AgentSettings, Budget
from agents.core.tools import Preview, Toolbox, ToolContext
from app.core.config import Config
from app.database.session import SessionFactory
from app.models.entities import AgentLog, Approval, Execution, Message, Task
from app.repositories.agents import AgentRepository
from app.repositories.conversations import ConversationRepository
from app.repositories.finance import SqlFinanceStore
from app.repositories.tasks import TaskRepository
from app.schemas.api import LiveProgress
from app.services.ollama import OllamaClient
from app.services.sandbox import DockerSandbox
from app.services.settings import load_settings
from app.services.workspace import WorkspaceService

logger = logging.getLogger(__name__)
HISTORY_MESSAGES = 12


class TaskRunner:
    def __init__(
        self,
        config: Config,
        sessions: SessionFactory,
        registry: AgentRegistry,
        toolbox: Toolbox,
        workspaces: WorkspaceService,
        http: httpx.AsyncClient,
    ) -> None:
        self._config = config
        self._sessions = sessions
        self.registry = registry
        self.toolbox = toolbox
        self._workspaces = workspaces
        self._http = http
        self._gate = asyncio.Semaphore(config.max_concurrent_llm_calls)
        self._running: dict[uuid.UUID, asyncio.Task[None]] = {}
        self._decisions: dict[uuid.UUID, asyncio.Future[bool]] = {}
        self._live: dict[uuid.UUID, LiveProgress] = {}
        self._clients: dict[str, OllamaClient] = {}
        self._stopping = False

    # --- Ciclo de vida ---

    async def start(self) -> None:
        async with self._sessions.begin() as session:
            await AgentRepository(session).sync(self.registry.manifests())
            await TaskRepository(session).fail_interrupted()

    async def stop(self) -> None:
        self._stopping = True
        active = list(self._running.values())
        for task in active:
            task.cancel()
        await asyncio.gather(*active, return_exceptions=True)

    def llm(self, base_url: str) -> OllamaClient:
        if base_url not in self._clients:
            self._clients = {base_url: OllamaClient(self._http, base_url, self._gate)}
        return self._clients[base_url]

    def provider(self, base_url: str) -> LLMProvider:
        """Ponto único de troca do provedor de modelos."""
        return self.llm(base_url)

    def submit(self, task_id: uuid.UUID) -> None:
        job = asyncio.create_task(self._run(task_id), name=f"task-{task_id}")
        self._running[task_id] = job
        job.add_done_callback(lambda _: self._forget(task_id))

    def _forget(self, task_id: uuid.UUID) -> None:
        self._running.pop(task_id, None)
        self._live.pop(task_id, None)

    async def cancel(self, task_id: uuid.UUID) -> bool:
        job = self._running.get(task_id)
        if job is None:
            return False
        job.cancel()
        await asyncio.wait([job])
        return True

    async def wait(self, task_id: uuid.UUID) -> None:
        if job := self._running.get(task_id):
            await asyncio.wait([job])

    def live(self, task_id: uuid.UUID) -> LiveProgress | None:
        return self._live.get(task_id)

    # --- Aprovações ---

    async def decide(self, approval_id: uuid.UUID, approve: bool, user_id: int) -> bool:
        """Grava a decisão e libera o agente. False se já havia decisão ou se ela expirou."""
        async with self._sessions.begin() as session:
            settled = await TaskRepository(session).settle_approval(
                approval_id, "approved" if approve else "rejected", user_id
            )
        future = self._decisions.get(approval_id)
        if settled and future is not None and not future.done():
            future.set_result(approve)
        return settled

    async def wait_decision(self, task_id: uuid.UUID, approval: Approval) -> bool:
        future: asyncio.Future[bool] = asyncio.get_running_loop().create_future()
        self._decisions[approval.id] = future
        try:
            # O registro no banco vem depois do future: uma decisão imediata nunca se perde.
            async with self._sessions.begin() as session:
                session.add(approval)
                await _set_status(session, task_id, "waiting_approval")
            try:
                async with asyncio.timeout(self._config.approval_timeout_seconds):
                    approved = await asyncio.shield(future)
            except TimeoutError:
                async with self._sessions.begin() as session:
                    expired = await TaskRepository(session).settle_approval(approval.id, "expired")
                # Se a decisão chegou no último instante, ela já está no banco e prevalece.
                approved = False if expired else await future
            async with self._sessions.begin() as session:
                await _set_status(session, task_id, "running")
            return approved
        finally:
            self._decisions.pop(approval.id, None)

    # --- Execução ---

    async def _run(self, task_id: uuid.UUID) -> None:
        try:
            result = await self._execute(task_id)
            await self._finish(task_id, result)
        except asyncio.CancelledError:
            # O cancelamento pode vir da pessoa ou do desligamento; o registro precisa terminar.
            ending = (
                (
                    "failed",
                    "interrupted",
                    "O servidor foi desligado durante a execução. Envie o pedido de novo.",
                )
                if self._stopping
                else ("cancelled", None, "Execução cancelada.")
            )
            await asyncio.shield(self._abort(task_id, *ending))
        except Exception:
            logger.exception("falha ao executar a tarefa", extra={"task_id": str(task_id)})
            try:
                await self._abort(
                    task_id, "failed", "internal_error", "Erro interno ao executar a tarefa. Veja os logs."
                )
            except Exception:
                logger.exception("não foi possível registrar a falha", extra={"task_id": str(task_id)})

    async def _execute(self, task_id: uuid.UUID) -> AgentResult:
        async with self._sessions.begin() as session:
            task = await session.get_one(Task, task_id)
            task.status, task.started_at = "running", datetime.now(UTC)
            settings = await load_settings(session, self._config)
            agents = await AgentRepository(session).all()
            history = await self._history(ConversationRepository(session), task)
        config = self._config
        runtime = AgentRuntime(
            registry=self.registry,
            toolbox=self.toolbox,
            llm=self.provider(settings.ollama_base_url),
            observer=DatabaseObserver(self._sessions, task_id, self._live),
            approvals=DatabaseApprovalGate(self, task_id),
            tools_context=ToolContext(
                workspace=self._workspaces.folder(task.user_id),
                today=datetime.now(ZoneInfo(config.timezone)).date(),
                finance=SqlFinanceStore(self._sessions, task.user_id),
                sandbox=self._sandbox(),
                user_text="\n".join([*(m.content for m in history if m.role == "user"), task.instruction]),
            ),
            default_model=settings.default_model,
            model_override=task.model,
            num_ctx=settings.num_ctx,
            agent_settings={a.slug: AgentSettings(enabled=a.enabled, model=a.model) for a in agents},
            budget=Budget(active_seconds=config.task_active_timeout_seconds),
        )
        return await runtime.invoke(
            task.agent_slug, AgentRequest(instruction=task.instruction, history=history)
        )

    def _sandbox(self) -> DockerSandbox | None:
        config = self._config
        if not config.sandbox_enabled:
            return None
        images = {"python": config.sandbox_python_image, "node": config.sandbox_node_image}
        return DockerSandbox(images, config.sandbox_timeout_seconds)

    @staticmethod
    async def _history(conversations: ConversationRepository, task: Task) -> list[ChatMessage]:
        if task.conversation_id is None:
            return []
        messages = await conversations.messages(task.conversation_id, last=HISTORY_MESSAGES + 1)
        return [
            ChatMessage(role="user" if m.role == "user" else "assistant", content=m.content)
            for m in messages
            if not (m.task_id == task.id and m.role == "user")
        ][-HISTORY_MESSAGES:]

    async def _finish(self, task_id: uuid.UUID, result: AgentResult) -> None:
        async with self._sessions.begin() as session:
            task = await session.get_one(Task, task_id)
            task.status = result.status.value
            task.output = result.output
            task.warnings = result.warnings
            task.finished_at = datetime.now(UTC)
            if result.error is not None:
                task.error_code, task.error_message = result.error.code, result.error.message
            if result.output and task.conversation_id is not None:
                await ConversationRepository(session).add_message(
                    Message(
                        conversation_id=task.conversation_id,
                        task_id=task.id,
                        role="assistant",
                        agent_slug=result.agent,
                        content=result.output,
                    )
                )

    async def _abort(self, task_id: uuid.UUID, status: str, code: str | None, message: str) -> None:
        async with self._sessions.begin() as session:
            await session.execute(
                update(Task)
                .where(Task.id == task_id)
                .values(status=status, error_code=code, error_message=message, finished_at=datetime.now(UTC))
            )
            await TaskRepository(session).close_open_work(message, task_id)


async def _set_status(session: Any, task_id: uuid.UUID, status: str) -> None:
    await session.execute(update(Task).where(Task.id == task_id).values(status=status))


class DatabaseObserver:
    def __init__(
        self, sessions: SessionFactory, task_id: uuid.UUID, live: dict[uuid.UUID, LiveProgress]
    ) -> None:
        self._sessions, self._task_id, self._live = sessions, task_id, live

    async def started(self, agent: str, parent_id: str | None, request: AgentRequest, model: str) -> str:
        async with self._sessions.begin() as session:
            execution = Execution(
                task_id=self._task_id,
                parent_id=uuid.UUID(parent_id) if parent_id else None,
                agent_slug=agent,
                model=model,
                instruction=request.instruction,
            )
            session.add(execution)
            await session.flush()
            return str(execution.id)

    async def finished(self, execution_id: str, result: AgentResult) -> None:
        self._live.pop(self._task_id, None)
        async with self._sessions.begin() as session:
            execution = await session.scalar(select(Execution).where(Execution.id == uuid.UUID(execution_id)))
            assert execution is not None  # noqa: S101 - criada por started()
            execution.status = result.status.value
            execution.output = result.output
            execution.tools = [
                {"tool": o.tool, "ok": o.ok, "approved": o.approved, "output": o.output[:1000]}
                for o in result.tools
            ]
            execution.warnings = result.warnings
            execution.finished_at = datetime.now(UTC)
            if result.error is not None:
                execution.error_code = result.error.code
                execution.error_message = result.error.message

    async def event(
        self, execution_id: str, kind: str, message: str, data: dict[str, Any] | None = None
    ) -> None:
        async with self._sessions.begin() as session:
            session.add(
                AgentLog(execution_id=uuid.UUID(execution_id), kind=kind, message=message, data=data or {})
            )

    async def stream(self, execution_id: str, text: str) -> None:
        self._live[self._task_id] = LiveProgress(execution_id=uuid.UUID(execution_id), text=text)


class DatabaseApprovalGate:
    def __init__(self, runner: TaskRunner, task_id: uuid.UUID) -> None:
        self._runner, self._task_id = runner, task_id

    async def request(
        self, execution_id: str, tool: str, arguments: dict[str, Any], preview: Preview
    ) -> bool:
        approval = Approval(
            id=uuid.uuid4(),
            task_id=self._task_id,
            execution_id=uuid.UUID(execution_id),
            tool=tool,
            arguments=arguments,
            summary=preview.summary,
            detail=preview.detail,
        )
        return await self._runner.wait_decision(self._task_id, approval)
