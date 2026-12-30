from __future__ import annotations

import asyncio
import re
import secrets
import sqlite3
import uuid
from datetime import timedelta
from typing import Any
from urllib.parse import quote, urlencode

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field

from app.api.google_oauth import (
    GOOGLE_ACTIVATE_COOKIE,
    GOOGLE_AUTH_URL,
    OAUTH_STATE_COOKIE,
    build_google_redirect_uri,
    derive_unique_username,
    exchange_google_code,
    get_auth_methods,
    get_google_oauth_config,
    make_pkce_pair,
    normalize_email,
)
from app.db.database import OWNER_USER_ID, OWNER_USERNAME
from app.licensing import seed_new_family_defaults
from app.security import (
    SESSION_COOKIE_NAME,
    Principal,
    create_session_token,
    extract_session_token,
    get_client_ip,
    hash_secret,
    is_secure_request,
    password_fingerprint,
    require_principal,
    sign_short_token,
    verify_parent_token,
    verify_secret,
    verify_short_token,
)
from app.timeutil import now_iso, now_local, today_str

router = APIRouter(prefix="/api/auth", tags=["auth"])
_USERNAME_RE = re.compile(r"^[a-zA-Z0-9._-]{3,32}$")


class LoginRequest(BaseModel):
    username: str = Field(default=OWNER_USERNAME, min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)


class ProfileUpdateRequest(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=60)
    avatar_emoji: str | None = Field(default=None, min_length=1, max_length=8)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=6, max_length=128)


def _start_session(request: Request, response: Response, user_row: dict[str, Any]) -> dict:
    secret_key = request.app.state.secret_key
    max_age = request.app.state.settings.session_max_age_sec
    token = create_session_token(
        secret_key,
        max_age,
        subject="parent",
        fingerprint=password_fingerprint(str(user_row["password_hash"]), secret_key),
        user_id=str(user_row["id"]),
        family_id=str(user_row["family_id"]),
        role=str(user_row["role"]),
    )
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        max_age=max_age,
        httponly=True,
        samesite="lax",
        secure=is_secure_request(request),
        path="/",
    )
    return {
        "ok": True,
        "token": token,
        "expires_in": max_age,
        "user": {
            "id": str(user_row["id"]),
            "username": str(user_row["username"]),
            "email": str(user_row.get("email") or ""),
            "display_name": str(user_row["display_name"]),
            "avatar_emoji": str(user_row.get("avatar_emoji") or "👤"),
            "role": str(user_row["role"]),
            "family_id": str(user_row["family_id"]),
        },
    }


async def _build_me_payload(db: Any, principal: Principal) -> dict[str, Any]:
    children_row = await db.fetch_one(
        "SELECT COUNT(*) AS c FROM child_profiles WHERE family_id = ? AND archived = 0",
        (principal.family_id,),
    )
    devices_row = await db.fetch_one(
        "SELECT COUNT(*) AS c FROM devices WHERE family_id = ?",
        (principal.family_id,),
    )
    month_str = now_local(db.settings.timezone).strftime("%Y-%m")
    ai_row = await db.fetch_one(
        "SELECT used_count FROM ai_usage WHERE family_id = ? AND month_str = ?",
        (principal.family_id, month_str),
    )
    return {
        "user": {
            "id": principal.user_id,
            "username": principal.username,
            "email": principal.email,
            "display_name": principal.display_name,
            "avatar_emoji": principal.avatar_emoji,
            "role": principal.role,
            "family_id": principal.family_id,
        },
        "family": {
            "id": principal.family_id,
            "name": principal.family_name,
            "status": principal.family_status,
            "expires_at": principal.family_expires_at,
            "limits": {
                "max_children": principal.max_children,
                "max_devices": principal.max_devices,
                "ai_monthly_quota": principal.ai_monthly_quota,
            },
            "usage": {
                "children": int(children_row["c"]) if children_row else 0,
                "devices": int(devices_row["c"]) if devices_row else 0,
                "ai_used": int(ai_row["used_count"]) if ai_row else 0,
            },
        },
        "permissions": principal.permissions_dict(),
    }


@router.get("/methods")
async def auth_methods(request: Request) -> dict[str, bool]:
    return await get_auth_methods(request.app.state.db)


@router.get("/status")
async def auth_status(request: Request) -> dict:
    principal = await verify_parent_token(extract_session_token(request), request.app.state)
    return {"authenticated": principal is not None}


