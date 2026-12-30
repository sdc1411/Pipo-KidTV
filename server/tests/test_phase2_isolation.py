"""Phase 2 tests: strict multi-family data, media, TV token, rate-limit, WS isolation & route audit."""

from __future__ import annotations

from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from app.db.database import Database
from app.security import (
    hash_secret,
    require_active_family,
    require_owner,
    require_parent_or_tv,
    require_principal,
    require_super,
    require_tv,
)

PNG_1X1 = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0"
    b"\x00\x00\x03\x01\x01\x00\x18\xdd\x8d\xb0\x00\x00\x00\x00IEND\xaeB`\x82"
)

PUBLIC_API_ROUTES = frozenset(
    {
        "/api/auth/login",
        "/api/auth/logout",
        "/api/auth/status",
        "/api/auth/methods",
        "/api/auth/google/start",
        "/api/auth/google/callback",
        "/api/auth/google/activate-session",
        "/api/auth/activation/check",
        "/api/auth/activation/complete",
        "/api/tv/pair",
        "/api/tv/app-version",
        "/api/tv/app-apk-share",
    }
)

AUTH_GUARD_FUNCS = frozenset(
    {
        require_principal,
        require_owner,
        require_super,
        require_active_family,
        require_tv,
        require_parent_or_tv,
    }
)


def _seed_two_families(client: TestClient) -> dict[str, dict]:
    db: Database = client.app.state.db

    async def seed() -> None:
        ts = "2026-12-30T10:00:00+07:00"
        await db.conn.execute(
            """
            INSERT INTO families (id, name, status, max_children, max_devices, ai_monthly_quota, created_at)
            VALUES
                ('fam_a', 'Nhà A', 'active', 5, 5, 20, ?),
                ('fam_b', 'Nhà B', 'active', 5, 5, 20, ?)
            """,
            (ts, ts),
        )
        await db.conn.execute(
            """
            INSERT INTO users (id, family_id, username, display_name, role, password_hash, active, created_at)
            VALUES
                ('usr_a', 'fam_a', 'owner_a', 'Bố A', 'owner', ?, 1, ?),
                ('usr_b', 'fam_b', 'owner_b', 'Bố B', 'owner', ?, 1, ?)
            """,
            (hash_secret("pass-a-123"), ts, hash_secret("pass-b-123"), ts),
        )
        await db.conn.commit()
        await db.set_family_setting("fam_a", "parent_pin_hash", hash_secret("1111"))
        await db.set_family_setting("fam_a", "parent_pin_length", "4")
        await db.set_family_setting("fam_a", "warn1_min", "9")
        await db.set_family_setting("fam_b", "parent_pin_hash", hash_secret("2222"))
        await db.set_family_setting("fam_b", "parent_pin_length", "4")
        await db.set_family_setting("fam_b", "warn1_min", "3")

    client.portal.call(seed)

    tok_a = client.post("/api/auth/login", json={"username": "owner_a", "password": "pass-a-123"}).json()["token"]
    tok_b = client.post("/api/auth/login", json={"username": "owner_b", "password": "pass-b-123"}).json()["token"]
    client.cookies.clear()
    return {
        "a": {"token": tok_a, "headers": {"Authorization": f"Bearer {tok_a}"}},
        "b": {"token": tok_b, "headers": {"Authorization": f"Bearer {tok_b}"}},
    }


def _route_has_guard(route: APIRoute) -> bool:
    stack = list(route.dependant.dependencies)
    seen = set()
    while stack:
        dep = stack.pop()
        if id(dep) in seen:
            continue
        seen.add(id(dep))
        if dep.call in AUTH_GUARD_FUNCS:
            return True
        stack.extend(dep.dependencies)
    return False


