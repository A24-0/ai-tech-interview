import hashlib
import time
import uuid
from typing import Annotated

from fastapi import Depends, Header, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.errors import ApiError
from app.infrastructure.db.models import Account, LoginSession
from app.infrastructure.db.session import get_session, get_session_factory

SessionFactory = Annotated[async_sessionmaker[AsyncSession], Depends(get_session_factory)]
DbSession = Annotated[AsyncSession, Depends(get_session)]


def digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def session_key(authorization: Annotated[str | None, Header()] = None) -> str:
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise ApiError(401, "unauthorized", "Требуется авторизация")
    return digest(token.strip())


SessionKey = Annotated[str, Depends(session_key)]


async def current_account(request: Request, key: SessionKey, factory: SessionFactory) -> Account:
    async with factory() as db:
        account = await db.scalar(select(Account).join(LoginSession).where(
            LoginSession.digest == key, LoginSession.expires > int(time.time())
        ))
    if account is None:
        raise ApiError(401, "unauthorized", "Войдите в аккаунт")
    request.state.actor = str(account.id)
    return account


CurrentAccount = Annotated[Account, Depends(current_account)]


async def get_current_user_id(account: CurrentAccount) -> uuid.UUID:
    return account.id


async def require_admin(account: CurrentAccount) -> uuid.UUID:
    if not account.is_admin:
        raise ApiError(403, "forbidden", "Нужна роль администратора")
    return account.id


CurrentUserId = Annotated[uuid.UUID, Depends(get_current_user_id)]
AdminUserId = Annotated[uuid.UUID, Depends(require_admin)]
