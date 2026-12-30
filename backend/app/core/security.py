"""Senhas, sessões e limite de tentativas de login."""

from __future__ import annotations

import asyncio
import time
from collections import deque
from datetime import UTC, datetime, timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from app.core.config import Config

_hasher = PasswordHasher()
# Usado quando o e-mail não existe, para que a resposta leve o mesmo tempo.
_DUMMY_HASH = _hasher.hash("senha-inexistente")


async def hash_password(password: str) -> str:
    return await asyncio.to_thread(_hasher.hash, password)


async def verify_password(password: str, stored: str | None) -> bool:
    def check() -> bool:
        try:
            return _hasher.verify(stored or _DUMMY_HASH, password) and stored is not None
        except (VerificationError, InvalidHashError):
            return False

    return await asyncio.to_thread(check)


def create_session_token(user_id: int, version: int, config: Config) -> str:
    now = datetime.now(UTC)
    claims = {
        "sub": str(user_id),
        "ver": version,
        "iat": now,
        "exp": now + timedelta(hours=config.session_hours),
    }
    return jwt.encode(claims, config.secret_key.get_secret_value(), algorithm="HS256")


def read_session_token(token: str, config: Config) -> tuple[int, int] | None:
    try:
        claims = jwt.decode(
            token,
            config.secret_key.get_secret_value(),
            algorithms=["HS256"],
            options={"require": ["sub", "ver", "exp"]},
        )
        return int(claims["sub"]), int(claims["ver"])
    except (jwt.InvalidTokenError, ValueError):
        return None


class LoginLimiter:
    """Bloqueia uma chave após muitas falhas seguidas. Em memória: um processo, uma instância."""

    def __init__(self, max_failures: int = 5, window_seconds: float = 300, max_keys: int = 10_000) -> None:
        self._max, self._window, self._max_keys = max_failures, window_seconds, max_keys
        self._failures: dict[str, deque[float]] = {}

    def blocked(self, key: str) -> bool:
        attempts = self._failures.get(key)
        if attempts is None:
            return False
        limit = time.monotonic() - self._window
        while attempts and attempts[0] < limit:
            attempts.popleft()
        if not attempts:
            del self._failures[key]
        return len(attempts) >= self._max

    def fail(self, key: str) -> None:
        if key not in self._failures and len(self._failures) >= self._max_keys:
            self._failures.pop(next(iter(self._failures)))
        self._failures.setdefault(key, deque()).append(time.monotonic())

    def reset(self, key: str) -> None:
        self._failures.pop(key, None)
