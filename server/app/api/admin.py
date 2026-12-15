# Copyright (c) 2026 AI Tech Interview authors. All rights reserved.
# Proprietary and confidential. See LICENSE in the project root.
"""Admin endpoints: bank import (FR-16)."""

from fastapi import APIRouter
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.api.deps import AdminUserId, SessionFactory
from app.api.errors import ApiError
from app.infrastructure.db.models import Account, InterviewSession, Question, CodeTask, Topic
from app.domain.bank import BankQuestion, BankTask, Bank, ImportResult, UnknownTopicError
from app.infrastructure.db.bank_import import import_bank

router = APIRouter(prefix="/admin", tags=["admin"])


@router.post("/import", response_model=ImportResult)
async def import_bank_endpoint(bank: Bank, _: AdminUserId, factory: SessionFactory) -> ImportResult:
    """Topics, questions and tasks in one transaction; a repeated import creates no duplicates."""
    try:
        async with factory() as db, db.begin():
            return await import_bank(db, bank)
    except UnknownTopicError as exc:
        raise ApiError(422, "unknown_topic", "Тема не найдена", detail=f"topicCode {exc.code!r}") from None
    except IntegrityError:  # the bank changed under us (another import without the PostgreSQL lock)
        raise ApiError(409, "import_conflict", "Банк изменился во время импорта, повторите") from None


class QuestionRecord(BankQuestion):
    id: int


class TaskRecord(BankTask):
    id: int


@router.get("/questions")
async def questions(_: AdminUserId, factory: SessionFactory) -> list[QuestionRecord]:
    async with factory() as db:
        rows = await db.execute(select(Question, Topic.code).join(Topic).order_by(Question.id))
        return [QuestionRecord.model_validate({**vars(row), "topic_code": code}) for row, code in rows]


@router.get("/tasks")
async def tasks(_: AdminUserId, factory: SessionFactory) -> list[TaskRecord]:
    async with factory() as db:
        rows = await db.execute(select(CodeTask, Topic.code).join(Topic).order_by(CodeTask.id))
        return [TaskRecord.model_validate({**vars(row), "topic_code": code}) for row, code in rows]


async def replace(factory: SessionFactory, key: int, data: BankQuestion | BankTask) -> None:
    try:
        async with factory() as db, db.begin():
            model = Question if isinstance(data, BankQuestion) else CodeTask
            row = await db.get(model, key, with_for_update=True)
            if row is None:
                raise ApiError(404, "entry_missing", "Запись не найдена")
            topic = await db.scalar(select(Topic.id).where(Topic.code == data.topic_code))
            if topic is None:
                raise ApiError(422, "unknown_topic", "Тема не найдена")
            row.topic_id = topic
            for field in type(data).model_fields:
                if field != "topic_code":
                    setattr(row, field, getattr(data, field))
    except IntegrityError:
        raise ApiError(409, "duplicate_entry", "Такая запись уже существует") from None


@router.put("/questions/{key}", status_code=204)
async def edit_question(key: int, data: BankQuestion, _: AdminUserId, factory: SessionFactory) -> None:
    await replace(factory, key, data)


@router.put("/tasks/{key}", status_code=204)
async def edit_task(key: int, data: BankTask, _: AdminUserId, factory: SessionFactory) -> None:
    await replace(factory, key, data)


@router.get("/metrics")
async def metrics(_: AdminUserId, factory: SessionFactory) -> dict[str, int]:
    """Account-level counts for the free pilot. Exclude staff and legacy demo owners."""
    completions = (select(InterviewSession.user_id, func.count().label("total"))
                   .where(InterviewSession.status == "finished")
                   .group_by(InterviewSession.user_id).subquery())
    query = (select(func.count(Account.id).label("registered"),
                    func.count(completions.c.total).label("completedOnceOrMore"),
                    func.count().filter(completions.c.total >= 2).label("completedTwiceOrMore"))
             .outerjoin(completions, completions.c.user_id == Account.id)
             .where(Account.is_admin.is_(False)))
    async with factory() as db:
        return dict((await db.execute(query)).mappings().one())


@router.get("/queues")
async def queues(_: AdminUserId, factory: SessionFactory) -> dict[str, dict[str, int]]:
    """Depth and failures without source code, model output or account identifiers."""
    from datetime import UTC, datetime

    from app.infrastructure.db.code_runs import CodeRunModel
    from app.infrastructure.db.models import ReportJob

    now = datetime.now(UTC)
    async with factory() as db:
        runs = dict((await db.execute(
            select(CodeRunModel.status, func.count()).where(
                CodeRunModel.status.in_(("queued", "running", "failed"))
            ).group_by(CodeRunModel.status)
        )).all())
        reports = (await db.execute(select(
            func.count().filter(ReportJob.failed.is_(True)),
            func.count().filter(ReportJob.failed.is_(False), ReportJob.lease_until > now),
            func.count(),
        ))).one()
    failed, running, total = reports
    return {
        "runs": {status: runs.get(status, 0) for status in ("queued", "running", "failed")},
        "reports": {"queued": total - failed - running, "running": running, "failed": failed},
    }
