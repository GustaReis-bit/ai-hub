"""Configuração lida de variáveis de ambiente e do arquivo .env na raiz."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict
from sqlalchemy import URL

ROOT = Path(__file__).resolve().parents[3]


class Config(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")

    environment: Literal["development", "production", "test"] = "development"
    log_level: str = "INFO"
    timezone: str = "America/Sao_Paulo"

    secret_key: SecretStr = Field(min_length=32)
    session_hours: int = Field(default=12, ge=1, le=720)
    cookie_secure: bool = False
    allowed_origins: Annotated[list[str], NoDecode] = ["http://localhost:5173", "http://127.0.0.1:5173"]

    postgres_user: str = "aihub"
    postgres_password: SecretStr
    postgres_db: str = "aihub"
    postgres_host: str = "127.0.0.1"
    postgres_port: int = 5433

    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_idle_timeout_seconds: float = Field(default=300, gt=0)

    max_concurrent_llm_calls: int = Field(default=1, ge=1, le=16)
    max_active_tasks_per_user: int = Field(default=3, ge=1, le=50)
    task_active_timeout_seconds: float = Field(default=1800, gt=0)
    approval_timeout_seconds: float = Field(default=900, gt=0)

    workspace_dir: Path = ROOT / "workspace"
    max_upload_mb: int = Field(default=10, ge=1, le=100)
    sandbox_enabled: bool = False
    sandbox_python_image: str = "python:3.13-slim"
    sandbox_node_image: str = "node:24-alpine"
    sandbox_timeout_seconds: float = Field(default=60, gt=0, le=600)

    @field_validator("allowed_origins", mode="before")
    @classmethod
    def _split(cls, value: object) -> object:
        if isinstance(value, str):
            return [item.strip().rstrip("/") for item in value.split(",") if item.strip()]
        return value

    @field_validator("workspace_dir")
    @classmethod
    def _absolute(cls, value: Path) -> Path:
        return value if value.is_absolute() else (ROOT / value).resolve()

    @property
    def database_url(self) -> URL:
        return URL.create(
            "postgresql+psycopg",
            username=self.postgres_user,
            password=self.postgres_password.get_secret_value(),
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
        )


@lru_cache
def get_config() -> Config:
    return Config()  # os campos obrigatórios vêm do ambiente