@router.get("/me")
async def auth_me(request: Request, principal: Principal = Depends(require_principal)) -> dict:
    return await _build_me_payload(request.app.state.db, principal)


@router.patch("/me")
async def update_me(
    body: ProfileUpdateRequest,
    request: Request,
    principal: Principal = Depends(require_principal),
) -> dict:
    db = request.app.state.db
    updates: dict[str, Any] = {}
    if body.display_name is not None:
        clean_name = body.display_name.strip()
        if not clean_name:
            raise HTTPException(status_code=400, detail="Tên hiển thị không được để trống.")
        updates["display_name"] = clean_name
    if body.avatar_emoji is not None:
        clean_emoji = body.avatar_emoji.strip()
        if clean_emoji:
            updates["avatar_emoji"] = clean_emoji
    if updates:
        set_clause = ", ".join(f"{k} = ?" for k in updates)
        await db.execute(
            f"UPDATE users SET {set_clause} WHERE id = ?",
            (*updates.values(), principal.user_id),
        )
    refreshed = await verify_parent_token(extract_session_token(request), request.app.state)
    assert refreshed is not None
    return await _build_me_payload(db, refreshed)


@router.post("/login")
async def login(body: LoginRequest, request: Request, response: Response) -> dict:
    db = request.app.state.db
    methods = await get_auth_methods(db)
    if not methods["password_enabled"]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Hệ thống chỉ cho phép đăng nhập bằng Google.",
        )

    ip = get_client_ip(request)
    username = body.username.strip().lower()
    limiter = request.app.state.login_limiter
    user_limiter = getattr(request.app.state, "user_login_limiter", None)
    if limiter.is_blocked(ip) or (user_limiter is not None and user_limiter.is_blocked(username)):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Quá nhiều lần đăng nhập sai. Vui lòng thử lại sau 5 phút.",
        )

    user = await db.fetch_one(
        "SELECT * FROM users WHERE lower(username) = ? OR (email IS NOT NULL AND lower(email) = ?)",
        (username, username),
    )
    if not user or not verify_secret(body.password, str(user["password_hash"])):
        limiter.record_failure(ip)
        if user_limiter is not None:
            user_limiter.record_failure(username)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Tên đăng nhập hoặc mật khẩu không đúng.",
        )
    if not user["active"]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Tài khoản này đang bị tạm khóa. Vui lòng liên hệ chủ gia đình.",
        )

    limiter.reset(ip)
    if user_limiter is not None:
        user_limiter.reset(username)
    await db.execute(
        "UPDATE users SET last_login_at = ? WHERE id = ?",
        (now_iso(db.settings.timezone), user["id"]),
    )
    return _start_session(request, response, user)


@router.get("/google/start")
async def google_start(
    request: Request,
    intent: str = Query(default="login"),
    code: str = Query(default=""),
) -> RedirectResponse:
    if intent not in ("login", "activate"):
        raise HTTPException(status_code=400, detail="Mục đích xác thực không hợp lệ.")
    db = request.app.state.db
    client_id, client_secret = await get_google_oauth_config(db)
    if not client_id or not client_secret:
        return RedirectResponse("/?auth_error=google_not_configured", status_code=302)

    pub_url = await db.get_setting("public_base_url", "")
    redirect_uri = build_google_redirect_uri(request, pub_url)
    state = secrets.token_urlsafe(24)
    verifier, challenge = make_pkce_pair()
    act_code = code.strip().upper() if intent == "activate" else ""

    state_tok = sign_short_token(
        {
            "state": state,
            "verifier": verifier,
            "intent": intent,
            "code": act_code,
            "redirect_uri": redirect_uri,
        },
        request.app.state.secret_key,
        600,
        purpose="google_oauth_state",
    )
    params = urlencode(
        {
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": "openid email profile",
            "state": state,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "prompt": "select_account",
        }
    )
    resp = RedirectResponse(f"{GOOGLE_AUTH_URL}?{params}", status_code=302)
    resp.set_cookie(
        key=OAUTH_STATE_COOKIE,
        value=state_tok,
        max_age=600,
        httponly=True,
        samesite="lax",
        secure=is_secure_request(request),
        path="/",
    )
    return resp