def test_cross_family_http_isolation(client: TestClient) -> None:
    fams = _seed_two_families(client)
    ha = fams["a"]["headers"]
    hb = fams["b"]["headers"]

    # Create full resource set inside Family A
    child_a = client.post("/api/profiles", headers=ha, json={"name": "Bé A"}).json()
    cid_a = child_a["id"]
    client.post(
        "/api/profiles", headers=ha, json={"name": "Bé A2"}
    )  # allow delete checks to focus on ownership

    sched_a = client.post(
        f"/api/profiles/{cid_a}/schedules",
        headers=ha,
        json={"label": "Học A", "start_hhmm": "19:00", "end_hhmm": "20:00"},
    ).json()
    dev_a = client.post("/api/devices", headers=ha, json={"name": "TV Nhà A", "device_type": "tv"}).json()
    tv_tok_a = dev_a["device_token"]
    tv_ha = {"X-TV-Token": tv_tok_a}

    client.post(
        "/api/tv/apps/sync",
        headers=tv_ha,
        json={"apps": [{"package_name": "com.netflix.ninja", "label": "Netflix"}]},
    )

    rw_a = client.post(
        "/api/rewards/items",
        headers=ha,
        json={"title": "Kem A", "star_cost": 10, "reward_type": "physical"},
    ).json()
    client.post(
        "/api/rewards/stars/adjust",
        headers=ha,
        json={"child_id": cid_a, "delta": 50, "reason": "Thưởng A"},
    )
    rd_a = client.post(
        "/api/tv/rewards/redeem",
        headers=tv_ha,
        json={"child_id": cid_a, "reward_id": rw_a["id"]},
    ).json()
    ot_a = client.post(
        "/api/tv/overtime-request",
        headers=tv_ha,
        json={"child_id": cid_a, "requested_minutes": 10, "reason": "Xin A"},
    ).json()
    msg_a = client.post("/api/messages/send", headers=ha, json={"text": "Tin mật A"}).json()
    tpl_a = client.post("/api/messages/templates", headers=ha, json={"emoji": "🍚", "text": "Ăn cơm A"}).json()

    sub_a = client.post("/api/subjects", headers=ha, json={"name": "Môn riêng A"}).json()
    q_a = client.post(
        "/api/questions",
        headers=ha,
        json={
            "subject_id": sub_a["id"],
            "grade_group": "Lớp 4",
            "topic": "Riêng A",
            "prompt": "Câu hỏi bí mật của nhà A?",
            "options": ["1", "2", "3", "4"],
            "answer_index": 0,
            "exam_pack": "Đề riêng A",
        },
    ).json()
    ai_a = client.post(
        "/api/system/ai-connections",
        headers=ha,
        json={
            "name": "Key A",
            "provider": "gemini",
            "api_key": "AIzaSy-KEY-FOR-FAMILY-A",
            "model": "gemini-2.5-flash",
        },
    ).json()
    client.post(
        "/api/system/push/subscribe",
        headers=ha,
        json={"endpoint": "https://push.example/fam-a", "p256dh": "k", "auth": "a"},
    )
    av_a = client.post(
        f"/api/profiles/{cid_a}/avatar",
        headers=ha,
        files={"file": ("a.png", PNG_1X1, "image/png")},
    ).json()["avatar_url"]

    # Family B creates its own child & device
    child_b = client.post("/api/profiles", headers=hb, json={"name": "Bé B"}).json()
    dev_b = client.post("/api/devices", headers=hb, json={"name": "TV Nhà B", "device_type": "tv"}).json()

    # --- List endpoints must contain ZERO Family A records ---
    assert [p["id"] for p in client.get("/api/profiles", headers=hb).json()["profiles"]] == [child_b["id"]]
    assert [d["id"] for d in client.get("/api/devices", headers=hb).json()["devices"]] == [dev_b["id"]]
    assert [d["id"] for d in client.get("/api/control/live", headers=hb).json()["devices"]] == [dev_b["id"]]
    assert client.get("/api/control/live", headers=hb).json()["pending_overtime_count"] == 0
    assert client.get("/api/overtime", headers=hb).json()["requests"] == []
    assert client.get("/api/messages", headers=hb).json()["messages"] == []
    assert client.get("/api/messages/templates", headers=hb).json()["templates"] == []
    assert client.get("/api/rewards/overview", headers=hb).json()["items"] == []
    assert client.get("/api/rewards/overview", headers=hb).json()["redemptions"] == []
    assert client.get("/api/system/ai-connections", headers=hb).json()["connections"] == []
    assert client.get("/api/system/push/subscriptions", headers=hb).json()["subscriptions"] == []
    assert client.get("/api/questions/exam-packs", headers=hb).json()["exam_packs"] == []
    assert client.get("/api/system/settings", headers=hb).json()["warn1_min"] == 3
    assert client.get("/api/system/settings", headers=hb).json()["tv_device_ip"] == ""
    assert client.get("/api/system/tv-token", headers=hb).json()["tv_token"] == dev_b["device_token"]

    # Shared subjects visible; Family A custom subject/question NOT visible to B
    sub_ids_b = {s["id"] for s in client.get("/api/subjects", headers=hb).json()["subjects"]}
    assert "math" in sub_ids_b
    assert sub_a["id"] not in sub_ids_b
    qs_b = client.get("/api/questions", headers=hb, params={"search": "bí mật của nhà A"}).json()["questions"]
    assert qs_b == []

    # --- Direct ID access by Family B to Family A resources MUST return 404 ---
    checks_404 = [
        ("PATCH", f"/api/profiles/{cid_a}", {"name": "hack"}),
        ("DELETE", f"/api/profiles/{cid_a}", None),
        ("POST", f"/api/profiles/{cid_a}/schedules", {"label": "x", "start_hhmm": "08:00", "end_hhmm": "09:00"}),
        ("PATCH", f"/api/profiles/schedules/{sched_a['id']}", {"label": "hack"}),
        ("DELETE", f"/api/profiles/schedules/{sched_a['id']}", None),
        ("PUT", f"/api/profiles/{cid_a}/apps/com.netflix.ninja", {"allowed": False}),
        ("POST", f"/api/profiles/{cid_a}/redeem-stars", None),
        ("DELETE", f"/api/profiles/{cid_a}/avatar", None),
        ("PATCH", f"/api/devices/{dev_a['id']}", {"name": "hack"}),
        ("DELETE", f"/api/devices/{dev_a['id']}", None),
        ("GET", f"/api/devices/{dev_a['id']}/token", None),
        ("POST", f"/api/devices/{dev_a['id']}/rotate-token", None),
        ("POST", f"/api/devices/{dev_a['id']}/pairing-code", None),
        ("POST", "/api/control/lock", {"device_id": dev_a["id"]}),
        ("POST", "/api/control/standby", {"device_id": dev_a["id"]}),
        ("POST", "/api/control/adult-mode", {"enabled": True, "device_id": dev_a["id"]}),
        ("POST", "/api/control/add-minutes", {"child_id": cid_a, "minutes": 10}),
        ("POST", f"/api/overtime/{ot_a['id']}/decide", {"decision": "approve"}),
        ("POST", "/api/messages/send", {"text": "spam", "device_id": dev_a["id"]}),
        ("DELETE", f"/api/messages/templates/{tpl_a['id']}", None),
        ("PATCH", f"/api/rewards/items/{rw_a['id']}", {"title": "hack"}),
        ("DELETE", f"/api/rewards/items/{rw_a['id']}", None),
        ("POST", f"/api/rewards/redemptions/{rd_a['id']}/decide", {"decision": "fulfill"}),
        ("POST", "/api/rewards/stars/adjust", {"child_id": cid_a, "delta": 10}),
        ("GET", f"/api/analytics/summary?child_id={cid_a}", None),
        ("PATCH", f"/api/subjects/{sub_a['id']}", {"name": "hack"}),
        ("DELETE", f"/api/subjects/{sub_a['id']}", None),
        ("PATCH", f"/api/questions/{q_a['id']}", {"prompt": "hacked prompt"}),
        ("DELETE", f"/api/questions/{q_a['id']}", None),
        ("PATCH", "/api/questions/exam-packs/Đề riêng A", {"new_name": "hack"}),
        ("DELETE", "/api/questions/exam-packs/Đề riêng A", None),
        ("PATCH", f"/api/system/ai-connections/{ai_a['id']}", {"name": "hack"}),
        ("DELETE", f"/api/system/ai-connections/{ai_a['id']}", None),
        ("POST", "/api/system/ai-connections/test", {"connection_id": ai_a["id"]}),
        ("GET", av_a, None),
    ]
    for method, url, payload in checks_404:
        resp = client.request(method, url, headers=hb, json=payload) if payload is not None else client.request(method, url, headers=hb)
        assert resp.status_code == 404, f"Expected 404 for {method} {url}, got {resp.status_code}: {resp.text}"

    # Family A can read its own avatar
    assert client.get(av_a, headers=ha).status_code == 200
    assert client.get(av_a, headers=tv_ha).status_code == 200

    # Family B gets 403 when editing/deleting shared Pipo catalog OR accessing global backup/restore
    assert client.patch("/api/subjects/math", headers=hb, json={"name": "hack"}).status_code == 403
    assert client.delete("/api/subjects/math", headers=hb).status_code == 403
    assert client.get("/api/system/backup", headers=hb).status_code == 403
    assert client.post("/api/system/restore", headers=hb, files={"file": ("x.zip", b"abc", "application/zip")}).status_code == 403

    # Verify Family A's message & data untouched
    assert len(client.get("/api/messages", headers=ha).json()["messages"]) == 1
    assert msg_a["text"] == "Tin mật A"


