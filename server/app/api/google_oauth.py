from __future__ import annotations

import base64
import hashlib
import re
import secrets
from typing import Any

import httpx
from fastapi import HTTPException, Request

from app.security import is_secure_request

OAUTH_STATE_COOKIE = "pipo_oauth_state"
GOOGLE_ACTIVATE_COOKIE = "pipo_google_activate"
GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"

_EMAIL_RE = re.compile(r"^[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}$")
_SLUG_RE = re.compile(r"[^a-z0-9._-]+")


def normalize_email(raw: str) -> str:
    email = raw.strip().lower()
    if not email or len(email) > 120 or not _EMAIL_RE.match(email):
        raise HTTPException(status_code=400, detail="Địa chỉ email không hợp lệ.")
    return email


async def derive_unique_username(db: Any, email: str) -> str:
    local_part = email.split("@", 1)[0].strip().lower()
    base = _SLUG_RE.sub(".", local_part).strip("._-")
    if len(base) < 3:
        base = f"user.{base}" if base else "user"
    base = base[:26]
    candidate = base
    for _ in range(20):
        existing = await db.fetch_one(
            "SELECT id FROM users WHERE lower(username) = lower(?)", (candidate,)
        )
        if not existing:
            return candidate
        candidate = f"{base[:22]}.{secrets.randbelow(900) + 100}"
    return f"u.{secrets.token_hex(4)}"


async def get_google_oauth_config(db: Any) -> tuple[str, str]:
    env_cid = (db.settings.google_client_id or "").strip()
    env_sec = (db.settings.google_client_secret or "").strip()
    cid = env_cid or (await db.get_setting("google_client_id", "")).strip()
    sec = env_sec or (await db.get_setting("google_client_secret", "")).strip()
    return cid, sec


async def get_auth_methods(db: Any) -> dict[str, bool]:
    cid, sec = await get_google_oauth_config(db)
    google_enabled = bool(cid and sec)
    if not google_enabled:
        return {"google_enabled": False, "password_enabled": True}

    env_pw = db.settings.password_login_enabled
    if env_pw is not None:
        return {"google_enabled": True, "password_enabled": bool(env_pw)}

    raw = (await db.get_setting("password_login_enabled", "")).strip().lower()
    if raw == "true":
        return {"google_enabled": True, "password_enabled": True}
    if raw == "false":
        return {"google_enabled": True, "password_enabled": False}
    return {"google_enabled": True, "password_enabled": False}


def build_google_redirect_uri(request: Request, public_base_url: str) -> str:
    base = (public_base_url or "").strip().rstrip("/")
    if not base:
        scheme = "https" if is_secure_request(request) else request.url.scheme
        host = request.headers.get("host") or request.url.netloc
        base = f"{scheme}://{host}"
    return f"{base}/api/auth/google/callback"


def make_pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(48)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return verifier, challenge


async def exchange_google_code(
    code: str,
    code_verifier: str,
    redirect_uri: str,
    client_id: str,
    client_secret: str,
) -> dict[str, Any]:
    async with httpx.AsyncClient(timeout=10.0) as client:
        tok_resp = await client.post(
            GOOGLE_TOKEN_URL,
            data={
                "code": code,
                "client_id": client_id,
                "client_secret": client_secret,
                "redirect_uri": redirect_uri,
                "grant_type": "authorization_code",
                "code_verifier": code_verifier,
            },
        )
        if tok_resp.status_code != 200:
            raise ValueError(f"Google token exchange failed: HTTP {tok_resp.status_code}")
        access_token = str(tok_resp.json().get("access_token") or "")
        if not access_token:
            raise ValueError("Missing Google access_token")

        info_resp = await client.get(
            GOOGLE_USERINFO_URL,
            headers={"Authorization": f"Bearer {access_token}"},
        )
        if info_resp.status_code != 200:
            raise ValueError(f"Google userinfo failed: HTTP {info_resp.status_code}")
        info = info_resp.json()

    email = str(info.get("email") or "").strip().lower()
    sub = str(info.get("sub") or "").strip()
    name = str(info.get("name") or "").strip()
    email_verified = bool(info.get("email_verified", False))
    if not email or not sub or not email_verified:
        raise ValueError("Google account email is missing or not verified")
    return {"email": email, "sub": sub, "name": name}