@router.get("/google/callback")
async def google_callback(
    request: Request,
    code: str = Query(default=""),
    state: str = Query(default=""),
    error: str = Query(default=""),
) -> RedirectResponse:
    raw_state = request.cookies.get(OAUTH_STATE_COOKIE)
    state_data = verify_short_token(
        raw_state, request.app.state.secret_key, "google_oauth_state"
    )
    intent = str(state_data.get("intent") or "login") if state_data else "login"
    act_code = str(state_data.get("code") or "") if state_data else ""
    invite_prefix = f"invite={quote(act_code)}&" if intent == "activate" and act_code else ""

    def _fail_redirect(err_code: str) -> RedirectResponse:
        r = RedirectResponse(f"/?{invite_prefix}auth_error={err_code}", status_code=302)
        r.delete_cookie(key=OAUTH_STATE_COOKIE, path="/")
        return r

    if error:
        return _fail_redirect("google_cancelled")
    if not state_data or not code or not state or state != state_data.get("state"):
        return _fail_redirect("invalid_state")

    db = request.app.state.db
    client_id, client_secret = await get_google_oauth_config(db)
    if not client_id or not client_secret:
        return _fail_redirect("google_not_configured")

    try:
        info = await exchange_google_code(
            code=code,
            code_verifier=str(state_data["verifier"]),
            redirect_uri=str(state_data["redirect_uri"]),
            client_id=client_id,
            client_secret=client_secret,
        )
    except Exception:
        return _fail_redirect("google_exchange_failed")

    email = info["email"]
    sub = info["sub"]
    display_name = info["name"]

    if intent == "activate":
        existing = await db.fetch_one(
            "SELECT id FROM users WHERE lower(email) = ?", (email,)
        )
        if existing:
            return _fail_redirect("email_already_used")
        act_tok = sign_short_token(
            {"email": email, "sub": sub, "name": display_name, "code": act_code},
            request.app.state.secret_key,
            900,
            purpose="google_activate",
        )
        resp = RedirectResponse(f"/?{invite_prefix}google_verified=1", status_code=302)
        resp.delete_cookie(key=OAUTH_STATE_COOKIE, path="/")
        resp.set_cookie(
            key=GOOGLE_ACTIVATE_COOKIE,
            value=act_tok,
            max_age=900,
            httponly=True,
            samesite="lax",
            secure=is_secure_request(request),
            path="/",
        )
        return resp

    user = await db.fetch_one(
        "SELECT * FROM users WHERE lower(email) = ? OR (google_sub IS NOT NULL AND google_sub = ?)",
        (email, sub),
    )
    if not user:
        return _fail_redirect("email_not_registered")
    if not user["active"]:
        return _fail_redirect("account_disabled")

    await db.execute(
        "UPDATE users SET google_sub = ?, last_login_at = ? WHERE id = ?",
        (sub, now_iso(db.settings.timezone), user["id"]),
    )
    user["google_sub"] = sub
    resp = RedirectResponse("/", status_code=302)
    resp.delete_cookie(key=OAUTH_STATE_COOKIE, path="/")
    _start_session(request, resp, user)
    return resp


@router.get("/google/activate-session")
async def google_activate_session(request: Request) -> dict[str, Any]:
    raw = request.cookies.get(GOOGLE_ACTIVATE_COOKIE)
    data = verify_short_token(raw, request.app.state.secret_key, "google_activate")
    if not data:
        return {"verified": False}
    return {
        "verified": True,
        "email": str(data.get("email") or ""),
        "name": str(data.get("name") or ""),
        "code": str(data.get("code") or ""),
    }



@router.post("/logout")
async def logout(response: Response) -> dict:
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")
    return {"ok": True}


@router.post("/change-password")
async def change_password(
    body: ChangePasswordRequest,
    request: Request,
    response: Response,
    principal: Principal = Depends(require_principal),
) -> dict:
    db = request.app.state.db
    user = await db.fetch_one("SELECT * FROM users WHERE id = ?", (principal.user_id,))
    if not user or not verify_secret(body.current_password, str(user["password_hash"])):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Mật khẩu hiện tại không đúng.",
        )
    new_hash = hash_secret(body.new_password)
    await db.conn.execute(
        "UPDATE users SET password_hash = ? WHERE id = ?",
        (new_hash, principal.user_id),
    )
    if principal.user_id == OWNER_USER_ID:
        ts = now_iso(db.settings.timezone)
        await db.conn.execute(
            """
            INSERT INTO system_settings (key, value, updated_at)
            VALUES ('admin_password_hash', ?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
            """,
            (new_hash, ts),
        )
    await db.conn.commit()
    user["password_hash"] = new_hash
    # Only this user's other devices are logged out; other users stay connected.
    await request.app.state.hub.close_parents(
        except_token=extract_session_token(request),
        user_id=principal.user_id,
    )
    return _start_session(request, response, user)



