from __future__ import annotations

from unittest.mock import AsyncMock, patch
from urllib.parse import parse_qs, urlparse


def _configure_google(client, *, disable_password: bool = True) -> dict:
    resp = client.patch(
        "/api/admin/platform",
        json={
            "public_base_url": "https://kidtv.pipotools.io.vn",
            "google_client_id": "test-client-id.apps.googleusercontent.com",
            "google_client_secret": "GOCSPX-test-secret",
            "password_login_enabled": not disable_password,
        },
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_super_admin_email_bound_by_migration(auth_client) -> None:
    me = auth_client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["user"]["email"] == "diepmai.tech@gmail.com"

    platform = auth_client.get("/api/admin/platform")
    assert platform.status_code == 200
    assert platform.json()["super_admin_email"] == "diepmai.tech@gmail.com"
    assert platform.json()["google_enabled"] is False
    assert platform.json()["password_login_enabled"] is True


def test_lockout_safety_guard_blocks_disabling_password_without_google(auth_client) -> None:
    resp = auth_client.patch(
        "/api/admin/platform",
        json={"password_login_enabled": False},
    )
    assert resp.status_code == 400


def test_google_only_blocks_password_login_and_allows_google_login(auth_client) -> None:
    pl = _configure_google(auth_client, disable_password=True)
    assert pl["google_enabled"] is True
    assert pl["password_login_enabled"] is False
    assert pl["google_client_secret_set"] is True
    assert pl["google_redirect_uri"] == "https://kidtv.pipotools.io.vn/api/auth/google/callback"

    methods = auth_client.get("/api/auth/methods")
    assert methods.status_code == 200
    assert methods.json() == {"google_enabled": True, "password_enabled": False}

    # Password login must be rejected while in Google-only mode
    auth_client.post("/api/auth/logout")
    pw_resp = auth_client.post(
        "/api/auth/login",
        json={"username": "admin", "password": "test-password-123"},
    )
    assert pw_resp.status_code == 403

    # Google start redirects to accounts.google.com with state cookie
    start_resp = auth_client.get(
        "/api/auth/google/start?intent=login",
        follow_redirects=False,
    )
    assert start_resp.status_code == 302
    loc = urlparse(start_resp.headers["location"])
    assert loc.hostname == "accounts.google.com"
    assert parse_qs(loc.query)["state"][0]

    # Bad state rejected
    bad_cb = auth_client.get(
        "/api/auth/google/callback?code=abc&state=wrong-state",
        follow_redirects=False,
    )
    assert bad_cb.status_code == 302
    assert "auth_error=invalid_state" in bad_cb.headers["location"]

    # Re-start and mock unregistered email -> redirected with email_not_registered
    start2 = auth_client.get("/api/auth/google/start?intent=login", follow_redirects=False)
    state2 = parse_qs(urlparse(start2.headers["location"]).query)["state"][0]
    with patch(
        "app.api.auth.exchange_google_code",
        new=AsyncMock(return_value={"email": "stranger@gmail.com", "sub": "sub-999", "name": "Stranger"}),
    ):
        unreg = auth_client.get(
            f"/api/auth/google/callback?code=ok&state={state2}",
            follow_redirects=False,
        )
    assert unreg.status_code == 302
    assert "auth_error=email_not_registered" in unreg.headers["location"]

    # Re-start and log in as Super Admin diepmai.tech@gmail.com
    start3 = auth_client.get("/api/auth/google/start?intent=login", follow_redirects=False)
    state3 = parse_qs(urlparse(start3.headers["location"]).query)["state"][0]
    with patch(
        "app.api.auth.exchange_google_code",
        new=AsyncMock(return_value={"email": "diepmai.tech@gmail.com", "sub": "sub-admin", "name": "Diep Mai"}),
    ):
        ok_cb = auth_client.get(
            f"/api/auth/google/callback?code=ok&state={state3}",
            follow_redirects=False,
        )
    assert ok_cb.status_code == 302
    assert ok_cb.headers["location"] == "/"

    me = auth_client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["user"]["role"] == "super_admin"
    assert me.json()["user"]["email"] == "diepmai.tech@gmail.com"


def test_google_activation_and_email_only_family_member(auth_client) -> None:
    _configure_google(auth_client, disable_password=True)

    # Super Admin creates an activation code
    code_resp = auth_client.post(
        "/api/admin/activation-codes",
        json={"note": "Pilot", "count": 1, "max_children": 2, "max_devices": 2, "ai_monthly_quota": 10},
    )
    assert code_resp.status_code == 201
    act_code = code_resp.json()["codes"][0]["code"]

    # Super Admin creates a family directly by email only
    fam_resp = auth_client.post(
        "/api/admin/families",
        json={
            "name": "Nhà chị Lan",
            "owner_email": "me.lan.test@gmail.com",
            "owner_display_name": "Mẹ Lan",
            "parent_pin": "1234",
        },
    )
    assert fam_resp.status_code == 201, fam_resp.text
    assert fam_resp.json()["owner_email"] == "me.lan.test@gmail.com"

    # Super Admin adds a member by email only
    mem_resp = auth_client.post(
        "/api/family/members",
        json={"email": "vo.minh.test@gmail.com", "display_name": "Mẹ Minh", "avatar_emoji": "👩"},
    )
    assert mem_resp.status_code == 201, mem_resp.text
    assert mem_resp.json()["email"] == "vo.minh.test@gmail.com"

    # New friend activates using Google OAuth without typing username/password
    auth_client.post("/api/auth/logout")
    start_act = auth_client.get(
        f"/api/auth/google/start?intent=activate&code={act_code}",
        follow_redirects=False,
    )
    assert start_act.status_code == 302
    state_act = parse_qs(urlparse(start_act.headers["location"]).query)["state"][0]
    with patch(
        "app.api.auth.exchange_google_code",
        new=AsyncMock(return_value={"email": "ban.moi@gmail.com", "sub": "sub-friend", "name": "Bố Hùng"}),
    ):
        cb_act = auth_client.get(
            f"/api/auth/google/callback?code=friend-ok&state={state_act}",
            follow_redirects=False,
        )
    assert cb_act.status_code == 302
    assert "google_verified=1" in cb_act.headers["location"]

    sess_info = auth_client.get("/api/auth/google/activate-session")
    assert sess_info.status_code == 200
    assert sess_info.json()["verified"] is True
    assert sess_info.json()["email"] == "ban.moi@gmail.com"

    # Complete activation without username/password
    comp = auth_client.post(
        "/api/auth/activation/complete",
        json={
            "code": act_code,
            "family_name": "Nhà anh Hùng",
            "display_name": "Bố Hùng",
            "parent_pin": "2468",
            "avatar_emoji": "👨",
        },
    )
    assert comp.status_code == 201, comp.text
    assert comp.json()["user"]["email"] == "ban.moi@gmail.com"
    assert comp.json()["user"]["role"] == "owner"

    # Activation cookie was cleared
    assert auth_client.get("/api/auth/google/activate-session").json()["verified"] is False
