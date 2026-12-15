import os
import uuid

import httpx
import pytest

from app.api.interview_ai import StandInInterviewer, get_interviewer
from app.infrastructure.ai import get_chat_provider
from app.infrastructure.ai.fake import FakeChatProvider
from app.infrastructure.ai.reviewer import review_code
from app.infrastructure.db.run_queue import PgCodeRunQueue
from app.infrastructure.db.session import get_session, get_session_factory
from app.infrastructure.sandbox.fake import FakeSandbox
from app.infrastructure.sandbox.docker_sandbox import DockerSandbox
from app.infrastructure.sandbox.runner_io import SandboxSettings
from app.main import create_app
from app.worker.processor import RunProcessor
from app.worker.settings import WorkerSettings
from tests.conftest import auth, seed_bank

pytestmark = pytest.mark.db


@pytest.mark.parametrize("level, count", [("junior", 3), ("middle", 4), ("senior", 5)])
async def test_user_journey(session_factory, level, count):
    async def session():
        async with session_factory() as db:
            yield db

    app = create_app()
    provider = FakeChatProvider()
    app.dependency_overrides.update({
        get_session: session,
        get_session_factory: lambda: session_factory,
        get_interviewer: lambda: StandInInterviewer(delay_s=0),
        get_chat_provider: lambda: provider,
    })
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as api:
        assert (await api.get("/api/ready")).status_code == 503
        topic = await seed_bank(session_factory, level=level, questions=count)
        assert (await api.get("/api/ready")).status_code == 200
        signup = await api.post("/api/auth/register", json={"email": "user@example.com", "password": "test password 123"})
        api.headers.update(auth(signup.json()["accessToken"]))
        start = await api.post("/api/interviews", json={"topicId": topic, "level": level})
        path = "/api/interviews/" + start.json()["id"]
        for _ in range(count):
            data = {"clientMessageId": str(uuid.uuid4()), "content": "Пример ответа"}
            assert "event: done" in (await api.post(path + "/messages", json=data)).text
        data = {"clientRunId": str(uuid.uuid4()), "code": "def solve(nums, k): return False"}
        run = (await api.post(path + "/runs", json=data)).json()["runId"]
        queue = PgCodeRunQueue(session_factory)

        async def review(task, code, result):
            return await review_code(task, code, result, provider)

        live = os.getenv("JOURNEY_DOCKER") == "1"
        sandbox = DockerSandbox(SandboxSettings.from_env()) if live else FakeSandbox()
        processor = RunProcessor(queue, sandbox, review, WorkerSettings())
        await processor.process(await queue.dequeue("worker"))
        assert (await api.get("/api/runs/" + run)).json()["status"] == "done"
        await api.post(path + "/finish")
        # Simulate the worker completing the review during grading.
        if level == "junior":
            run_id = uuid.UUID(run)
            ready = (await api.get("/api/runs/" + run)).json()["aiReview"]
            await queue.save_review(run_id, {})
            original = provider.complete_json

            async def grade(*args, **kwargs):
                await queue.save_review(run_id, ready)
                return await original(*args, **kwargs)

            provider.complete_json = grade
        report = (await api.post(path + "/report")).json()
        assert len(report["theory"]) == count
        assert report["practice"]["code"] == data["code"]
        assert report["practice"]["total"] == (1 if live else 3)
        assert report["practice"]["runId"] == run
        assert report["practice"]["review"]["issues"][0]["line"] == 1
        assert (await api.get("/api/interviews")).json()[0]["status"] == "finished"
        assert (await api.get("/api/progress")).json()[0]["graded"] == 0

        denied = await api.request("DELETE", "/api/auth/me", json={"password": "another password"})
        assert denied.status_code == 403
        removed = await api.request("DELETE", "/api/auth/me", json={"password": "test password 123"})
        assert removed.status_code == 204
        assert (await api.get("/api/auth/me")).status_code == 401
        async with session_factory() as db:
            from sqlalchemy import func, select
            from app.infrastructure.db.models import Account, InterviewSession, LoginSession, Message, Report
            from app.infrastructure.db.code_runs import CodeRunModel
            for table in (Account, LoginSession, InterviewSession, Message, CodeRunModel, Report):
                assert await db.scalar(select(func.count()).select_from(table)) == 0
