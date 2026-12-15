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
