from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Config
from app.repositories.settings import SettingsRepository
from app.schemas.api import AppSettings, SettingsPatch


async def load_settings(session: AsyncSession, config: Config) -> AppSettings:
    stored = await SettingsRepository(session).all()
    known = {key: value for key, value in stored.items() if key in AppSettings.model_fields}
    return AppSettings.model_validate({"ollama_base_url": config.ollama_base_url, **known})


async def update_settings(session: AsyncSession, patch: SettingsPatch, user_id: int) -> None:
    changes = patch.model_dump(mode="json", exclude_unset=True)
    for required in ("ollama_base_url", "num_ctx"):
        if required in changes and changes[required] is None:
            del changes[required]
    if "ollama_base_url" in changes:
        changes["ollama_base_url"] = changes["ollama_base_url"].rstrip("/")
    await SettingsRepository(session).save(changes, user_id)
