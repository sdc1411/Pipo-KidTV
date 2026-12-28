from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from collections import defaultdict, deque
from typing import Any

from fastapi import Depends, HTTPException, Request, status

SESSION_COOKIE_NAME = "pipo_kidtv_session"
_PBKDF2_ITERATIONS = 120_000


def hash_secret(plain: str) -> str:
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", plain.encode("utf-8"), salt.encode("utf-8"), _PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${_PBKDF2_ITERATIONS}${salt}${dk.hex()}"


def verify_secret(plain: str, stored_hash: str) -> bool:
    try:
        algo, iter_str, salt, expected_hex = stored_hash.split("$", 3)
        if algo != "pbkdf2_sha256":
            return False
        iterations = int(iter_str)
    except (ValueError, AttributeError):
        return False
    dk = hashlib.pbkdf2_hmac("sha256", plain.encode("utf-8"), salt.encode("utf-8"), iterations)
    return hmac.compare_digest(dk.hex(), expected_hex)


def _b64u_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64u_decode(data: str) -> bytes:
    padding = "=" * ((4 - len(data) % 4) % 4)
    return base64.urlsafe_b64decode((data + padding).encode("ascii"))


def password_fingerprint(password_hash: str, secret_key: str) -> str:
    """Ties a session to the password it was opened with: a new password ends every old session."""
    return hmac.new(secret_key.encode("utf-8"), password_hash.encode("utf-8"), hashlib.sha256).hexdigest()[:24]


def create_session_token(
    secret_key: str, max_age_sec: int, subject: str = "parent", fingerprint: str = ""
) -> str:
    now = int(time.time())
    payload = {"sub": subject, "iat": now, "exp": now + max_age_sec, "pwd": fingerprint}
    body = _b64u_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    sig = hmac.new(secret_key.encode("utf-8"), body.encode("ascii"), hashlib.sha256).digest()
    return f"{body}.{_b64u_encode(sig)}"


def verify_session_token(token: str, secret_key: str) -> dict | None:
    if not token or "." not in token:
        return None
    try:
        body, sig_str = token.split(".", 1)
        expected_sig = hmac.new(
            secret_key.encode("utf-8"), body.encode("ascii"), hashlib.sha256
        ).digest()
        actual_sig = _b64u_decode(sig_str)
        if not hmac.compare_digest(expected_sig, actual_sig):
            return None
        payload = json.loads(_b64u_decode(body).decode("utf-8"))
        if int(payload.get("exp", 0)) < int(time.time()):
            return None
        return payload
    except Exception:
        return None


async def verify_parent_token(token: str | None, app_state: Any) -> dict | None:
    """Payload of a valid parent session, or None when it is forged, expired or revoked."""
    payload = verify_session_token(token, app_state.secret_key) if token else None
    if not payload or payload.get("sub") != "parent":
        return None
    # Read the hash from the database each time: the admin CLI changes it from another process.
    password_hash = await app_state.db.get_setting("admin_password_hash", "")
    expected = password_fingerprint(password_hash, app_state.secret_key)
    if not hmac.compare_digest(str(payload.get("pwd", "")).encode(), expected.encode()):
        return None
    return payload


def is_secure_request(request: Request) -> bool:
    proto = request.headers.get("x-forwarded-proto", "").split(",")[0].strip().lower()
    return proto == "https" or request.url.scheme == "https"


def extract_session_token(request: Request) -> str | None:
    cookie_token = request.cookies.get(SESSION_COOKIE_NAME)
    if cookie_token:
        return cookie_token
    auth_header = request.headers.get("authorization", "")
    if auth_header.lower().startswith("bearer "):
        return auth_header[7:].strip()
    return None


def get_client_ip(request: Request) -> str:
    # Never read X-Forwarded-For here: clients can put anything in it. uvicorn runs with
    # --proxy-headers --forwarded-allow-ips 127.0.0.1, so request.client already holds the
    # address reported by our own proxy (nginx / cloudflared).
    return request.client.host if request.client else "unknown"


class LoginRateLimiter:
    """In-memory sliding-window limiter: max_attempts failed attempts per window_sec per IP."""

    def __init__(self, max_attempts: int = 10, window_sec: int = 300) -> None:
        self.max_attempts = max_attempts
        self.window_sec = window_sec
        self._failures: dict[str, deque[float]] = defaultdict(deque)

    def _prune(self, ip: str, now: float) -> deque[float]:
        q = self._failures[ip]
        cutoff = now - self.window_sec
        while q and q[0] <= cutoff:
            q.popleft()
        return q

    def is_blocked(self, ip: str) -> bool:
        now = time.monotonic()
        return len(self._prune(ip, now)) >= self.max_attempts

    def record_failure(self, ip: str) -> None:
        now = time.monotonic()
        q = self._prune(ip, now)
        q.append(now)

    def reset(self, ip: str) -> None:
        self._failures.pop(ip, None)


async def require_parent(request: Request) -> dict:
    token = extract_session_token(request)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Vui lòng đăng nhập để tiếp tục.",
        )
    payload = await verify_parent_token(token, request.app.state)
    if not payload:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Phiên đăng nhập hết hạn hoặc không hợp lệ.",
        )
    return payload


def require_tv(request: Request) -> str:
    expected_token: str = request.app.state.tv_token
    provided = request.headers.get("x-tv-token", "") or request.query_params.get("token", "")
    if not provided or not hmac.compare_digest(provided, expected_token):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="TV token không hợp lệ.",
        )
    return provided


ParentDep = Depends(require_parent)
TvDep = Depends(require_tv)
