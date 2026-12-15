"""Acceptance test for the disposable Compose stack. Launch inside the CI API container."""
import asyncio
import json
import math
import os
import time
import uuid
from pathlib import Path

import httpx


async def main():
    if os.getenv("POSTGRES_DB") != "acceptance" or os.getenv("LLM_PROVIDER") != "fake":
        raise SystemExit("Use the disposable acceptance environment")
    tasks = json.loads(Path("content/tasks/python_basics.json").read_text())["tasks"]
    solutions = {item["title"]: item["referenceSolution"] for item in tasks}
    async with httpx.AsyncClient(base_url="http://127.0.0.1:8000/api/", timeout=30) as api:
        async def request(method, path, headers=None, **kwargs):
            result = await api.request(method, path, headers=headers, **kwargs)
            result.raise_for_status()
            return result.json()

        async def register():
            body = {"email": f"{uuid.uuid4().hex}@example.com", "password": uuid.uuid4().hex}
            grant = await request("POST", "auth/register", json=body)
            return {"Authorization": "Bearer " + grant["accessToken"]}

        accounts = await asyncio.gather(*(register() for _ in range(30)))
        topics = await request("GET", "topics", accounts[0])
        topic = next(row["id"] for row in topics if row["level"] == "junior")

        async def interview(headers):
            data = await request("POST", "interviews", headers, json={"topicId": topic, "level": "junior"})
            path = "interviews/" + data["id"]
            for _ in range(3):
                reply = await api.post(path + "/messages", headers=headers, json={
                    "clientMessageId": str(uuid.uuid4()), "content": "Пример ответа",
                })
                reply.raise_for_status()
                assert "event: done" in reply.text
            task = (await request("GET", path, headers))["task"]
            return headers, path, solutions[task["title"]]

        sessions = await asyncio.gather(*(interview(h) for h in accounts))
        print("active interviews", len(sessions), flush=True)

        async def submit(headers, path, code):
            started = time.monotonic()
            run = await request("POST", path + "/runs", headers, json={
                "code": code, "clientRunId": str(uuid.uuid4()),
            })
            async with asyncio.timeout(60):
                while True:
                    status = await request("GET", "runs/" + run["runId"], headers)
                    if status["status"] == "done":
                        assert status["result"]["verdict"] == "passed", status["result"]["verdict"]
                        assert not status["result"].get("demo")
                        return time.monotonic() - started
                    assert status["status"] in ("queued", "running"), status["status"]
                    await asyncio.sleep(0.1)

        durations = sorted(await asyncio.gather(*(submit(*s) for s in sessions[:10])))
        p95 = durations[math.ceil(0.95 * len(durations)) - 1]
        print(f"parallel submissions={len(durations)} p95={p95:.3f}s", flush=True)

        async def finish(headers, path, code, submitted):
            await request("POST", path + "/finish", headers)
            if submitted:
                reply = await api.post(path + "/report", headers={**headers, "Prefer": "respond-async"})
                assert reply.status_code == 202
                async with asyncio.timeout(60):
                    while True:
                        saved = await api.get(path + "/report", headers=headers)
                        if saved.status_code != 202:
                            saved.raise_for_status()
                            report = saved.json()
                            break
                        await asyncio.sleep(0.5)
            else:
                report = await request("POST", path + "/report", headers)
            assert len(report["theory"]) == 3
            if submitted:
                assert report["practice"]["score"] == 10 and report["practice"]["code"] == code
            assert await request("GET", path + "/report", headers) == report

        await asyncio.gather(*(finish(*s, i < 10) for i, s in enumerate(sessions)))
        print("verified reports", len(sessions))
        assert p95 <= 5, "Fast submissions exceed the 5 second target"


asyncio.run(main())
