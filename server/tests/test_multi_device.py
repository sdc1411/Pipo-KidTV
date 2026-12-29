"""Regression tests for Wave 5A multi-device architecture (multiple TVs + Android phones/tablets)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.timeutil import today_str


def test_default_device_exists_and_cannot_be_deleted(auth_client: TestClient) -> None:
    devs = auth_client.get("/api/devices").json()["devices"]
    assert len(devs) == 1
    assert devs[0]["id"] == "dev_default"
    assert devs[0]["is_default"] is True
    assert devs[0]["device_type"] == "tv"

    assert auth_client.delete("/api/devices/dev_default").status_code == 400


def test_multi_device_crud_targeted_commands_and_shared_quota(
    auth_client: TestClient, app_instance, tv_headers: dict[str, str]
) -> None:
    # Create an Android phone device
    created = auth_client.post(
        "/api/devices",
        json={"name": "Điện thoại Bé Na", "device_type": "phone", "ip_address": "192.168.1.72"},
    )
    assert created.status_code == 201, created.text
    phone = created.json()
    phone_id = phone["id"]
    phone_token = phone["device_token"]
    assert phone["device_type"] == "phone"
    assert len(phone_token) >= 20
    phone_headers = {"X-TV-Token": phone_token}

    # List does not leak raw token
    listed = auth_client.get("/api/devices").json()["devices"]
    assert len(listed) == 2
    assert "device_token" not in listed[1]
    assert "token_hash" not in listed[1]
    assert "token_enc" not in listed[1]

    # Token retrieval endpoint works
    tok_resp = auth_client.get(f"/api/devices/{phone_id}/token")
    assert tok_resp.status_code == 200
    assert tok_resp.json()["device_token"] == phone_token

    # Update device metadata
    upd = auth_client.patch(f"/api/devices/{phone_id}", json={"name": "Máy Bé Na"})
    assert upd.status_code == 200
    assert upd.json()["name"] == "Máy Bé Na"

    # Both TV and phone connect simultaneously over WebSocket
    with (
        auth_client.websocket_connect("/ws/tv", headers=tv_headers) as tv_ws,
        auth_client.websocket_connect("/ws/tv", headers=phone_headers) as phone_ws,
    ):
        live = auth_client.get("/api/control/live").json()
        assert live["online_devices_count"] == 2
        assert len(live["devices"]) == 2

        # Targeted lock goes to phone only
        assert auth_client.post("/api/control/lock", json={"device_id": phone_id}).status_code == 200
        ev_phone = phone_ws.receive_json()
        assert ev_phone["event"] == "control_command"
        assert ev_phone["payload"]["command"] == "lock"

        # TV should only answer ping, not receive the phone's lock command
        tv_ws.send_json({"event": "ping"})
        assert tv_ws.receive_json()["event"] == "pong"

        # Targeted message goes to phone only
        msg_resp = auth_client.post(
            "/api/messages/send",
            json={"text": "Cất điện thoại đi ngủ!", "display_type": "banner", "device_id": phone_id},
        )
        assert msg_resp.status_code == 201
        assert msg_resp.json()["device_id"] == phone_id
        assert phone_ws.receive_json()["event"] == "tv_message"
        tv_ws.send_json({"event": "ping"})
        assert tv_ws.receive_json()["event"] == "pong"

        # Broadcast message (no device_id) reaches BOTH devices
        bc_resp = auth_client.post(
            "/api/messages/send",
            json={"text": "Xuống ăn cơm cả nhà ơi!", "display_type": "banner"},
        )
        assert bc_resp.status_code == 201
        assert tv_ws.receive_json()["event"] == "tv_message"
        assert phone_ws.receive_json()["event"] == "tv_message"

    # Shared daily quota across TV + phone for Bé Na
    today = today_str()
    assert (
        auth_client.post(
            "/api/tv/usage",
            headers=tv_headers,
            json={"report_id": "tv-watch-1", "child_id": "na", "date": today, "seconds": 600},
        ).status_code
        == 200
    )
    assert (
        auth_client.post(
            "/api/tv/usage",
            headers=phone_headers,
            json={"report_id": "phone-watch-1", "child_id": "na", "date": today, "seconds": 900},
        ).status_code
        == 200
    )
    na = next(p for p in auth_client.get("/api/profiles").json()["profiles"] if p["id"] == "na")
    assert na["today_used_seconds"] == 1500

    # Phone overtime request carries device_name & phone can access protected media/APK
    ot = auth_client.post(
        "/api/tv/overtime-request",
        headers=phone_headers,
        json={"child_id": "na", "requested_minutes": 10, "reason": "Học tiếng Anh"},
    )
    assert ot.status_code == 201
    assert ot.json()["device_id"] == phone_id
    assert ot.json()["device_name"] == "Máy Bé Na"
    ot_list = auth_client.get("/api/overtime?status=pending").json()["requests"]
    assert ot_list[0]["device_name"] == "Máy Bé Na"

    media_file = app_instance.state.settings.media_dir / "phone_img.png"
    media_file.parent.mkdir(parents=True, exist_ok=True)
    media_file.write_bytes(b"\x89PNG\r\n\x1a\n")
    assert auth_client.get("/api/media/phone_img.png", headers=phone_headers).status_code == 200

    # Delete phone revokes its token immediately
    assert auth_client.delete(f"/api/devices/{phone_id}").status_code == 200
    assert auth_client.get("/api/tv/bootstrap", headers=phone_headers).status_code == 401
    with pytest.raises(WebSocketDisconnect), auth_client.websocket_connect("/ws/tv", headers=phone_headers):
        pass
