"""Tests for bot live-state sync, earn-bonus quiz, TV star redeem, Web Push, and OTA APK."""

from __future__ import annotations

import asyncio
import hashlib
import json
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient
from py_vapid import Vapid
from pywebpush import WebPushException

from app.integrations import web_push
from app.services import redeem_child_stars
from app.timeutil import today_str

QUIZ_OK = [{"question_id": f"q{i}", "subject_id": "math", "is_correct": True} for i in range(5)]


class _DummyHttp:
    async def post(self, url: str, json: dict) -> None:
        return None


def _profile(client: TestClient, child_id: str) -> dict:
    return next(p for p in client.get("/api/profiles").json()["profiles"] if p["id"] == child_id)


def _drain_quota(client: TestClient, tv_headers: dict[str, str], child_id: str = "na") -> None:
    r = client.post(
        "/api/tv/usage",
        headers=tv_headers,
        json={"report_id": f"drain-{child_id}", "child_id": child_id, "date": today_str(), "seconds": 86400},
    )
    assert r.status_code == 200


# --- Bot live sync ------------------------------------------------------------


def test_telegram_and_zalo_commands_sync_parent_live_state(
    auth_client: TestClient, app_instance, tv_headers: dict[str, str]
) -> None:
    tg = app_instance.state.telegram
    zalo = app_instance.state.zalo
    dummy = _DummyHttp()

    with auth_client.websocket_connect("/ws/parent") as parent_ws:
        # Initial snapshot
        assert parent_ws.receive_json()["event"] == "live_update"

        # Telegram /adult updates live state with adult_expires_at
        auth_client.portal.call(
            tg._handle_update,
            {"update_id": 1, "message": {"chat": {"id": "1"}, "text": "/adult"}},
            {"1"},
            dummy,
            "tok",
        )
        ev = parent_ws.receive_json()
        assert ev["event"] == "live_update"
        assert ev["payload"]["mode"] == "adult"
        assert ev["payload"]["adult_mode"] is True
        assert ev["payload"]["adult_expires_at"] is not None

        # Telegram /lock resets adult mode immediately
        auth_client.portal.call(
            tg._handle_update,
            {"update_id": 2, "message": {"chat": {"id": "1"}, "text": "/lock"}},
            {"1"},
            dummy,
            "tok",
        )
        ev_lock = parent_ws.receive_json()
        assert ev_lock["event"] == "live_update"
        assert ev_lock["payload"]["mode"] == "lock"
        assert ev_lock["payload"]["adult_mode"] is False
        assert ev_lock["payload"]["adult_expires_at"] is None

        # Zalo /standby sets mode=timeout
        auth_client.portal.call(
            zalo._handle_update,
            {"message": {"message_id": "z1", "chat": {"id": "2"}, "text": "/standby"}},
            {"2"},
            dummy,
            "tok",
        )
        ev_st = parent_ws.receive_json()
        assert ev_st["event"] == "live_update"
        assert ev_st["payload"]["mode"] == "timeout"

        # Zalo /them broadcasts config_updated (scope=usage) to parents
        auth_client.portal.call(
            zalo._handle_update,
            {"message": {"message_id": "z2", "chat": {"id": "2"}, "text": '/them "Bé Na" 10'}},
            {"2"},
            dummy,
            "tok",
        )
        ev_cfg = parent_ws.receive_json()
        assert ev_cfg["event"] == "config_updated"
        assert ev_cfg["payload"]["scope"] == "usage"


# --- Earn bonus by quiz -------------------------------------------------------


def test_quiz_earn_bonus_respects_flag_and_profile_setting(
    auth_client: TestClient, app_instance, tv_headers: dict[str, str]
) -> None:
    _drain_quota(auth_client, tv_headers, "na")
    auth_client.patch("/api/profiles/na", json={"star_reward_min": 12, "allow_earn_by_quiz": True})

    # earn_bonus=False keeps old contract: 0 seconds granted
    r_no = auth_client.post(
        "/api/tv/quiz/complete",
        headers=tv_headers,
        json={"child_id": "na", "results": QUIZ_OK, "earn_bonus": False},
    ).json()
    assert r_no["granted_seconds"] == 0
    assert r_no["earned_bonus_minutes"] == 0
    assert r_no["out_of_quota"] is True

    # earn_bonus=True with allow_earn_by_quiz=True grants star_reward_min
    r_yes = auth_client.post(
        "/api/tv/quiz/complete",
        headers=tv_headers,
        json={"child_id": "na", "results": QUIZ_OK, "earn_bonus": True},
    ).json()
    assert r_yes["earned_bonus_minutes"] == 12
    assert r_yes["granted_seconds"] == 12 * 60
    assert r_yes["out_of_quota"] is False
    assert _profile(auth_client, "na")["today_bonus_min"] == 12

    # When allow_earn_by_quiz=False, even earn_bonus=True grants 0
    _drain_quota(auth_client, tv_headers, "minh")
    auth_client.patch("/api/profiles/minh", json={"allow_earn_by_quiz": False})
    r_off = auth_client.post(
        "/api/tv/quiz/complete",
        headers=tv_headers,
        json={"child_id": "minh", "results": QUIZ_OK * 2, "earn_bonus": True},
    ).json()
    assert r_off["earned_bonus_minutes"] == 0
    assert r_off["granted_seconds"] == 0
    assert r_off["out_of_quota"] is True


# --- TV star redemption (atomic) ----------------------------------------------


