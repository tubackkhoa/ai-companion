import pytest

from tests.conftest import register

pytestmark = pytest.mark.integration


async def test_register_login_me_refresh_logout(app_client):
    data = await register(app_client, "a@example.com", name="Tú")
    assert data["user"]["email"] == "a@example.com"
    assert (await app_client.get("/api/auth/me")).status_code == 200  # cookie auth
    r = await app_client.post("/api/auth/login", json={"email": "A@example.com", "password": "correct-horse-battery"})
    assert r.status_code == 200
    old_refresh = app_client.cookies.get("ac_refresh")
    r = await app_client.post("/api/auth/refresh")
    assert r.status_code == 200
    # refresh tokens are single-use (rotation)
    app_client.cookies.clear()
    r = await app_client.post("/api/auth/refresh", headers={"x-refresh-token": old_refresh})
    assert r.status_code == 401
    assert (await app_client.get("/api/auth/me")).status_code == 401


async def test_wrong_password_and_duplicate_email(app_client):
    await register(app_client, "b@example.com")
    r = await app_client.post("/api/auth/login", json={"email": "b@example.com", "password": "nope-nope"})
    assert r.status_code == 401
    r = await app_client.post("/api/auth/register", json={"email": "b@example.com", "password": "another-password"})
    assert r.status_code == 409


async def test_weak_password_rejected(app_client):
    r = await app_client.post("/api/auth/register", json={"email": "c@example.com", "password": "short"})
    assert r.status_code == 422


@pytest.mark.parametrize(
    "method,path",
    [
        ("get", "/api/conversations"), ("post", "/api/conversations"), ("get", "/api/memories"),
        ("get", "/api/profile"), ("get", "/api/personality"), ("get", "/api/voice-settings"),
        ("post", "/api/livekit/token"), ("get", "/api/me/export"), ("delete", "/api/me"),
        ("get", "/api/memories/search?q=x"), ("post", "/api/speech"),
    ],
)
async def test_routes_require_auth(app_client, method, path):
    app_client.cookies.clear()
    r = await getattr(app_client, method)(path)
    assert r.status_code == 401


async def test_invalid_token_rejected(app_client):
    r = await app_client.get("/api/conversations", headers={"Authorization": "Bearer not-a-jwt"})
    assert r.status_code == 401
