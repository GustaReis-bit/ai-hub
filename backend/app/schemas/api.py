"""Formatos de entrada e saída da API."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, HttpUrl, StringConstraints

from app.services.ollama import OllamaStatus


def _email(value: str) -> str:
    local, _, domain = value.strip().lower().partition("@")
    if not local or "." not in domain or any(c.isspace() for c in value.strip()) or "@" in domain:
        raise ValueError("e-mail inválido")
    return f"{local}@{domain}"


Email = Annotated[str, Field(max_length=254), AfterValidator(_email)]
Password = Annotated[str, Field(min_length=10, max_length=128)]
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
ModelName = Annotated[str, StringConstraints(pattern=r"^[\w.\-/]+(:[\w.\-]+)?$", max_length=200)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Output(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# --- Usuários ---


class LoginIn(Input):
    email: Email
    password: str = Field(min_length=1, max_length=128)


class NewUserIn(Input):
    name: ShortText
    email: Email
    password: Password


class CreateUserIn(NewUserIn):
    role: Literal["admin", "user"] = "user"


class UserPatch(Input):
    is_active: bool


class PasswordIn(Input):
    current_password: str = Field(max_length=128)
    new_password: Password


class Preferences(Input):
    theme: Literal["system", "light", "dark"] = "system"
    default_agent: str = Field(default="orchestrator", max_length=40)


class ProfilePatch(Input):
    name: ShortText | None = None
    preferences: Preferences | None = None


class UserOut(Output):
    id: int
    name: str
    email: str
    role: str
    is_active: bool
    preferences: Preferences


class AuthStatus(BaseModel):
    setup_required: bool


# --- Agentes ---


class ToolInfo(BaseModel):
    name: str
    description: str
    sensitive: bool


class AgentOut(BaseModel):
    slug: str
    name: str
    description: str
    specialty: str
    capabilities: list[str]
    tools: list[ToolInfo]
    permissions: list[str]
    enabled: bool
    model: str | None
    effective_model: str | None
    executions: int
    running: int


class AgentPatch(Input):
    enabled: bool | None = None
    model: ModelName | None = None


# --- Conversas e tarefas ---


class ChatIn(Input):
    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20_000)]
    agent: str = Field(default="orchestrator", max_length=40)
    conversation_id: uuid.UUID | None = None
    model: ModelName | None = None


class ChatOut(BaseModel):
    conversation_id: uuid.UUID
    task_id: uuid.UUID


class ExecutionOut(Output):
    id: uuid.UUID
    parent_id: uuid.UUID | None
    agent_slug: str
    model: str
    instruction: str
    status: str
    output: str
    tools: list[dict[str, Any]]
    warnings: list[str]
    error_message: str | None
    started_at: datetime
    finished_at: datetime | None


class ApprovalOut(Output):
    id: uuid.UUID
    task_id: uuid.UUID
    execution_id: uuid.UUID
    tool: str
    summary: str
    detail: str
    status: str
    created_at: datetime
    decided_at: datetime | None


class ApprovalDecision(Input):
    approve: bool


class LiveProgress(BaseModel):
    """Texto que o modelo está escrevendo agora. Existe só em memória."""

    execution_id: uuid.UUID
    text: str


class TaskSummary(Output):
    id: uuid.UUID
    conversation_id: uuid.UUID | None
    agent_slug: str
    model: str | None
    instruction: str
    status: str
    output: str
    warnings: list[str]
    error_code: str | None
    error_message: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


class TaskOut(TaskSummary):
    executions: list[ExecutionOut]
    approvals: list[ApprovalOut]
    live: LiveProgress | None = None


class TaskPage(BaseModel):
    items: list[TaskSummary]
    total: int


class LogOut(Output):
    id: int
    execution_id: uuid.UUID
    kind: str
    message: str
    data: dict[str, Any]
    created_at: datetime


class ConversationOut(Output):
    id: uuid.UUID
    title: str
    updated_at: datetime


class MessageOut(Output):
    id: int
    task_id: uuid.UUID | None
    role: str
    agent_slug: str | None
    content: str
    created_at: datetime


class ConversationDetail(ConversationOut):
    messages: list[MessageOut]
    tasks: list[TaskOut]


# --- Arquivos ---


class FileOut(BaseModel):
    path: str
    size_bytes: int


class FileList(BaseModel):
    folder: str
    files: list[FileOut]
    truncated: bool


# --- Configurações e painel ---


class AppSettings(BaseModel):
    ollama_base_url: str
    default_model: str | None = None
    num_ctx: int = 8192


class SettingsPatch(Input):
    ollama_base_url: HttpUrl | None = None
    default_model: ModelName | None = None
    num_ctx: int | None = Field(default=None, ge=2048, le=131_072)


class DatabaseInfo(BaseModel):
    connected: bool
    host: str
    port: int
    database: str
    user: str
    server_version: str | None
    migration: str | None
    size_bytes: int | None


class Dashboard(BaseModel):
    agents_total: int
    agents_enabled: int
    tasks_active: int
    tasks_total: int
    tasks_failed: int
    pending_approvals: int
    recent: list[TaskSummary]
    ollama: OllamaStatus
    default_model: str | None
