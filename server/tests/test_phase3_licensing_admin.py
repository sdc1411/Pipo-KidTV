"""Phase 3 tests: activation codes, quotas, soft license mode, and Super Admin APIs."""

from __future__ import annotations

import asyncio
from datetime import timedelta

from fastapi.testclient import TestClient

from app.timeutil import now_local


def test_admin_codes_public_activation_and_revocation(auth_client: TestClient) -> None:
    # Set public base URL
    plat = auth_client.patch(
        "/api/admin/platform",
        json={"public_base_url": "https://kidtv.pipotools.io.vn/"},
    )
    assert plat.status_code == 200
    assert plat.json()["public_base_url"] == "https://kidtv.pipotools.io.vn"

    # Batch-create 2 activation codes
    res = auth_client.post(
        "/api/admin/activation-codes",
        json={
            "note": "Nhà bạn thân",
            "count": 2,
            "max_children": 1,
            "max_devices": 1,
            "ai_monthly_quota": 5,
            "duration_days": 365,
        },
    )
    assert res.status_code == 201
    codes = res.json()["codes"]
    assert len(codes) == 2
    code1, code2 = codes[0], codes[1]
    assert code1["code"].startswith("PIPO-")
    assert code1["invite_url"] == f"https://kidtv.pipotools.io.vn/?invite={code1['code']}"

    # Revoke code2 -> cannot be activated
    rev = auth_client.post(f"/api/admin/activation-codes/{code2['id']}/revoke")
    assert rev.status_code == 200
    assert auth_client.post("/api/auth/activation/check", json={"code": code2["code"]}).status_code == 400

    # Check code1 (valid, case-insensitive)
    chk = auth_client.post("/api/auth/activation/check", json={"code": code1["code"].lower()})
    assert chk.status_code == 200
    assert chk.json()["limits"] == {"max_children": 1, "max_devices": 1, "ai_monthly_quota": 5}
    assert chk.json()["estimated_expires_at"] is not None

    # Complete activation with a separate clean client (without shutting down shared app lifespan)
    anon = TestClient(auth_client.app)
    done = anon.post(
        "/api/auth/activation/complete",
        json={
            "code": code1["code"],
            "family_name": "Nhà anh Minh",
            "display_name": "Bố Minh",
            "username": "bo.minh",
            "password": "minh-password-1",
            "parent_pin": "2580",
        },
    )
    assert done.status_code == 201, done.text
    body = done.json()
    assert body["user"]["role"] == "owner"
    assert body["family"]["name"] == "Nhà anh Minh"
    tok_minh = body["token"]
    h_minh = {"Authorization": f"Bearer {tok_minh}"}
    anon.cookies.clear()

    # Non-super gets 403 on /api/admin/*
    assert anon.get("/api/admin/stats", headers=h_minh).status_code == 403
    assert anon.get("/api/admin/families", headers=h_minh).status_code == 403
    assert anon.get("/api/admin/activation-codes", headers=h_minh).status_code == 403

    # Defaults were seeded cleanly for the new family
    assert len(anon.get("/api/messages/templates", headers=h_minh).json()["templates"]) >= 4
    assert len(anon.get("/api/rewards/overview", headers=h_minh).json()["items"]) >= 4
    assert len(anon.get("/api/control/apps", headers=h_minh).json()["apps"]) >= 4

    # Code cannot be reused
    assert anon.post("/api/auth/activation/check", json={"code": code1["code"]}).status_code == 400

    # Admin sees code1 marked used by Nhà anh Minh
    listed = auth_client.get("/api/admin/activation-codes").json()["codes"]
    c1_row = next(c for c in listed if c["id"] == code1["id"])
    assert c1_row["status"] == "used"
    assert c1_row["used_family_name"] == "Nhà anh Minh"