def test_tv_redeem_stars_is_atomic_and_syncs_parent_only(
    auth_client: TestClient, app_instance, tv_headers: dict[str, str]
) -> None:
    auth_client.patch("/api/profiles/na", json={"star_reward_target": 50, "star_reward_min": 15})
    auth_client.portal.call(
        app_instance.state.db.execute, "UPDATE child_profiles SET stars = 50 WHERE id = 'na'"
    )

    async def redeem_twice() -> list:
        return await asyncio.gather(
            redeem_child_stars(app_instance.state, "na", notify_tv=False),
            redeem_child_stars(app_instance.state, "na", notify_tv=False),
            return_exceptions=True,
        )

    results = auth_client.portal.call(redeem_twice)
    assert sum(isinstance(r, dict) for r in results) == 1
    assert sum(isinstance(r, ValueError) for r in results) == 1
    assert _profile(auth_client, "na")["stars"] == 0
    assert _profile(auth_client, "na")["today_bonus_min"] == 15

    # Now top up again and hit the HTTP endpoint with TV + Parent WS connected
    auth_client.portal.call(
        app_instance.state.db.execute, "UPDATE child_profiles SET stars = 60 WHERE id = 'na'"
    )
    with (
        auth_client.websocket_connect("/ws/tv", headers=tv_headers) as tv_ws,
        auth_client.websocket_connect("/ws/parent") as parent_ws,
    ):
        assert parent_ws.receive_json()["event"] == "live_update"

        resp = auth_client.post(
            "/api/tv/redeem-stars", headers=tv_headers, json={"child_id": "na"}
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["stars_spent"] == 50
        assert data["remaining_stars"] == 10
        assert data["granted_seconds"] == 15 * 60

        events = [parent_ws.receive_json()["event"], parent_ws.receive_json()["event"]]
        assert set(events) == {"config_updated", "live_update"}

        # TV should NOT receive a redundant add_minutes event
        tv_ws.send_json({"event": "ping"})
        assert tv_ws.receive_json()["event"] == "pong"


# --- Web Push -----------------------------------------------------------------


def test_web_push_vapid_generation_delivery_and_cleanup(
    auth_client: TestClient, app_instance
) -> None:
    k1 = auth_client.get("/api/system/push/vapid-public-key")
    assert k1.status_code == 200
    assert k1.json()["supported"] is True
    k2 = auth_client.get("/api/system/push/vapid-public-key")
    assert k2.json()["public_key"] == k1.json()["public_key"]

    priv_pem = auth_client.portal.call(
        app_instance.state.db.get_setting, "vapid_private_key", ""
    )
    vapid = Vapid.from_pem(priv_pem.encode("ascii"))
    assert vapid.public_key is not None

    sub_payload = {
        "endpoint": "https://fcm.googleapis.com/fcm/send/sub-1",
        "p256dh": "test-p256dh",
        "auth": "test-auth",
        "user_agent": "pytest",
    }
    assert auth_client.post("/api/system/push/subscribe", json=sub_payload).status_code == 200
    st = auth_client.get("/api/system/settings").json()
    assert st["web_push_enabled"] is True
    assert st["web_push_supported"] is True
    assert st["web_push_subscribers"] == 1

    captured: list[dict] = []

    def fake_webpush(**kwargs):
        captured.append(kwargs)
        return SimpleNamespace(status_code=201)

    with patch.object(web_push, "webpush", side_effect=fake_webpush):
        t = auth_client.post("/api/system/push/test")
    assert t.status_code == 200
    assert t.json()["ok"] is True
    assert t.json()["sent"] == 1
    sent_data = json.loads(captured[0]["data"])
    assert sent_data["title"] == "PIPO KidTV"

    # Expired endpoint (410) is pruned automatically
    def fake_410(**_kwargs):
        raise WebPushException("gone", response=SimpleNamespace(status_code=410))

    with patch.object(web_push, "webpush", side_effect=fake_410):
        t2 = auth_client.post("/api/system/push/test")
    assert t2.status_code == 200
    assert t2.json()["ok"] is False
    assert t2.json()["removed"] == 1
    assert auth_client.get("/api/system/push/subscriptions").json()["subscriptions"] == []


# --- OTA APK update -----------------------------------------------------------


def test_ota_app_version_metadata_and_trigger_update(
    auth_client: TestClient, app_instance, tv_headers: dict[str, str]
) -> None:
    apk_path = app_instance.state.settings.apk_dir / "pipo-kidtv-tv.apk"
    apk_path.parent.mkdir(parents=True, exist_ok=True)
    if apk_path.exists():
        apk_path.unlink()

    # No APK file yet -> trigger fails cleanly
    assert auth_client.post("/api/control/trigger-update").status_code == 400
    v_empty = auth_client.get("/api/tv/app-version").json()
    assert v_empty["apk_available"] is False
    assert v_empty["apk_size_bytes"] == 0
    assert v_empty["apk_sha256"] == ""

    payload = b"fake-apk-binary-content-for-ota-test"
    apk_path.write_bytes(payload)
    expected_sha = hashlib.sha256(payload).hexdigest()

    v = auth_client.get("/api/tv/app-version").json()
    assert v["apk_available"] is True
    assert v["apk_size_bytes"] == len(payload)
    assert v["apk_sha256"] == expected_sha
    assert auth_client.get("/api/system/settings").json()["tv_apk_available"] is True

    with auth_client.websocket_connect("/ws/tv", headers=tv_headers) as tv_ws:
        trig = auth_client.post("/api/control/trigger-update")
        assert trig.status_code == 200
        assert trig.json()["delivered_tv_clients"] == 1
        ev = tv_ws.receive_json()
        assert ev["event"] == "control_command"
        assert ev["payload"] == {"command": "install_update"}
