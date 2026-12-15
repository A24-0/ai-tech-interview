import secrets
import time
import uuid

import anyio
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import APIRouter, Response
from pydantic import ConfigDict, EmailStr, Field, SecretStr
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentAccount, SessionFactory, SessionKey, digest
from app.api.errors import ApiError
from app.api.schemas.interviews import Level
from app.domain.base import CamelModel
from app.infrastructure.db.models import Account, InterviewSession, LoginSession

router = APIRouter(prefix="/auth", tags=["auth"])
hasher = PasswordHasher()
dummy = hasher.hash(secrets.token_urlsafe())
limit = anyio.CapacityLimiter(2)
DAY = 86400


class Credentials(CamelModel):
    model_config = ConfigDict(extra="forbid")
    email: EmailStr
    password: SecretStr = Field(min_length=12, max_length=256)


class Profile(CamelModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(max_length=80)
    level: Level


class User(Profile):
    id: uuid.UUID
    email: str
    is_admin: bool


class Grant(CamelModel):
    access_token: str
    expires_at: int
    user: User


async def issue(db: AsyncSession, account: Account, response: Response, deadline: int | None = None) -> Grant:
    now = int(time.time())
    deadline = deadline if deadline is not None else now + 30 * DAY
    expires = min(now + DAY, deadline)
    token = secrets.token_urlsafe(32)
    await db.execute(delete(LoginSession).where(
        LoginSession.account_id == account.id, LoginSession.expires <= now
    ))
    db.add(LoginSession(digest=digest(token), account_id=account.id, expires=expires, deadline=deadline))
    response.headers["Cache-Control"] = "no-store"
    return Grant(access_token=token, expires_at=expires, user=User.model_validate(account, from_attributes=True))


@router.post("/register", status_code=201)
async def register(data: Credentials, factory: SessionFactory, response: Response) -> Grant:
    encoded = await anyio.to_thread.run_sync(hasher.hash, data.password.get_secret_value(), limiter=limit)
    account = Account(email=data.email.lower(), password_hash=encoded)
    async with factory() as db, db.begin():
        db.add(account)
        try:
            await db.flush()
        except IntegrityError:
            raise ApiError(409, "email_taken", "Адрес уже зарегистрирован") from None
        return await issue(db, account, response)


@router.post("/login")
async def login(data: Credentials, factory: SessionFactory, response: Response) -> Grant:
    async with factory() as db:
        account = await db.scalar(select(Account).where(Account.email == data.email.lower()))
    try:
        await anyio.to_thread.run_sync(
            hasher.verify, account.password_hash if account else dummy,
            data.password.get_secret_value(), limiter=limit,
        )
    except VerifyMismatchError:
        account = None
    if account is None:
        raise ApiError(401, "invalid_credentials", "Неверная почта или пароль")
    async with factory() as db, db.begin():
        return await issue(db, account, response)


@router.post("/refresh")
async def refresh(key: SessionKey, account: CurrentAccount, factory: SessionFactory, response: Response) -> Grant:
    async with factory() as db, db.begin():
        deadline = await db.scalar(delete(LoginSession).where(
            LoginSession.digest == key, LoginSession.expires > int(time.time())
        ).returning(LoginSession.deadline))
        if deadline is None:
            raise ApiError(401, "unauthorized", "Войдите в аккаунт")
        return await issue(db, account, response, deadline)


@router.post("/logout", status_code=204)
async def logout(key: SessionKey, factory: SessionFactory) -> None:
    async with factory() as db, db.begin():
        await db.execute(delete(LoginSession).where(LoginSession.digest == key))


@router.get("/me")
async def me(account: CurrentAccount) -> User:
    return User.model_validate(account, from_attributes=True)


@router.put("/me")
async def update(data: Profile, account: CurrentAccount, factory: SessionFactory) -> User:
    async with factory() as db, db.begin():
        db.add(account)
        account.name = data.name.strip()
        account.level = data.level
        return await me(account)


class Confirmation(CamelModel):
    password: SecretStr = Field(min_length=12, max_length=256)


@router.delete("/me", status_code=204)
async def remove_account(data: Confirmation, account: CurrentAccount, factory: SessionFactory) -> None:
    try:
        await anyio.to_thread.run_sync(
            hasher.verify, account.password_hash, data.password.get_secret_value(), limiter=limit,
        )
    except VerifyMismatchError:
        raise ApiError(403, "confirmation_failed", "Не удалось подтвердить пароль") from None
    async with factory() as db, db.begin():
        await db.get(Account, account.id, with_for_update=True)
        await db.execute(delete(LoginSession).where(LoginSession.account_id == account.id))
        # The database cascades interview deletion to messages, submissions and reports.
        await db.execute(delete(InterviewSession).where(InterviewSession.user_id == account.id))
        await db.execute(delete(Account).where(Account.id == account.id))
