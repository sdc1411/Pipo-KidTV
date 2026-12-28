from __future__ import annotations

from fastapi.testclient import TestClient


def test_overtime_custom_minutes_and_ws_realtime(auth_client: TestClient, tv_headers: dict[str, str]) -> None:
    with auth_client.websocket_connect(f"/ws/tv?token={tv_headers['X-TV-Token']}") as tv_ws:
        # 1. Child requests custom 17 minutes (not just 10/15/30)
        req_resp = auth_client.post(
            "/api/tv/overtime-request",
            headers=tv_headers,
            json={"child_id": "na", "requested_minutes": 17, "reason": "Xem nốt tập khoa học"},
        )
        assert req_resp.status_code == 201
        req_id = req_resp.json()["id"]
        assert req_resp.json()["requested_minutes"] == 17

        # 2. Parent approves custom 5 minutes instead of 17 minutes
        decide = auth_client.post(
            f"/api/overtime/{req_id}/decide",
            json={"decision": "approve", "approved_minutes": 5},
        )
        assert decide.status_code == 200
        assert decide.json()["status"] == "approved"
        assert decide.json()["approved_minutes"] == 5

        # TV WebSocket receives add_minutes control command + overtime_decided event
        ev1 = tv_ws.receive_json()
        ev2 = tv_ws.receive_json()
        events = {ev1["event"]: ev1["payload"], ev2["event"]: ev2["payload"]}
        assert events["control_command"]["command"] == "add_minutes"
        assert events["control_command"]["minutes"] == 5
        assert events["overtime_decided"]["approved_minutes"] == 5
        assert events["overtime_decided"]["requested_minutes"] == 17

        # 3. Parent sends a popup message -> TV receives it -> TV ACKs
        msg_resp = auth_client.post(
            "/api/messages/send",
            json={"text": "Tắt TV xuống ăn cơm!", "display_type": "popup", "tts": True},
        )
        assert msg_resp.status_code == 201
        msg_id = msg_resp.json()["id"]

        ev_msg = tv_ws.receive_json()
        assert ev_msg["event"] == "tv_message"
        assert ev_msg["payload"]["id"] == msg_id
        assert ev_msg["payload"]["display_type"] == "popup"

        ack_resp = auth_client.post(f"/api/tv/messages/{msg_id}/ack", headers=tv_headers)
        assert ack_resp.status_code == 200
        assert ack_resp.json()["status"] == "acked"

        # Verify message history shows acked
        history = auth_client.get("/api/messages").json()["messages"]
        assert history[0]["status"] == "acked"

        # 4. Parent locks TV via control API
        lock_resp = auth_client.post("/api/control/lock")
        assert lock_resp.status_code == 200
        ev_lock = tv_ws.receive_json()
        assert ev_lock["event"] == "control_command"
        assert ev_lock["payload"]["command"] == "lock"


def test_overtime_deny_and_daily_cap(auth_client: TestClient, tv_headers: dict[str, str]) -> None:
    # Anh Minh has default max_overtime_per_day = 1
    r1 = auth_client.post(
        "/api/tv/overtime-request",
        headers=tv_headers,
        json={"child_id": "minh", "requested_minutes": 10, "reason": "Xem thêm"},
    )
    assert r1.status_code == 201
    rid = r1.json()["id"]

    # Second request exceeds cap
    r2 = auth_client.post(
        "/api/tv/overtime-request",
        headers=tv_headers,
        json={"child_id": "minh", "requested_minutes": 10, "reason": "Xin tiếp"},
    )
    assert r2.status_code == 400

    # Deny first request
    d = auth_client.post(f"/api/overtime/{rid}/decide", json={"decision": "deny"})
    assert d.status_code == 200
    assert d.json()["status"] == "denied"
    assert d.json()["approved_minutes"] == 0


def test_message_templates_crud_and_heartbeat(auth_client: TestClient, tv_headers: dict[str, str]) -> None:
    tpls = auth_client.get("/api/messages/templates").json()["templates"]
    assert len(tpls) == 4
    created = auth_client.post("/api/messages/templates", json={"emoji": "🦷", "text": "Đánh răng đi ngủ!"})
    assert created.status_code == 201
    assert auth_client.delete(f"/api/messages/templates/{created.json()['id']}").status_code == 200

    hb = auth_client.post(
        "/api/tv/heartbeat",
        headers=tv_headers,
        json={
            "mode": "watch",
            "active_child_id": "na",
            "active_app_package": "com.google.android.youtube.tv",
            "active_app_label": "YouTube",
            "used_delta_sec": 60,
            "session_remaining_sec": 1740,
            "apk_version": "1.0.0",
        },
    )
    assert hb.status_code == 200
    assert hb.json()["remaining_daily_sec"] >= 0
    live = auth_client.get("/api/control/live").json()
    assert live["active_app_label"] == "YouTube"
    assert live["active_child_id"] == "na"
