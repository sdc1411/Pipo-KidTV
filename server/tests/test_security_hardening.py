"""Regression tests for Phase 2 security hardening & anti-bypass measures."""

from __future__ import annotations

import asyncio
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.db.database import Database
from app.main import create_app
from app.quiz.ai_providers import resolve_ai_connections
from app.security import ENC_PREFIX
from app.timeutil import today_str


class _RecordingBot:
    def __init__(self) -> None:
        self.sent: list[str] = []

    async def send_message(self, text: str, reply_markup: dict | None = None) -> bool:
        self.sent.append(text)
        return True

    async def stop(self) -> None:
        return None


def _profile(client: TestClient, child_id: str) -> dict:
    return next(p for p in client.get("/api/profiles").json()["profiles"] if p["id"] == child_id)


def test_verify_pin_rate_limits_and_alerts_parents(
    auth_client: TestClient, app_instance, tv_headers: dict[str, str]
) -> None:
    bot = _RecordingBot()
    app_instance.state.telegram = bot

    # 5 wrong attempts for parent PIN lock out parent scope
    for _ in range(5):
        r = auth_client.post("/api/tv/verify-pin", headers=tv_headers, json={"pin": "9999"})
        assert r.status_code == 200
        assert r.json()["ok"] is False

    blocked = auth_client.post("/api/tv/verify-pin", headers=tv_headers, json={"pin": "1234"})
    assert blocked.status_code == 429
    assert int(blocked.headers.get("Retry-After", "0")) >= 1
    assert any("5 lần nhập sai mã PIN Bố Mẹ" in m for m in bot.sent)

    # Child scope is independent of parent scope
    auth_client.patch("/api/profiles/na", json={"child_pin_enabled": True, "child_pin": "2468"})
    ok_child = auth_client.post(
        "/api/tv/verify-pin", headers=tv_headers, json={"pin": "2468", "child_id": "na"}
    )
    assert ok_child.status_code == 200
    assert ok_child.json()["ok"] is True

    # 5 wrong attempts on child PIN lock out child scope
    for _ in range(5):
        r = auth_client.post(
            "/api/tv/verify-pin", headers=tv_headers, json={"pin": "0000", "child_id": "na"}
        )
        assert r.status_code == 200
        assert r.json()["ok"] is False
    blocked_child = auth_client.post(
        "/api/tv/verify-pin", headers=tv_headers, json={"pin": "2468", "child_id": "na"}
    )
    assert blocked_child.status_code == 429
    assert any("Bé Na" in m for m in bot.sent)


