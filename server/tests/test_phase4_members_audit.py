"""Phase 4 tests: family members CRUD, owner/member RBAC guards, actor attribution & audit log."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.db.database import Database
from app.security import hash_secret


def _seed_families(client: TestClient) -> dict[str, dict]:
    db: Database = client.app.state.db

    async def seed() -> None:
        ts = "2026-12-30T10:00:00+07:00"
        await db.conn.execute(
            """
            INSERT INTO families (id, name, status, max_children, max_devices, ai_monthly_quota, expires_at, created_at)
            VALUES
                ('fam_a', 'Nhà anh Minh', 'active', 3, 3, 10, '2027-12-30', ?),
                ('fam_b', 'Nhà chị Hoa', 'active', 3, 3, 10, '2027-12-30', ?)
            """,
            (ts, ts),
        )
        await db.conn.execute(
            """
            INSERT INTO users (id, family_id, username, display_name, avatar_emoji, role, password_hash, active, created_at)
            VALUES
                ('usr_minh', 'fam_a', 'bo.minh', 'Bố Minh', '👨', 'owner', ?, 1, ?),
                ('usr_hoa', 'fam_b', 'me.hoa', 'Mẹ Hoa', '👩', 'owner', ?, 1, ?)
            """,
            (hash_secret("pass-minh-123"), ts, hash_secret("pass-hoa-123"), ts),
        )
        await db.conn.commit()
        await db.set_family_setting("fam_a", "parent_pin_hash", hash_secret("1234"))
        await db.set_family_setting("fam_a", "parent_pin_length", "4")
        await db.set_family_setting("fam_b", "parent_pin_hash", hash_secret("5678"))
        await db.set_family_setting("fam_b", "parent_pin_length", "4")

    client.portal.call(seed)

    tok_minh = client.post(
        "/api/auth/login", json={"username": "bo.minh", "password": "pass-minh-123"}
    ).json()["token"]
    tok_hoa = client.post(
        "/api/auth/login", json={"username": "me.hoa", "password": "pass-hoa-123"}
    ).json()["token"]
    client.cookies.clear()
    return {
        "minh": {"token": tok_minh, "headers": {"Authorization": f"Bearer {tok_minh}"}},
        "hoa": {"token": tok_hoa, "headers": {"Authorization": f"Bearer {tok_hoa}"}},
    }


def _login(client: TestClient, username: str, password: str) -> dict[str, str]:
    resp = client.post("/api/auth/login", json={"username": username, "password": password})
    assert resp.status_code == 200, resp.text
    client.cookies.clear()
    return {"Authorization": f"Bearer {resp.json()['token']}"}


def test_member_crud_reset_suspend_and_cross_family_isolation(client: TestClient) -> None:
    fams = _seed_families(client)
    h_minh = fams["minh"]["headers"]
    h_hoa = fams["hoa"]["headers"]

    # Owner creates member without explicit password -> auto-generated temp_password
    created = client.post(
        "/api/family/members",
        headers=h_minh,
        json={
            "username": "me.lan",
            "display_name": "Mẹ Lan",
            "avatar_emoji": "👩",
        },
    )
    assert created.status_code == 201, created.text
    lan = created.json()
    assert lan["role"] == "member"
    assert lan["active"] is True
    assert lan["temp_password"]
    lan_id = lan["id"]

    # Global username uniqueness (case-insensitive)
    dup = client.post(
        "/api/family/members",
        headers=h_hoa,
        json={"username": "ME.LAN", "display_name": "Lan Khác"},
    )
    assert dup.status_code == 409

    # Member logs in with temp password
    h_lan = _login(client, "me.lan", lan["temp_password"])
    assert client.get("/api/family/members", headers=h_lan).status_code == 200

    # Cross-family owner cannot view/patch/reset/delete Family A member
    assert client.patch(f"/api/family/members/{lan_id}", headers=h_hoa, json={"display_name": "hack"}).status_code == 404
    assert client.post(f"/api/family/members/{lan_id}/reset-password", headers=h_hoa).status_code == 404
    assert client.delete(f"/api/family/members/{lan_id}", headers=h_hoa).status_code == 404

    # Owner cannot suspend or delete self/owner
    assert client.patch("/api/family/members/usr_minh", headers=h_minh, json={"active": False}).status_code == 400
    assert client.delete("/api/family/members/usr_minh", headers=h_minh).status_code == 400

    # Reset member password invalidates old token immediately
    reset = client.post(f"/api/family/members/{lan_id}/reset-password", headers=h_minh)
    assert reset.status_code == 200, reset.text
    new_pw = reset.json()["temp_password"]
    assert client.get("/api/family/members", headers=h_lan).status_code == 401
    h_lan = _login(client, "me.lan", new_pw)
    assert client.get("/api/family/members", headers=h_lan).status_code == 200

    # Suspend member -> login fails & existing token rejected
    sus = client.patch(f"/api/family/members/{lan_id}", headers=h_minh, json={"active": False})
    assert sus.status_code == 200 and sus.json()["active"] is False
    assert client.get("/api/family/members", headers=h_lan).status_code == 401
    assert client.post("/api/auth/login", json={"username": "me.lan", "password": new_pw}).status_code == 403

    # Resume member -> login succeeds again
    res = client.patch(f"/api/family/members/{lan_id}", headers=h_minh, json={"active": True})
    assert res.status_code == 200 and res.json()["active"] is True
    h_lan = _login(client, "me.lan", new_pw)
    assert client.get("/api/family/summary", headers=h_lan).json()["usage"]["members"] == 2

    # Delete member
    assert client.delete(f"/api/family/members/{lan_id}", headers=h_minh).status_code == 200
    assert client.get("/api/family/members", headers=h_lan).status_code == 401
    remaining = client.get("/api/family/members", headers=h_minh).json()["members"]
    assert [m["id"] for m in remaining] == ["usr_minh"]


def test_member_role_permissions_and_owner_only_guards(client: TestClient) -> None:
    fams = _seed_families(client)
    h_minh = fams["minh"]["headers"]

    lan = client.post(
        "/api/family/members",
        headers=h_minh,
        json={"username": "me.lan", "display_name": "Mẹ Lan", "avatar_emoji": "👩", "password": "lan-password-1"},
    ).json()
    h_lan = _login(client, "me.lan", "lan-password-1")

    # Owner-only endpoints must reject member with 403
    forbidden_calls = [
        ("POST", "/api/family/members", {"username": "ba.ngoai", "display_name": "Bà Ngoại"}),
        ("PATCH", f"/api/family/members/{lan['id']}", {"display_name": "Self Edit"}),
        ("POST", f"/api/family/members/{lan['id']}/reset-password", {}),
        ("DELETE", f"/api/family/members/{lan['id']}", None),
        ("PATCH", "/api/system/settings", {"warn1_min": 7}),
        (
            "POST",
            "/api/system/ai-connections",
            {
                "name": "Key Lan",
                "provider": "gemini",
                "api_key": "AIzaSy-MEMBER-BLOCKED",
                "model": "gemini-2.5-flash",
            },
        ),
        ("POST", "/api/system/ai-connections/test", {"provider": "gemini", "api_key": "AIzaSy-TEST"}),
        ("POST", "/api/system/telegram/test", {"token": "123:abc", "chat_ids": "1"}),
        ("POST", "/api/system/zalo/test", {"token": "zalo-tok", "chat_ids": "1"}),
        ("POST", "/api/system/zalo/discover-chats", {"token": "zalo-tok"}),
    ]
    for method, url, payload in forbidden_calls:
        resp = client.request(method, url, headers=h_lan, json=payload) if payload is not None else client.request(method, url, headers=h_lan)
        assert resp.status_code == 403, f"Expected 403 for {method} {url}, got {resp.status_code}: {resp.text}"

    # Read endpoints & family summary stay accessible to member
    summary = client.get("/api/family/summary", headers=h_lan)
    assert summary.status_code == 200
    assert summary.json()["permissions"]["manage_members"] is False
    assert summary.json()["permissions"]["manage_family_settings"] is False
    assert summary.json()["permissions"]["operate_daily"] is True
    assert client.get("/api/family/audit", headers=h_lan).status_code == 200
    assert client.get("/api/system/settings", headers=h_lan).status_code == 200
    assert client.get("/api/system/ai-connections", headers=h_lan).status_code == 200


def test_actor_attribution_and_audit_filtering(client: TestClient) -> None:
    fams = _seed_families(client)
    h_minh = fams["minh"]["headers"]

    # Create child & device as Bố Minh
    child = client.post("/api/profiles", headers=h_minh, json={"name": "Bé Bông"}).json()
    cid = child["id"]
    dev = client.post("/api/devices", headers=h_minh, json={"name": "TV Phòng khách", "device_type": "tv"}).json()
    tv_h = {"X-TV-Token": dev["device_token"]}

    # Add Mẹ Lan
    lan = client.post(
        "/api/family/members",
        headers=h_minh,
        json={"username": "me.lan", "display_name": "Mẹ Lan", "avatar_emoji": "👩", "password": "lan-password-1"},
    ).json()
    h_lan = _login(client, "me.lan", "lan-password-1")

    # Mẹ Lan creates a reward item -> created_by_name recorded
    rw = client.post(
        "/api/rewards/items",
        headers=h_lan,
        json={"title": "1 cây kem", "icon": "🍦", "star_cost": 40, "reward_type": "physical"},
    ).json()
    assert rw["created_by"] == lan["id"]
    assert rw["created_by_name"] == "👩 Mẹ Lan"

    # Mẹ Lan awards stars -> actor_name recorded
    adj = client.post(
        "/api/rewards/stars/adjust",
        headers=h_lan,
        json={"child_id": cid, "delta": 50, "reason": "Tự giác học bài"},
    ).json()
    assert adj["actor_name"] == "👩 Mẹ Lan"

    # Child redeems reward, Mẹ Lan rejects -> refunded with actor_name
    rd = client.post(
        "/api/tv/rewards/redeem",
        headers=tv_h,
        json={"child_id": cid, "reward_id": rw["id"]},
    ).json()
    decided_rd = client.post(
        f"/api/rewards/redemptions/{rd['id']}/decide",
        headers=h_lan,
        json={"decision": "reject"},
    ).json()
    assert decided_rd["decided_by"] == lan["id"]
    assert decided_rd["decided_by_name"] == "👩 Mẹ Lan"
    assert decided_rd["refunded_stars"] == 40

    ov = client.get("/api/rewards/overview", headers=h_minh).json()
    assert ov["items"][0]["created_by_name"] == "👩 Mẹ Lan"
    assert ov["redemptions"][0]["decided_by_name"] == "👩 Mẹ Lan"
    refund_tx = next(t for t in ov["transactions"] if t["source"] == "refund")
    assert refund_tx["actor_name"] == "👩 Mẹ Lan"
    manual_tx = next(t for t in ov["transactions"] if t["source"] == "manual")
    assert manual_tx["actor_name"] == "👩 Mẹ Lan"

    # Child asks overtime, Bố Minh approves -> decided_by_name recorded
    ot = client.post(
        "/api/tv/overtime-request",
        headers=tv_h,
        json={"child_id": cid, "requested_minutes": 15, "reason": "Xem nốt tập"},
    ).json()
    decided_ot = client.post(
        f"/api/overtime/{ot['id']}/decide",
        headers=h_minh,
        json={"decision": "approve", "approved_minutes": 10},
    ).json()
    assert decided_ot["decided_by"] == "usr_minh"
    assert decided_ot["decided_by_name"] == "👨 Bố Minh"

    # Mẹ Lan sends TV message without sender -> defaults to "👩 Mẹ Lan"
    msg = client.post(
        "/api/messages/send",
        headers=h_lan,
        json={"text": "Xuống ăn cơm con ơi!"},
    ).json()
    assert msg["sender"] == "👩 Mẹ Lan"

    # Default "Bố Mẹ" string also resolves to the logged-in user label
    msg2 = client.post(
        "/api/messages/send",
        headers=h_lan,
        json={"text": "Đi tắm thôi!", "sender": "Bố Mẹ"},
    ).json()
    assert msg2["sender"] == "👩 Mẹ Lan"

    # Audit log filtering by actor & category
    aud_all = client.get("/api/family/audit", headers=h_minh).json()
    assert len(aud_all["actors"]) == 2
    assert any(i["actor_name"] == "👩 Mẹ Lan" and i["category"] == "reward" for i in aud_all["items"])
    assert any(i["actor_name"] == "👨 Bố Minh" and i["category"] == "overtime" for i in aud_all["items"])

    aud_lan_msg = client.get(
        "/api/family/audit",
        headers=h_minh,
        params={"actor_user_id": lan["id"], "category": "message"},
    ).json()
    assert len(aud_lan_msg["items"]) == 2
    assert all(i["actor_user_id"] == lan["id"] and i["category"] == "message" for i in aud_lan_msg["items"])

    aud_other_fam = client.get("/api/family/audit", headers=fams["hoa"]["headers"]).json()
    assert aud_other_fam["items"] == []