def test_cross_family_tv_token_and_pin_rate_limit_isolation(client: TestClient) -> None:
    fams = _seed_two_families(client)
    ha, hb = fams["a"]["headers"], fams["b"]["headers"]

    child_a = client.post("/api/profiles", headers=ha, json={"name": "Bé A", "require_quiz_to_unlock": False}).json()
    dev_a = client.post("/api/devices", headers=ha, json={"name": "TV A", "device_type": "tv"}).json()
    tv_ha = {"X-TV-Token": dev_a["device_token"]}

    child_b = client.post("/api/profiles", headers=hb, json={"name": "Bé B", "require_quiz_to_unlock": False}).json()
    dev_b = client.post("/api/devices", headers=hb, json={"name": "TV B", "device_type": "tv"}).json()
    tv_hb = {"X-TV-Token": dev_b["device_token"]}

    rw_a = client.post("/api/rewards/items", headers=ha, json={"title": "Kem A", "star_cost": 10}).json()
    msg_a = client.post("/api/messages/send", headers=ha, json={"text": "Chào A"}).json()
    ot_a = client.post("/api/tv/overtime-request", headers=tv_ha, json={"child_id": child_a["id"], "requested_minutes": 10}).json()

    # TV B bootstrap only sees Family B's child
    boot_b = client.get("/api/tv/bootstrap", headers=tv_hb).json()
    assert [p["id"] for p in boot_b["profiles"]] == [child_b["id"]]
    assert boot_b["settings"]["warn1_min"] == 3

    # TV B cannot operate on Family A IDs
    assert client.post("/api/tv/verify-pin", headers=tv_hb, json={"pin": "1111", "child_id": child_a["id"]}).status_code == 404
    assert client.post("/api/tv/unlock-direct", headers=tv_hb, json={"child_id": child_a["id"]}).status_code == 404
    assert client.post("/api/tv/quiz/start", headers=tv_hb, json={"child_id": child_a["id"]}).status_code == 404
    assert client.post("/api/tv/quiz/complete", headers=tv_hb, json={"child_id": child_a["id"], "results": []}).status_code == 404
    assert client.post("/api/tv/redeem-stars", headers=tv_hb, json={"child_id": child_a["id"]}).status_code == 404
    assert client.get(f"/api/tv/rewards?child_id={child_a['id']}", headers=tv_hb).status_code == 404
    assert client.post("/api/tv/rewards/redeem", headers=tv_hb, json={"child_id": child_a["id"], "reward_id": rw_a["id"]}).status_code == 404
    assert client.post("/api/tv/rewards/redeem", headers=tv_hb, json={"child_id": child_b["id"], "reward_id": rw_a["id"]}).status_code == 404
    assert client.post("/api/tv/overtime-request", headers=tv_hb, json={"child_id": child_a["id"], "requested_minutes": 5}).status_code == 404
    assert client.get(f"/api/tv/overtime-request/{ot_a['id']}", headers=tv_hb).status_code == 404
    assert client.post(f"/api/tv/messages/{msg_a['id']}/ack", headers=tv_hb).status_code == 404

    # Parent PIN rate limit is strictly per family
    for _ in range(5):
        assert client.post("/api/tv/verify-pin", headers=tv_ha, json={"pin": "0000"}).json()["ok"] is False
    assert client.post("/api/tv/verify-pin", headers=tv_ha, json={"pin": "1111"}).status_code == 429
    # Family B is completely unaffected!
    assert client.post("/api/tv/verify-pin", headers=tv_hb, json={"pin": "2222"}).json()["ok"] is True