def test_quotas_public_url_and_soft_license_mode(auth_client: TestClient) -> None:
    # Configure public URL so pairing codes return it
    auth_client.patch("/api/admin/platform", json={"public_base_url": "https://kidtv.pipotools.io.vn"})

    # Super Admin pre-provisions a family with strict limits (1 child, 1 device)
    prov = auth_client.post(
        "/api/admin/families",
        json={
            "name": "Nhà chị Hương",
            "owner_username": "me.huong",
            "owner_display_name": "Mẹ Hương",
            "parent_pin": "5555",
            "max_children": 1,
            "max_devices": 1,
            "ai_monthly_quota": 5,
            "expires_at": (now_local("Asia/Ho_Chi_Minh") + timedelta(days=5)).strftime("%Y-%m-%d"),
        },
    )
    assert prov.status_code == 201, prov.text
    fam_id = prov.json()["id"]
    temp_pw = prov.json()["temp_password"]
    assert temp_pw.startswith("Pipo@")
    assert prov.json()["expiring_soon"] is True

    fc = TestClient(auth_client.app)
    tok = fc.post("/api/auth/login", json={"username": "me.huong", "password": temp_pw}).json()["token"]
    hf = {"Authorization": f"Bearer {tok}"}
    fc.cookies.clear()

    # Quota: 1st child succeeds, 2nd returns 409
    assert fc.post("/api/profiles", headers=hf, json={"name": "Bé 1"}).status_code == 201
    r_kid2 = fc.post("/api/profiles", headers=hf, json={"name": "Bé 2"})
    assert r_kid2.status_code == 409

    # Quota: 1st device succeeds, 2nd returns 409
    dev1 = fc.post("/api/devices", headers=hf, json={"name": "TV Hương", "device_type": "tv"})
    assert dev1.status_code == 201
    tv_h = {"X-TV-Token": dev1.json()["device_token"]}
    assert fc.post("/api/devices", headers=hf, json={"name": "Phone Hương", "device_type": "phone"}).status_code == 409

    # Pairing code returns public_base_url
    pc = fc.post(f"/api/devices/{dev1.json()['id']}/pairing-code", headers=hf)
    assert pc.status_code == 200
    assert pc.json()["server_url"] == "https://kidtv.pipotools.io.vn"

    # Active license on TV bootstrap
    boot_ok = fc.get("/api/tv/bootstrap", headers=tv_h).json()
    assert boot_ok["license"]["status"] == "active"

    # Super Admin suspends the family -> reads work, writes return 403, TV gets soft license notice
    susp = auth_client.post(f"/api/admin/families/{fam_id}/suspend")
    assert susp.status_code == 200
    assert susp.json()["effective_status"] == "suspended"

    assert fc.get("/api/profiles", headers=hf).status_code == 200
    assert fc.get("/api/auth/me", headers=hf).json()["family"]["status"] == "suspended"
    assert fc.post("/api/control/lock", headers=hf).status_code == 403
    assert fc.post("/api/messages/send", headers=hf, json={"text": "test"}).status_code == 403

    boot_susp = fc.get("/api/tv/bootstrap", headers=tv_h).json()
    assert boot_susp["license"]["status"] == "suspended"
    assert boot_susp["license"]["can_unlock_with_pin"] is True
    assert boot_susp["license"]["message"] != ""

    hb_susp = fc.post("/api/tv/heartbeat", headers=tv_h, json={"mode": "lock"}).json()
    assert hb_susp["license"]["status"] == "suspended"

    # Resume with past expiry -> effective status becomes expired; then extend -> active
    auth_client.post(f"/api/admin/families/{fam_id}/resume", json={"expires_at": "2020-01-01"})
    auth_client.patch(f"/api/admin/families/{fam_id}", json={"max_children": 2})
    assert fc.get("/api/auth/me", headers=hf).json()["family"]["status"] == "expired"
    assert fc.post("/api/profiles", headers=hf, json={"name": "Bé 2"}).status_code == 403

    resumed = auth_client.post(
        f"/api/admin/families/{fam_id}/resume",
        json={"expires_at": "2028-01-01"},
    )
    assert resumed.status_code == 200
    assert resumed.json()["effective_status"] == "active"
    assert fc.post("/api/profiles", headers=hf, json={"name": "Bé 2"}).status_code == 201

    # Reset owner password invalidates old token & new temp password works
    rst = auth_client.post(f"/api/admin/families/{fam_id}/reset-owner-password")
    assert rst.status_code == 200
    new_pw = rst.json()["temp_password"]
    assert fc.get("/api/auth/me", headers=hf).status_code == 401
    assert fc.post("/api/auth/login", json={"username": "me.huong", "password": new_pw}).status_code == 200

    # Stats endpoint & delete protections
    stats = auth_client.get("/api/admin/stats").json()
    assert stats["families"]["total"] >= 2
    assert auth_client.delete("/api/admin/families/fam_owner").status_code == 400
    assert auth_client.post("/api/admin/families/fam_owner/suspend").status_code == 400
    assert auth_client.delete(f"/api/admin/families/{fam_id}").status_code == 200
    assert all(f["id"] != fam_id for f in auth_client.get("/api/admin/families").json()["families"])


def test_concurrent_activation_race_and_rate_limit(auth_client: TestClient) -> None:
    code = auth_client.post(
        "/api/admin/activation-codes",
        json={"note": "Race test", "count": 1, "duration_days": 30},
    ).json()["codes"][0]["code"]

    # Check atomic claim via two concurrent coroutines directly inside app loop
    import httpx

    async def race() -> list[int]:
        transport = httpx.ASGITransport(app=auth_client.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as ac:
            r1, r2 = await asyncio.gather(
                ac.post(
                    "/api/auth/activation/complete",
                    json={
                        "code": code,
                        "family_name": "Nhà 1",
                        "display_name": "Bố 1",
                        "username": "race_user_1",
                        "password": "password123",
                    },
                ),
                ac.post(
                    "/api/auth/activation/complete",
                    json={
                        "code": code,
                        "family_name": "Nhà 2",
                        "display_name": "Bố 2",
                        "username": "race_user_2",
                        "password": "password123",
                    },
                ),
            )
            return sorted([r1.status_code, r2.status_code])

    codes = auth_client.portal.call(race)
    assert codes == [201, 400]

    # Rate limit on bad activation codes
    anon = TestClient(auth_client.app)
    for _ in range(10):
        assert anon.post("/api/auth/activation/check", json={"code": "PIPO-BAD0-0000"}).status_code == 400
    assert anon.post("/api/auth/activation/check", json={"code": "PIPO-BAD0-0000"}).status_code == 429
