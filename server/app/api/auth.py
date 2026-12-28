from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request, Response, status
from pydantic import BaseModel, Field

from app.security import (
    SESSION_COOKIE_NAME,
    ParentDep,
    create_session_token,
    extract_session_token,
    get_client_ip,
    hash_secret,
    is_secure_request,
    password_fingerprint,
    verify_parent_token,
    verify_secret,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginRequest(BaseModel):
    password: str = Field(min_length=1, max_length=128)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=6, max_length=128)


def _start_session(request: Request, response: Response, password_hash: str) -> dict:
    secret_key = request.app.state.secret_key
    max_age = request.app.state.settings.session_max_age_sec
    token = create_session_token(
        secret_key, max_age, subject="parent", fingerprint=password_fingerprint(password_hash, secret_key)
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
    return {"ok": True, "token": token, "expires_in": max_age}


@router.get("/status")
async def auth_status(request: Request) -> dict:
    payload = await verify_parent_token(extract_session_token(request), request.app.state)
    return {"authenticated": payload is not None}


@router.post("/login")
async def login(body: LoginRequest, request: Request, response: Response) -> dict:
    ip = get_client_ip(request)
    limiter = request.app.state.login_limiter
    if limiter.is_blocked(ip):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Quá nhiều lần đăng nhập sai. Vui lòng thử lại sau 5 phút.",
        )

    db = request.app.state.db
    stored_hash = await db.get_setting("admin_password_hash", "")
    if not verify_secret(body.password, stored_hash):
        limiter.record_failure(ip)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Mật khẩu quản trị không đúng.",
        )

    limiter.reset(ip)
    return _start_session(request, response, stored_hash)


@router.post("/logout")
async def logout(response: Response) -> dict:
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")
    return {"ok": True}


@router.post("/change-password", dependencies=[ParentDep])
async def change_password(body: ChangePasswordRequest, request: Request, response: Response) -> dict:
    db = request.app.state.db
    stored_hash = await db.get_setting("admin_password_hash", "")
    if not verify_secret(body.current_password, stored_hash):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Mật khẩu hiện tại không đúng.",
        )
    new_hash = hash_secret(body.new_password)
    await db.set_setting("admin_password_hash", new_hash)
    # Every other device is logged out now; this one carries on with a fresh session.
    await request.app.state.hub.close_parents(except_token=extract_session_token(request))
    return _start_session(request, response, new_hash)