def test_child_pin_is_hashed_at_rest_and_preserved_on_blank_patch(
    auth_client: TestClient, app_instance, tv_headers: dict[str, str]
) -> None:
    resp = auth_client.patch("/api/profiles/na", json={"child_pin_enabled": True, "child_pin": "2468"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["child_pin"] == ""
    assert body["child_pin_set"] is True
    assert body["child_pin_length"] == 4

    raw = auth_client.portal.call(
        app_instance.state.db.fetch_one, "SELECT child_pin, child_pin_length FROM child_profiles WHERE id = 'na'"
    )
    assert raw["child_pin"].startswith("pbkdf2_sha256$")
    assert "2468" not in raw["child_pin"]
    assert raw["child_pin_length"] == 4

    boot = auth_client.get("/api/tv/bootstrap", headers=tv_headers).json()
    na_boot = next(p for p in boot["profiles"] if p["id"] == "na")
    assert na_boot["child_pin"] == ""
    assert na_boot["child_pin_set"] is True
    assert na_boot["child_pin_length"] == 4
    assert na_boot["child_pin_hash"].startswith("pbkdf2_sha256$")

    # Patching with blank child_pin while enabled preserves existing PIN hash
    auth_client.patch("/api/profiles/na", json={"name": "Bé Na Mới", "child_pin": ""})
    assert (
        auth_client.post("/api/tv/verify-pin", headers=tv_headers, json={"pin": "2468", "child_id": "na"}).json()["ok"]
        is True
    )


def test_secrets_are_encrypted_at_rest_and_legacy_values_migrate(
    auth_client: TestClient, app_instance, tmp_path: Path
) -> None:
    auth_client.patch(
        "/api/system/settings",
        json={"telegram_token": "tg-super-secret", "zalo_token": "zalo-super-secret"},
    )
    conn_resp = auth_client.post(
        "/api/system/ai-connections",
        json={
            "name": "Gemini Test",
            "provider": "gemini",
            "api_key": "AIzaSy-PLAIN-SECRET-9999",
            "model": "gemini-2.5-flash",
            "thinking_level": "low",
        },
    )
    assert conn_resp.status_code == 201
    conn_id = conn_resp.json()["id"]

    db = app_instance.state.db
    raw_tg = auth_client.portal.call(
        db.fetch_one, "SELECT value FROM system_settings WHERE key = 'telegram_token'"
    )["value"]
    raw_zalo = auth_client.portal.call(
        db.fetch_one, "SELECT value FROM system_settings WHERE key = 'zalo_token'"
    )["value"]
    raw_ai = auth_client.portal.call(
        db.fetch_one, "SELECT api_key FROM ai_connections WHERE id = ?", (conn_id,)
    )["api_key"]
    assert raw_tg.startswith(ENC_PREFIX) and "tg-super-secret" not in raw_tg
    assert raw_zalo.startswith(ENC_PREFIX) and "zalo-super-secret" not in raw_zalo
    assert raw_ai.startswith(ENC_PREFIX) and "PLAIN-SECRET" not in raw_ai

    # Decryption helpers return original secrets transparently
    assert auth_client.portal.call(db.get_setting, "telegram_token") == "tg-super-secret"
    assert auth_client.portal.call(db.get_setting, "zalo_token") == "zalo-super-secret"
    resolved = auth_client.portal.call(resolve_ai_connections, db, conn_id)
    assert resolved[0]["api_key"] == "AIzaSy-PLAIN-SECRET-9999"

    # Simulate legacy plaintext values and verify re-running init_db encrypts them + hashes child_pin
    async def migrate_check() -> None:
        d = Database(Settings(db_path=tmp_path / "legacy.db"))
        await d.connect()
        await d.conn.execute(
            "UPDATE system_settings SET value = 'legacy-tg-plain' WHERE key = 'telegram_token'"
        )
        await d.conn.execute(
            "UPDATE child_profiles SET child_pin = '4321', child_pin_enabled = 1 WHERE id = 'na'"
        )
        await d.conn.commit()
        await d.init_db()
        enc_tg = (
            await d.fetch_one("SELECT value FROM system_settings WHERE key = 'telegram_token'")
        )["value"]
        hashed_pin = (
            await d.fetch_one("SELECT child_pin, child_pin_length FROM child_profiles WHERE id = 'na'")
        )
        assert enc_tg.startswith(ENC_PREFIX)
        assert await d.get_setting("telegram_token") == "legacy-tg-plain"
        assert hashed_pin["child_pin"].startswith("pbkdf2_sha256$")
        assert hashed_pin["child_pin_length"] == 4
        await d.close()

    asyncio.run(migrate_check())


def test_media_and_apk_require_parent_or_tv_auth(
    client: TestClient, app_instance, tv_headers: dict[str, str]
) -> None:
    media_file = app_instance.state.settings.media_dir / "sample_q.png"
    media_file.parent.mkdir(parents=True, exist_ok=True)
    media_file.write_bytes(b"\x89PNG\r\n\x1a\n")

    apk_file = app_instance.state.settings.apk_dir / "pipo-kidtv-tv.apk"
    apk_file.parent.mkdir(parents=True, exist_ok=True)
    apk_file.write_bytes(b"PK\x03\x04fakeapk")

    # Unauthenticated requests refused
    assert client.get("/api/media/sample_q.png").status_code == 401
    assert client.get("/api/tv/app-apk").status_code == 401

    # TV token allowed
    assert client.get("/api/media/sample_q.png", headers=tv_headers).status_code == 200
    assert client.get("/api/tv/app-apk", headers=tv_headers).status_code == 200

    # Parent session allowed
    login = client.post("/api/auth/login", json={"password": "test-password-123"})
    assert login.status_code == 200
    assert client.get("/api/media/sample_q.png").status_code == 200
    assert client.get("/api/tv/app-apk").status_code == 200


def test_guard_health_heartbeat_alerts_once(
    auth_client: TestClient, app_instance, tv_headers: dict[str, str]
) -> None:
    bot = _RecordingBot()
    app_instance.state.telegram = bot

    hb1 = auth_client.post(
        "/api/tv/heartbeat",
        headers=tv_headers,
        json={
            "mode": "lock",
            "accessibility_enabled": False,
            "overlay_enabled": True,
            "usage_stats_enabled": True,
        },
    )
    assert hb1.status_code == 200
    live = auth_client.get("/api/control/live").json()
    assert live["accessibility_enabled"] is False
    assert live["overlay_enabled"] is True
    assert len(bot.sent) == 1
    assert "Trợ năng (Accessibility)" in bot.sent[0]

    # Repeated heartbeat while still broken does not spam
    auth_client.post(
        "/api/tv/heartbeat",
        headers=tv_headers,
        json={
            "mode": "lock",
            "accessibility_enabled": False,
            "overlay_enabled": True,
            "usage_stats_enabled": True,
        },
    )
    assert len(bot.sent) == 1


def test_seen_usage_reports_persist_across_restart(tmp_path: Path) -> None:
    cfg = Settings(
        db_path=tmp_path / "persist.db",
        media_dir=tmp_path / "media",
        apk_dir=tmp_path / "releases",
        initial_admin_password="test-password-123",
        initial_parent_pin="1234",
        tv_token="tv-tok-persist",
        enable_background_workers=False,
    )
    tv_hdr = {"X-TV-Token": "tv-tok-persist"}
    payload = {"report_id": "report-persist-001", "child_id": "na", "date": today_str(), "seconds": 600}

    with TestClient(create_app(cfg)) as c1:
        assert c1.post("/api/tv/usage", headers=tv_hdr, json=payload).status_code == 200

    # Simulate full server restart with fresh app instance pointing at the same DB file
    with TestClient(create_app(cfg)) as c2:
        assert c2.post("/api/tv/usage", headers=tv_hdr, json=payload).status_code == 200
        c2.post("/api/auth/login", json={"password": "test-password-123"})
        assert _profile(c2, "na")["today_used_seconds"] == 600
