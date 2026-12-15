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
