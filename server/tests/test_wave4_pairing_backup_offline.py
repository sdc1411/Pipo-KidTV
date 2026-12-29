"""Tests for Wave 4: 6-digit pairing codes, backup/restore ZIP, and offline quiz deduplication."""

from __future__ import annotations

import io
import zipfile

from fastapi.testclient import TestClient

PNG_1X1 = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0"
    b"\x00\x00\x03\x01\x01\x00\x18\xdd\x8d\xb0\x00\x00\x00\x00IEND\xaeB`\x82"
)


def test_six_digit_pairing_code_lifecycle_and_rate_limit(auth_client: TestClient) -> None:
    created = auth_client.post(
        "/api/devices",
        json={"name": "Điện thoại Bông", "device_type": "phone"},
    )
    assert created.status_code == 201
    dev_id = created.json()["id"]

    # Create 6-digit pairing code
    pcode = auth_client.post(f"/api/devices/{dev_id}/pairing-code")
    assert pcode.status_code == 200
    code = pcode.json()["code"]
    assert len(code) == 6 and code.isdigit()
    assert pcode.json()["expires_in_sec"] == 300

    # Pair device using the 6-digit code (with space formatting accepted)
    paired = auth_client.post("/api/tv/pair", json={"code": f"{code[:3]} {code[3:]}"})
    assert paired.status_code == 200
    token = paired.json()["device_token"]
    assert token

    # Paired token works immediately for bootstrap
    boot = auth_client.get("/api/tv/bootstrap", headers={"X-TV-Token": token})
    assert boot.status_code == 200

    # Reusing the same code fails (single-use)
    reuse = auth_client.post("/api/tv/pair", json={"code": code})
    assert reuse.status_code == 400

    # Expired code fails
    pcode2 = auth_client.post(f"/api/devices/{dev_id}/pairing-code")
    expired_code = pcode2.json()["code"]
    app_instance = auth_client.app

    async def expire_it() -> None:
        await app_instance.state.db.execute(
            "UPDATE device_pairing_codes SET expires_at = '2020-01-01T00:00:00'"
        )

    auth_client.portal.call(expire_it)
    assert auth_client.post("/api/tv/pair", json={"code": expired_code}).status_code == 400

    # Wrong code rate limit -> 429 after 8 failures
    for _ in range(8):
        auth_client.post("/api/tv/pair", json={"code": "000000"})
    blocked = auth_client.post("/api/tv/pair", json={"code": "000000"})
    assert blocked.status_code == 429


def test_backup_and_restore_zip_with_media(auth_client: TestClient) -> None:
    # Upload avatar & tweak a profile name
    up = auth_client.post(
        "/api/profiles/na/avatar",
        files={"file": ("na.png", PNG_1X1, "image/png")},
    )
    assert up.status_code == 200
    avatar_url = up.json()["avatar_url"]
    avatar_name = avatar_url.split("/api/media/", 1)[1]

    auth_client.post(
        "/api/rewards/stars/adjust",
        json={"child_id": "na", "delta": 40, "reason": "Trước khi backup"},
    )

    # Download backup zip
    bak = auth_client.get("/api/system/backup")
    assert bak.status_code == 200
    assert bak.headers["content-type"].startswith("application/zip")
    zip_bytes = bak.content
    with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
        names = set(zf.namelist())
        assert "pipo_kidtv.db" in names
        assert "manifest.json" in names
        assert f"question-media/{avatar_name}" in names

    # Mutate DB & delete avatar after backup
    auth_client.post(
        "/api/rewards/stars/adjust",
        json={"child_id": "na", "delta": 100, "reason": "Sau khi backup"},
    )
    auth_client.delete("/api/profiles/na/avatar")
    assert auth_client.get(avatar_url).status_code == 404

    # Invalid restore rejected cleanly
    bad = auth_client.post(
        "/api/system/restore",
        files={"file": ("bad.zip", b"not-a-zip", "application/zip")},
    )
    assert bad.status_code == 400

    # Valid restore brings back stars (40) AND avatar image
    res = auth_client.post(
        "/api/system/restore",
        files={"file": ("backup.zip", zip_bytes, "application/zip")},
    )
    assert res.status_code == 200
    assert res.json()["ok"] is True
    assert res.json()["restored_media"] >= 1

    ov = auth_client.get("/api/rewards/overview").json()
    na_stat = next(s for s in ov["star_stats"] if s["child_id"] == "na")
    assert na_stat["stars"] == 40
    assert auth_client.get(avatar_url).status_code == 200


def test_offline_quiz_submission_deduplication(
    auth_client: TestClient, tv_headers: dict[str, str]
) -> None:
    payload = {
        "child_id": "na",
        "submission_id": "offline-sub-001",
        "grant_session": False,
        "base_goal": 5,
        "results": [
            {"question_id": f"q{i}", "subject_id": "math", "topic": "Cộng", "is_correct": True}
            for i in range(5)
        ],
    }
    first = auth_client.post("/api/tv/quiz/complete", headers=tv_headers, json=payload)
    assert first.status_code == 200
    assert first.json()["stars_earned"] == 25
    assert first.json()["total_stars"] == 25

    second = auth_client.post("/api/tv/quiz/complete", headers=tv_headers, json=payload)
    assert second.status_code == 200
    assert second.json()["duplicate"] is True
    assert second.json()["stars_earned"] == 0
    assert second.json()["total_stars"] == 25


def test_apk_share_link_valid_tampered_and_expired(auth_client: TestClient) -> None:
    from app.api.analytics_system import make_apk_share_sig

    app_instance = auth_client.app
    apk_dir = app_instance.state.settings.apk_dir
    apk_dir.mkdir(parents=True, exist_ok=True)
    apk_file = apk_dir / "pipo-kidtv-tv.apk"
    apk_file.write_bytes(b"PK\x03\x04fake-apk-bytes")

    # Protected route still returns 401 without auth
    unauth_client = TestClient(app_instance)
    assert unauth_client.get("/api/tv/app-apk").status_code == 401

    # Parent creates 15-minute signed share link
    link = auth_client.post("/api/system/apk-share-link")
    assert link.status_code == 200
    url_path = link.json()["url_path"]
    assert link.json()["expires_in_sec"] == 900

    # Download works via signed link without login
    dl = unauth_client.get(url_path)
    assert dl.status_code == 200
    assert dl.content == b"PK\x03\x04fake-apk-bytes"

    # Tampered signature rejected (403)
    assert unauth_client.get("/api/tv/app-apk-share?sig=9999999999." + "a" * 32).status_code == 403

    # Expired signature rejected (403)
    expired_sig = make_apk_share_sig(app_instance.state.secret_key, ttl_sec=-10)
    assert unauth_client.get(f"/api/tv/app-apk-share?sig={expired_sig}").status_code == 403
