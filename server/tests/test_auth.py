from tests.conftest import auth

DATA = {"email": "Person@example.com", "password": "a long test phrase"}


async def test_account_lifecycle(client):
    created = await client.post("/api/auth/register", json=DATA)
    assert created.status_code == 201, created.text
    user = created.json()["user"]
    assert user["email"] == "person@example.com" and not user["isAdmin"]
    assert (await client.post("/api/auth/register", json=DATA)).status_code == 409
    headers = auth(created.json()["accessToken"])
    profile = {"level": "middle", "name": "Анна"}
    assert (await client.put("/api/auth/me", headers=headers, json=profile)).status_code == 200
    renewed = await client.post("/api/auth/refresh", headers=headers)
    assert renewed.json()["user"]["level"] == "middle"
    assert (await client.get("/api/auth/me", headers=headers)).status_code == 401
    fresh = auth(renewed.json()["accessToken"])
    assert (await client.post("/api/auth/logout", headers=fresh)).status_code == 204
    assert (await client.get("/api/auth/me", headers=fresh)).status_code == 401
    login = await client.post("/api/auth/login", json=DATA)
    assert login.json()["user"]["name"] == "Анна"
    assert login.json()["user"]["id"] == user["id"]
    assert (await client.post("/api/auth/login", json=dict(DATA, password="wrong password"))).status_code == 401


async def test_validation(client):
    response = await client.post("/api/auth/register", json=dict(DATA, password="short"))
    assert response.status_code == 422 and "short" not in response.text


async def test_free_access(client):
    assert (await client.get("/api/access")).json() == {
        "plan": "free", "paymentsEnabled": False, "checkoutUrl": None,
    }