class ActivationCheckRequest(BaseModel):
    code: str = Field(min_length=4, max_length=32)


class ActivationCompleteRequest(BaseModel):
    code: str = Field(min_length=4, max_length=32)
    family_name: str = Field(min_length=1, max_length=80)
    display_name: str = Field(min_length=1, max_length=60)
    email: str | None = Field(default=None, max_length=120)
    username: str | None = Field(default=None, max_length=32)
    password: str | None = Field(default=None, max_length=128)
    parent_pin: str = Field(default="1234", min_length=4, max_length=6)
    avatar_emoji: str = Field(default="👨", min_length=1, max_length=8)


_INVALID_CODE_MSG = "Mã kích hoạt không hợp lệ, đã sử dụng hoặc đã hết hạn."


@router.post("/activation/check")
async def activation_check(body: ActivationCheckRequest, request: Request) -> dict:
    ip = get_client_ip(request)
    limiter = getattr(request.app.state, "activation_limiter", None)
    if limiter is not None and limiter.is_blocked(ip):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Quá nhiều lần thử mã kích hoạt. Vui lòng thử lại sau 5 phút.",
        )

    clean_code = body.code.strip().upper()
    db = request.app.state.db
    today_s = today_str(db.settings.timezone)
    row = await db.fetch_one(
        "SELECT * FROM activation_codes WHERE upper(code) = ?", (clean_code,)
    )
    vu = str(row.get("valid_until") or "")[:10] if row else ""
    if not row or row["status"] != "unused" or (vu and vu < today_s):
        if limiter is not None:
            limiter.record_failure(ip)
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=_INVALID_CODE_MSG)

    if limiter is not None:
        limiter.reset(ip)
    dur = row.get("duration_days")
    estimated_exp = (
        (now_local(db.settings.timezone) + timedelta(days=int(dur))).strftime("%Y-%m-%d")
        if dur
        else None
    )
    return {
        "ok": True,
        "code": row["code"],
        "note": row.get("note") or "",
        "limits": {
            "max_children": int(row["max_children"]),
            "max_devices": int(row["max_devices"]),
            "ai_monthly_quota": int(row["ai_monthly_quota"]),
        },
        "duration_days": dur,
        "valid_until": row.get("valid_until"),
        "estimated_expires_at": estimated_exp,
    }


