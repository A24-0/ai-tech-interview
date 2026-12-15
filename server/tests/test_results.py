from tests.conftest import auth, seed_bank, send, start


async def test_reports(client, factory):
    topic = await seed_bank(factory)
    assert (await client.get("/api/topics", headers=auth())).json()[0]["questions"] == 4
    sid = (await start(client, topic))["id"]
    url = f"/api/interviews/{sid}"
    report = url + "/report"
    assert (await client.post(report, headers=auth())).status_code == 409
    await send(client, sid)
    await client.post(url + "/finish", headers=auth())
    result = (await client.post(report, headers=auth())).json()
    assert result["theory"][0]["messageIds"] == [2]
    assert result["demo"] and result["score"] is None
    assert (await client.get(report, headers=auth())).json() == result
    assert (await client.post(report, headers=auth())).json() == result
    assert (await client.get(report, headers=auth("bob"))).status_code == 404
    assert (await client.get("/api/interviews", headers=auth())).json()[0]["reportedAt"]
    assert (await client.get("/api/progress", headers=auth())).json()[0]["finished"] == 1
    assert (await client.get("/api/progress", headers=auth("bob"))).json() == []


async def test_partial_credit_requires_second_assessment():
    from unittest.mock import AsyncMock
    from app.api.results import Grade, evaluate
    from app.infrastructure.db.models import Question

    provider = AsyncMock()
    question = Question(text="Что такое стек?", expected_answer="LIFO", criterion="Принцип работы")
    zero = Grade(score=0, feedback="Нет ответа")
    partial = Grade(score=5, feedback="Не описан порядок извлечения")
    provider.complete_json.side_effect = [zero, partial, zero, zero, partial]
    assert await evaluate(provider, question, ["У стека есть push"]) == partial
    assert await evaluate(provider, question, ["FIFO"]) == zero
    assert await evaluate(provider, question, ["Структура данных"]) == partial
    assert provider.complete_json.await_count == 5


async def test_pilot_counts_unique_accounts(client, factory):
    topic = await seed_bank(factory)
    for _ in range(2):
        sid = (await start(client, topic))["id"]
        await client.post(f"/api/interviews/{sid}/finish", headers=auth())
    assert (await client.get("/api/admin/metrics", headers=auth())).status_code == 403
    assert (await client.get("/api/admin/metrics", headers=auth("root"))).json() == {
        "registered": 2, "completedOnceOrMore": 1, "completedTwiceOrMore": 1,
    }


async def test_background_report_retry_and_ownership(client, factory):
    from app.infrastructure.ai.fake import FakeChatProvider
    from app.worker.reports import process_next

    sid = (await start(client, await seed_bank(factory)))["id"]
    await send(client, sid)
    path = "/api/interviews/" + sid
    await client.post(path + "/finish", headers=auth())
    url = path + "/report"
    headers = {**auth(), "Prefer": "respond-async"}
    for _ in range(2):
        response = await client.post(url, headers=headers)
        assert response.status_code == 202
        assert response.headers["location"] == url
    assert (await client.get(url, headers=auth("bob"))).status_code == 404
    assert (await client.get(url, headers=auth())).status_code == 202
    assert await process_next(factory, FakeChatProvider(fail=True))
    assert (await client.get(url, headers=auth())).status_code == 503
    assert not await process_next(factory, FakeChatProvider())
    assert (await client.post(url, headers=headers)).status_code == 202
    assert await process_next(factory, FakeChatProvider())
    report = await client.get(url, headers=auth())
    assert report.status_code == 200 and report.json()["sessionId"] == sid
    assert (await client.post(url, headers=headers)).json() == report.json()
    assert not await process_next(factory, FakeChatProvider())


async def test_report_resumes_after_worker_stop(client, factory):
    import asyncio
    from unittest.mock import AsyncMock
    import pytest
    from app.infrastructure.ai.fake import FakeChatProvider
    from app.worker.reports import process_next

    sid = (await start(client, await seed_bank(factory)))["id"]
    await send(client, sid)
    path = "/api/interviews/" + sid
    await client.post(path + "/finish", headers=auth())
    url = path + "/report"
    await client.post(url, headers={**auth(), "Prefer": "respond-async"})
    entered = asyncio.Event()

    async def stalled(*args, **kwargs):
        entered.set()
        await asyncio.Event().wait()

    provider = AsyncMock()
    provider.complete_json.side_effect = stalled
    job = asyncio.create_task(process_next(factory, provider))
    await asyncio.wait_for(entered.wait(), 5)
    assert not await process_next(factory, FakeChatProvider())
    job.cancel()
    with pytest.raises(asyncio.CancelledError):
        await job
    assert await process_next(factory, FakeChatProvider())
    assert (await client.get(url, headers=auth())).status_code == 200


async def test_queue_counts(client, factory):
    from app.infrastructure.ai.fake import FakeChatProvider
    from app.worker.reports import process_next

    endpoint = "/api/admin/queues"
    assert (await client.get(endpoint, headers=auth())).status_code == 403
    sid = (await start(client, await seed_bank(factory)))["id"]
    await send(client, sid)
    path = "/api/interviews/" + sid
    await client.post(path + "/finish", headers=auth())
    await client.post(path + "/report", headers={**auth(), "Prefer": "respond-async"})
    counts = (await client.get(endpoint, headers=auth("root"))).json()
    assert counts["reports"] == {"queued": 1, "running": 0, "failed": 0}
    assert counts["runs"] == {"queued": 0, "running": 0, "failed": 0}
    await process_next(factory, FakeChatProvider(fail=True))
    counts = (await client.get(endpoint, headers=auth("root"))).json()
    assert counts["reports"] == {"queued": 0, "running": 0, "failed": 1}
