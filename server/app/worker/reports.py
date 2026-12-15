"""One independent report consumer per worker. No DB lock is held during grading."""
import asyncio
import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.results import generate_report
from app.domain.ai import ChatProvider
from app.infrastructure.ai import get_chat_provider
from app.infrastructure.db.models import ReportJob

logger = logging.getLogger("app.worker")
Factory = async_sessionmaker[AsyncSession]
TIMEOUT = 600


async def process_next(factory: Factory, provider: ChatProvider) -> bool:
    now = datetime.now(UTC)
    lease = now + timedelta(seconds=TIMEOUT + 30)
    async with factory() as db, db.begin():
        job = await db.scalar(
            select(ReportJob)
            .where(ReportJob.failed.is_(False), or_(ReportJob.lease_until.is_(None), ReportJob.lease_until <= now))
            .order_by(ReportJob.created_at).limit(1).with_for_update(skip_locked=True)
        )
        if job is None:
            return False
        session_id = job.session_id
        job.lease_until = lease

    try:
        async with asyncio.timeout(TIMEOUT):
            await generate_report(session_id, factory, provider)
    except (Exception, asyncio.CancelledError) as exc:
        cancelled = isinstance(exc, asyncio.CancelledError)
        async with factory() as db, db.begin():
            await db.execute(update(ReportJob).where(
                ReportJob.session_id == session_id, ReportJob.lease_until == lease
            ).values(lease_until=None, failed=not cancelled))
        if cancelled:
            raise
        logger.warning("report_failed session=%s reason=%s", session_id, type(exc).__name__)
    return True


async def consume(factory: Factory) -> None:
    while True:
        try:
            if await process_next(factory, get_chat_provider()):
                continue
        except Exception:
            logger.exception("report_queue_unavailable")
        await asyncio.sleep(1)
