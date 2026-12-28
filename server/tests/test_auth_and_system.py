from __future__ import annotations

from fastapi.testclient import TestClient


def test_health_and_unauthenticated_protection(client: TestClient) -> None:
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["ok"] is True
    assert r.json()["service"] == "pipo-kidtv"

    assert client.get("/api/profiles").status_code == 401
    assert client.get("/api/system/settings").status_code == 401
    assert client.get("/api/tv/bootstrap").status_code == 401


def test_login_logout_and_change_password(client: TestClient) -> None:
    assert client.get("/api/auth/status").json()["authenticated"] is False

    bad = client.post("/api/auth/login", json={"password": "wrong"})
    assert bad.status_code == 401

    ok = client.post("/api/auth/login", json={"password": "test-password-123"})
    assert ok.status_code == 200
    assert client.get("/api/auth/status").json()["authenticated"] is True

    ch = client.post(
        "/api/auth/change-password",
        json={"current_password": "test-password-123", "new_password": "new-secure-password"},
    )
    assert ch.status_code == 200

    client.post("/api/auth/logout")
    assert client.get("/api/auth/status").json()["authenticated"] is False
    assert client.post("/api/auth/login", json={"password": "test-password-123"}).status_code == 401
    assert client.post("/api/auth/login", json={"password": "new-secure-password"}).status_code == 200


def test_login_rate_limiter(client: TestClient) -> None:
    for _ in range(10):
        r = client.post("/api/auth/login", json={"password": "bad"})
        assert r.status_code == 401
    blocked = client.post("/api/auth/login", json={"password": "bad"})
    assert blocked.status_code == 429


def test_system_settings_and_parent_pin(auth_client: TestClient, tv_headers: dict[str, str]) -> None:
    s = auth_client.get("/api/system/settings").json()
    assert s["warn1_min"] == 5
    assert s["warn2_min"] == 1
    assert s["hdmi_cec_enabled"] is True

    upd = auth_client.patch(
        "/api/system/settings",
        json={
            "warn1_min": 7,
            "warn2_min": 2,
            "show_mini_timer": False,
            "hdmi_cec_enabled": False,
            "standby_sec": 90,
            "new_parent_pin": "5678",
            "telegram_enabled": True,
            "telegram_chat_ids": "123456",
            "ai_provider": "openai",
            "ai_api_key": "sk-test-1234567890",
        },
    )
    assert upd.status_code == 200
    data = upd.json()
    assert data["warn1_min"] == 7
    assert data["warn2_min"] == 2
    assert data["show_mini_timer"] is False
    assert data["hdmi_cec_enabled"] is False
    assert data["standby_sec"] == 90
    assert data["ai_api_key_set"] is True
    assert "sk-test" not in data["ai_api_key_masked"]

    # Old PIN fails, new PIN passes
    assert auth_client.post("/api/tv/verify-pin", headers=tv_headers, json={"pin": "1234"}).json()["ok"] is False
    assert auth_client.post("/api/tv/verify-pin", headers=tv_headers, json={"pin": "5678"}).json()["ok"] is True
