from __future__ import annotations

from fastapi import APIRouter, Request, Response

from app.api.deps import SESSION_COOKIE, AdminUser, ConfigDep, CurrentUser, LimiterDep, SessionDep
from app.core.config import Config
from app.core.errors import AppError, not_found
from app.core.security import create_session_token, hash_password, verify_password
from app.models.entities import User
from app.repositories.users import UserRepository
from app.schemas.api import (
    AuthStatus,
    CreateUserIn,
    LoginIn,
    NewUserIn,
    PasswordIn,
    ProfilePatch,
    UserOut,
    UserPatch,
)

router = APIRouter(tags=["Contas"])


def _open_session(response: Response, user: User, config: Config) -> None:
    response.set_cookie(
        SESSION_COOKIE,
        create_session_token(user.id, user.token_version, config),
        max_age=config.session_hours * 3600,
        httponly=True,
        secure=config.cookie_secure,
        samesite="strict",
    )


@router.get("/auth/status")
async def auth_status(session: SessionDep) -> AuthStatus:
    """Informa se ainda falta criar o primeiro administrador."""
    return AuthStatus(setup_required=await UserRepository(session).count() == 0)


@router.post("/auth/setup", status_code=201)
async def setup(data: NewUserIn, response: Response, session: SessionDep, config: ConfigDep) -> UserOut:
    """Cria o primeiro administrador. Só funciona enquanto não existe nenhum usuário."""
    users = UserRepository(session)
    await users.lock_setup()
    if await users.count():
        raise AppError(409, "already_configured", "A instalação já tem um administrador.")
    user = await _create(users, session, data, role="admin")
    _open_session(response, user, config)
    return UserOut.model_validate(user)


@router.post("/auth/login")
async def login(
    data: LoginIn,
    request: Request,
    response: Response,
    session: SessionDep,
    config: ConfigDep,
    limiter: LimiterDep,
) -> UserOut:
    key = f"{request.client.host if request.client else '-'}|{data.email}"
    if limiter.blocked(key):
        raise AppError(429, "too_many_attempts", "Muitas tentativas. Aguarde cinco minutos.")
    user = await UserRepository(session).by_email(data.email)
    valid = await verify_password(data.password, user.password_hash if user else None)
    if user is None or not valid or not user.is_active:
        limiter.fail(key)
        raise AppError(401, "invalid_credentials", "E-mail ou senha incorretos.")
    limiter.reset(key)
    _open_session(response, user, config)
    return UserOut.model_validate(user)


@router.post("/auth/logout", status_code=204)
async def logout(response: Response) -> None:
    response.delete_cookie(SESSION_COOKIE, httponly=True, samesite="strict")


@router.post("/auth/password")
async def change_password(
    data: PasswordIn, response: Response, user: CurrentUser, config: ConfigDep
) -> UserOut:
    """Troca a senha e encerra as outras sessões."""
    if not await verify_password(data.current_password, user.password_hash):
        raise AppError(403, "invalid_credentials", "A senha atual está incorreta.")
    user.password_hash = await hash_password(data.new_password)
    user.token_version += 1
    _open_session(response, user, config)
    return UserOut.model_validate(user)


@router.get("/me")
async def me(user: CurrentUser) -> UserOut:
    return UserOut.model_validate(user)


@router.patch("/me")
async def update_me(data: ProfilePatch, user: CurrentUser) -> UserOut:
    if data.name is not None:
        user.name = data.name
    if data.preferences is not None:
        user.preferences = data.preferences.model_dump()
    return UserOut.model_validate(user)


@router.get("/users")
async def list_users(_: AdminUser, session: SessionDep) -> list[UserOut]:
    return [UserOut.model_validate(user) for user in await UserRepository(session).all()]


@router.post("/users", status_code=201)
async def create_user(data: CreateUserIn, _: AdminUser, session: SessionDep) -> UserOut:
    return UserOut.model_validate(await _create(UserRepository(session), session, data, data.role))


@router.patch("/users/{user_id}")
async def update_user(user_id: int, data: UserPatch, admin: AdminUser, session: SessionDep) -> UserOut:
    user = await UserRepository(session).get(user_id)
    if user is None:
        raise not_found("O usuário")
    if user.id == admin.id:
        raise AppError(409, "own_account", "Você não pode desativar a própria conta.")
    user.is_active = data.is_active
    return UserOut.model_validate(user)


async def _create(users: UserRepository, session: SessionDep, data: NewUserIn, role: str) -> User:
    if await users.by_email(data.email):
        raise AppError(409, "email_in_use", "Já existe uma conta com esse e-mail.")
    user = User(name=data.name, email=data.email, password_hash=await hash_password(data.password), role=role)
    users.add(user)
    await session.flush()
    await session.refresh(user)
    return user