@router.post("/activation/complete", status_code=status.HTTP_201_CREATED)
async def activation_complete(
    body: ActivationCompleteRequest, request: Request, response: Response
) -> dict:
    ip = get_client_ip(request)
    limiter = getattr(request.app.state, "activation_limiter", None)
    if limiter is not None and limiter.is_blocked(ip):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Quá nhiều lần thử mã kích hoạt. Vui lòng thử lại sau 5 phút.",
        )

    if not body.parent_pin.isdigit():
        raise HTTPException(status_code=400, detail="Mã PIN Bố Mẹ chỉ được gồm chữ số (4–6 số).")

    fam_name = body.family_name.strip()
    display_name = body.display_name.strip()
    if not fam_name or not display_name:
        raise HTTPException(status_code=400, detail="Vui lòng nhập đầy đủ tên gia đình và tên hiển thị.")

    db = request.app.state.db
    clean_code = body.code.strip().upper()
    g_data = verify_short_token(
        request.cookies.get(GOOGLE_ACTIVATE_COOKIE),
        request.app.state.secret_key,
        "google_activate",
    )
    use_google = bool(g_data and str(g_data.get("code") or "").upper() == clean_code)

    user_email: str | None = None
    google_sub: str | None = None
    raw_password: str

    if use_google and g_data is not None:
        user_email = str(g_data["email"]).strip().lower()
        google_sub = str(g_data["sub"]).strip()
        raw_username = (body.username or "").strip().lower()
        if raw_username and not _USERNAME_RE.match(raw_username):
            raise HTTPException(
                status_code=400,
                detail="Tên đăng nhập chỉ gồm chữ, số, dấu . _ - (3–32 ký tự).",
            )
        username = raw_username or await derive_unique_username(db, user_email)
        raw_password = secrets.token_urlsafe(32)
    else:
        methods = await get_auth_methods(db)
        if not methods["password_enabled"]:
            raise HTTPException(
                status_code=400,
                detail="Vui lòng xác thực bằng tài khoản Google trước khi hoàn tất kích hoạt.",
            )
        username = (body.username or "").strip().lower()
        if not _USERNAME_RE.match(username):
            raise HTTPException(
                status_code=400,
                detail="Tên đăng nhập chỉ gồm chữ, số, dấu . _ - (3–32 ký tự).",
            )
        raw_password = body.password or ""
        if len(raw_password) < 6:
            raise HTTPException(status_code=400, detail="Mật khẩu tối thiểu 6 ký tự.")
        if body.email and body.email.strip():
            user_email = normalize_email(body.email)

    lock = getattr(request.app.state, "activation_lock", None)
    if lock is None:
        lock = asyncio.Lock()
        request.app.state.activation_lock = lock

    async with lock:
        if user_email:
            existing_e = await db.fetch_one(
                "SELECT id FROM users WHERE lower(email) = ?", (user_email,)
            )
            if existing_e:
                raise HTTPException(status_code=409, detail="Email Google này đã được sử dụng.")
        existing_u = await db.fetch_one(
            "SELECT id FROM users WHERE lower(username) = ?", (username,)
        )
        if existing_u:
            raise HTTPException(status_code=409, detail="Tên đăng nhập này đã được sử dụng.")

        code_row = await db.fetch_one(
            "SELECT * FROM activation_codes WHERE upper(code) = ?", (clean_code,)
        )
        if not code_row:
            if limiter is not None:
                limiter.record_failure(ip)
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=_INVALID_CODE_MSG)

        tz = db.settings.timezone
        today_s = today_str(tz)
        ts = now_iso(tz)
        fam_id = f"fam_{uuid.uuid4().hex[:8]}"
        uid = f"usr_{uuid.uuid4().hex[:8]}"
        dur = code_row.get("duration_days")
        expires_at = (
            (now_local(tz) + timedelta(days=int(dur))).strftime("%Y-%m-%d")
            if dur
            else None
        )

        try:
            async with db.transaction() as tx:
                # Claim code atomically so two concurrent requests cannot both activate it.
                cur = await tx.execute(
                    """
                    UPDATE activation_codes
                    SET status = 'used', used_family_id = ?, used_at = ?
                    WHERE id = ? AND status = 'unused'
                      AND (valid_until IS NULL OR valid_until = '' OR substr(valid_until, 1, 10) >= ?)
                    """,
                    (fam_id, ts, code_row["id"], today_s),
                )
                claimed = cur.rowcount == 1
                await cur.close()
                if not claimed:
                    if limiter is not None:
                        limiter.record_failure(ip)
                    raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=_INVALID_CODE_MSG)

                await tx.execute(
                    """
                    INSERT INTO families (
                        id, name, status, max_children, max_devices, ai_monthly_quota,
                        expires_at, activation_code_id, notes, created_at
                    ) VALUES (?, ?, 'active', ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        fam_id,
                        fam_name,
                        int(code_row["max_children"]),
                        int(code_row["max_devices"]),
                        int(code_row["ai_monthly_quota"]),
                        expires_at,
                        code_row["id"],
                        code_row.get("note") or "",
                        ts,
                    ),
                )
                await tx.execute(
                    """
                    INSERT INTO users (
                        id, family_id, username, email, google_sub, display_name, avatar_emoji,
                        role, password_hash, active, created_by, created_at, last_login_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, 'owner', ?, 1, 'activation', ?, ?)
                    """,
                    (
                        uid,
                        fam_id,
                        username,
                        user_email,
                        google_sub,
                        display_name,
                        body.avatar_emoji.strip() or "👨",
                        hash_secret(raw_password),
                        ts,
                        ts,
                    ),
                )
        except sqlite3.IntegrityError as exc:
            raise HTTPException(status_code=409, detail="Tên đăng nhập hoặc email này đã được sử dụng.") from exc

        await seed_new_family_defaults(db, fam_id, body.parent_pin, ts)
    if limiter is not None:
        limiter.reset(ip)

    if use_google:
        response.delete_cookie(key=GOOGLE_ACTIVATE_COOKIE, path="/")
    user_row = await db.fetch_one("SELECT * FROM users WHERE id = ?", (uid,))
    assert user_row is not None
    session_data = _start_session(request, response, user_row)
    return {
        **session_data,
        "family": {
            "id": fam_id,
            "name": fam_name,
            "status": "active",
            "expires_at": expires_at,
            "limits": {
                "max_children": int(code_row["max_children"]),
                "max_devices": int(code_row["max_devices"]),
                "ai_monthly_quota": int(code_row["ai_monthly_quota"]),
            },
        },
    }
