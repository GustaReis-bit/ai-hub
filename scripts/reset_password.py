"""Redefine a senha de uma conta e encerra as sessões abertas dela."""

from __future__ import annotations

import asyncio
import getpass
import sys

from app.core.config import get_config
from app.core.security import hash_password
from app.database.session import create_engine, create_session_factory
from app.repositories.users import UserRepository


async def reset(email: str, password: str) -> bool:
    engine = create_engine(get_config().database_url)
    try:
        async with create_session_factory(engine).begin() as session:
            user = await UserRepository(session).by_email(email.strip().lower())
            if user is None:
                return False
            user.password_hash = await hash_password(password)
            user.token_version += 1
            return True
    finally:
        await engine.dispose()


def main() -> int:
    if len(sys.argv) != 2:
        print("Uso: python scripts/reset_password.py email@example.com")
        return 2
    password = getpass.getpass("Nova senha (mínimo de 10 caracteres): ")
    if not 10 <= len(password) <= 128:
        print("A senha precisa ter de 10 a 128 caracteres.")
        return 1
    if password != getpass.getpass("Repita a senha: "):
        print("As senhas não coincidem.")
        return 1
    if not asyncio.run(reset(sys.argv[1], password)):
        print("Não existe conta com esse e-mail.")
        return 1
    print("Senha redefinida.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
