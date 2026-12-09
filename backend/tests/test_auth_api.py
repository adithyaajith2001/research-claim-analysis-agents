import importlib

import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def client(tmp_path, monkeypatch):
    import auth
    monkeypatch.setattr(auth, "DATA_DIR", tmp_path)
    monkeypatch.setattr(auth, "USERS_FILE", tmp_path / "users.json")
    monkeypatch.setattr(auth, "USAGE_FILE", tmp_path / "usage.json")
    monkeypatch.setattr(auth, "SECRET_FILE", tmp_path / "secret.txt")
    monkeypatch.setenv("RCAI_AUTH", "on")
    monkeypatch.setenv("RCAI_DAILY_LIMIT", "2")
    import main
    monkeypatch.setattr(main, "_history_read", lambda: {})
    monkeypatch.setattr(main, "_history_write", lambda data: None)
    return TestClient(main.app)


def sign_up(client, email="a@example.com"):
    response = client.post("/api/auth/signup", json={"name": "A", "email": email, "password": "longpassword"})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['token']}"}


def test_public_paths_stay_open(client):
    assert client.get("/api/health").status_code == 200
    assert client.get("/api/share/unknown").status_code == 404


def test_api_needs_sign_in(client):
    assert client.post("/api/jobs", json={"query": "MMLU of Mistral 7B"}).status_code == 401
    assert client.get("/api/history").status_code == 401


def test_signup_login_and_wrong_password(client):
    sign_up(client)
    assert client.post("/api/auth/signup", json={"email": "a@example.com", "password": "longpassword"}).status_code == 409
    assert client.post("/api/auth/login", json={"email": "A@example.com", "password": "longpassword"}).status_code == 200
    assert client.post("/api/auth/login", json={"email": "a@example.com", "password": "wrongpass1"}).status_code == 401


def test_short_password_rejected(client):
    assert client.post("/api/auth/signup", json={"email": "b@example.com", "password": "short"}).status_code == 400


def test_tampered_token_rejected(client):
    headers = sign_up(client)
    bad = {"Authorization": headers["Authorization"][:-2] + "xx"}
    assert client.get("/api/history", headers=bad).status_code == 401


def test_cannot_read_another_accounts_history(client):
    headers = sign_up(client)
    assert client.get("/api/history", headers=headers).status_code == 200
    assert client.get("/api/history?email=other@example.com", headers=headers).status_code == 403


def test_daily_limit(client, monkeypatch):
    import auth
    headers = sign_up(client)
    auth.use_quota("a@example.com")
    auth.use_quota("a@example.com")
    with pytest.raises(auth.AuthError) as error:
        auth.use_quota("a@example.com")
    assert error.value.status == 429