def test_realtime_websocket_isolation(client: TestClient) -> None:
    fams = _seed_two_families(client)
    ha, hb = fams["a"]["headers"], fams["b"]["headers"]

    dev_a = client.post("/api/devices", headers=ha, json={"name": "TV A", "device_type": "tv"}).json()
    dev_b = client.post("/api/devices", headers=hb, json={"name": "TV B", "device_type": "tv"}).json()

    with (
        client.websocket_connect(f"/ws/parent?token={fams['a']['token']}") as ws_pa,
        client.websocket_connect("/ws/tv", headers={"X-TV-Token": dev_a["device_token"]}) as ws_ta,
        client.websocket_connect(f"/ws/parent?token={fams['b']['token']}") as ws_pb,
        client.websocket_connect("/ws/tv", headers={"X-TV-Token": dev_b["device_token"]}) as ws_tb,
    ):
        # Drain initial connect envelopes
        ws_pa.receive_json()  # parent A initial
        ws_pa.receive_json()  # TV A connected
        ws_pb.receive_json()  # parent B initial
        ws_pb.receive_json()  # TV B connected

        # Family A locks TV and sends a message
        assert client.post("/api/control/lock", headers=ha).status_code == 200
        assert client.post("/api/messages/send", headers=ha, json={"text": "Chỉ nhà A nhận"}).status_code == 201

        assert ws_ta.receive_json()["event"] == "control_command"
        msg_ev = ws_ta.receive_json()
        assert msg_ev["event"] == "tv_message"
        assert msg_ev["payload"]["text"] == "Chỉ nhà A nhận"

        # Verify Family B's TV & Parent sockets received NO events from Family A (first reply is pong)
        ws_tb.send_json({"event": "ping"})
        assert ws_tb.receive_json()["event"] == "pong"
        ws_pb.send_json({"event": "ping"})
        assert ws_pb.receive_json()["event"] == "pong"


def test_all_api_routes_have_auth_guards(app_instance) -> None:
    unprotected: list[str] = []
    for route in app_instance.routes:
        if not isinstance(route, APIRoute):
            continue
        if not route.path.startswith("/api/"):
            continue
        if route.path in PUBLIC_API_ROUTES:
            continue
        if not _route_has_guard(route):
            unprotected.append(f"{sorted(route.methods)} {route.path}")
    assert unprotected == [], f"Unprotected /api/* routes found: {unprotected}"
