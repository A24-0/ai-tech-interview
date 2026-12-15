import logging
import time

from fastapi import APIRouter
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.api.deps import SessionFactory
from app.api.errors import ApiError
from app.infrastructure.db.models import Account, Report, Topic

router = APIRouter()
logger = logging.getLogger("uvicorn.error")


@router.get("/api/ready")
async def ready(factory: SessionFactory) -> dict[str, bool]:
    try:
        async with factory() as db:
            await db.execute(select(Account.id).limit(1))
            await db.execute(select(Report.session_id).limit(1))
            if await db.scalar(select(Topic.id).limit(1)) is None:
                raise ApiError(503, "empty_bank", "Банк не загружен")
    except (OSError, SQLAlchemyError, TimeoutError):
        raise ApiError(503, "not_ready", "База временно недоступна") from None
    return {"ready": True}


class Audit:
    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not scope["path"].startswith("/api/"):
            return await self.app(scope, receive, send)
        started = time.monotonic()
        status = 500

        async def record(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, record)
        finally:
            route = getattr(scope.get("route"), "path", "unknown")
            logger.info("audit actor=%s method=%s route=%s status=%s ms=%d",
                        scope.get("state", {}).get("actor", "-"), scope["method"],
                        route, status, (time.monotonic() - started) * 1000)


@router.get("/api/access")
async def access() -> dict[str, object]:
    """Free MVP. No checkout or payment collection is enabled."""
    return {"plan": "free", "paymentsEnabled": False, "checkoutUrl": None}
