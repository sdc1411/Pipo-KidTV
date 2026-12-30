from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from collections import defaultdict, deque
from dataclasses import dataclass
from typing import Any

from fastapi import Depends, HTTPException, Request, status

try:
    from cryptography.fernet import Fernet, InvalidToken

    _HAS_FERNET = True
except ImportError:
    Fernet = None  # type: ignore[assignment,misc]
    InvalidToken = Exception  # type: ignore[assignment,misc]
    _HAS_FERNET = False

from app.timeutil import today_str

SESSION_COOKIE_NAME = "pipo_kidtv_session"
ENC_PREFIX = "enc:v1:"
_PBKDF2_ITERATIONS = 120_000
OWNER_FAMILY_ID = "fam_owner"
OWNER_USER_ID = "usr_admin"


@dataclass(frozen=True)
class Principal:
    user_id: str
    family_id: str
    username: str
    display_name: str
    avatar_emoji: str
    role: str  # super_admin | owner | member
    family_name: str
    family_status: str  # active | suspended | expired
    family_expires_at: str | None
    max_children: int
    max_devices: int
    ai_monthly_quota: int
    email: str = ""

    @property
    def is_super_admin(self) -> bool:
        return self.role == "super_admin"

    @property
    def is_owner(self) -> bool:
        return self.role in ("owner", "super_admin")

    @property
    def is_family_active(self) -> bool:
        return self.family_status == "active"

    def permissions_dict(self) -> dict[str, bool]:
        return {
            "manage_members": self.is_owner,
            "manage_family_settings": self.is_owner,
            "manage_platform": self.is_super_admin,
            "manage_children": True,
            "manage_devices": True,
            "operate_daily": True,
        }


def _fernet_for(secret_key: str) -> Any | None:
    if not _HAS_FERNET or Fernet is None or not secret_key:
        return None
    digest = hashlib.sha256(f"pipo-kidtv-enc-v1:{secret_key}".encode()).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_at_rest(plain: str, secret_key: str) -> str:
    if not plain or plain.startswith(ENC_PREFIX) or not secret_key:
        return plain
    f = _fernet_for(secret_key)
    if f is None:
        return plain
    return ENC_PREFIX + f.encrypt(plain.encode("utf-8")).decode("ascii")


def decrypt_at_rest(stored: str, secret_key: str) -> str:
    if not stored or not stored.startswith(ENC_PREFIX):
        return stored
    f = _fernet_for(secret_key)
    if f is None:
        return ""
    try:
        return f.decrypt(stored[len(ENC_PREFIX) :].encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError):
        return ""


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
    secret_key: str,
    max_age_sec: int,
    subject: str = "parent",
    fingerprint: str = "",
    *,
    user_id: str = OWNER_USER_ID,
    family_id: str = OWNER_FAMILY_ID,
    role: str = "super_admin",
) -> str:
    now = int(time.time())
    payload = {
        "sub": subject,
        "uid": user_id,
        "fid": family_id,
        "role": role,
        "jti": secrets.token_hex(8),
        "iat": now,
        "exp": now + max_age_sec,
        "pwd": fingerprint,
    }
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


def sign_short_token(
    payload: dict[str, Any], secret_key: str, max_age_sec: int, *, purpose: str
) -> str:
    now = int(time.time())
    data = {**payload, "purpose": purpose, "iat": now, "exp": now + max_age_sec}
    body = _b64u_encode(json.dumps(data, separators=(",", ":")).encode("utf-8"))
    sig = hmac.new(secret_key.encode("utf-8"), body.encode("ascii"), hashlib.sha256).digest()
    return f"{body}.{_b64u_encode(sig)}"


def verify_short_token(
    token: str | None, secret_key: str, expected_purpose: str
) -> dict[str, Any] | None:
    payload = verify_session_token(token or "", secret_key)
    if not payload or payload.get("purpose") != expected_purpose:
        return None
    return payload


async def verify_parent_token(token: str | None, app_state: Any) -> Principal | None:
    """Principal for a valid parent session, or None when forged, expired, disabled or revoked."""
    payload = verify_session_token(token, app_state.secret_key) if token else None
    if not payload or payload.get("sub") != "parent":
        return None
    uid = str(payload.get("uid") or OWNER_USER_ID)
    row = await app_state.db.fetch_one(
        """
        SELECT u.id, u.family_id, u.username, u.email, u.display_name, u.avatar_emoji,
               u.role, u.password_hash, u.active,
               f.name AS family_name, f.status AS family_status,
               f.expires_at AS family_expires_at,
               f.max_children, f.max_devices, f.ai_monthly_quota
        FROM users u
        JOIN families f ON f.id = u.family_id
        WHERE u.id = ?
        """,
        (uid,),
    )
    if not row or not row["active"]:
        return None
    expected = password_fingerprint(str(row["password_hash"]), app_state.secret_key)
    if not hmac.compare_digest(str(payload.get("pwd", "")).encode(), expected.encode()):
        return None
    from app.licensing import compute_effective_family_status

    eff_status = compute_effective_family_status(
        str(row["family_status"]),
        row["family_expires_at"],
        today_str(app_state.db.settings.timezone),
    )
    return Principal(
        user_id=str(row["id"]),
        family_id=str(row["family_id"]),
        username=str(row["username"]),
        display_name=str(row["display_name"]),
        avatar_emoji=str(row["avatar_emoji"] or "👤"),
        role=str(row["role"]),
        family_name=str(row["family_name"]),
        family_status=eff_status,
        family_expires_at=row["family_expires_at"],
        max_children=int(row["max_children"]),
        max_devices=int(row["max_devices"]),
        ai_monthly_quota=int(row["ai_monthly_quota"]),
        email=str(row.get("email") or ""),
    )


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
    """In-memory sliding-window limiter: max_attempts failed attempts per window_sec per key."""

    def __init__(self, max_attempts: int = 10, window_sec: int = 300) -> None:
        self.max_attempts = max_attempts
        self.window_sec = window_sec
        self._failures: dict[str, deque[float]] = defaultdict(deque)

    def _prune(self, key: str, now: float) -> deque[float]:
        q = self._failures[key]
        cutoff = now - self.window_sec
        while q and q[0] <= cutoff:
            q.popleft()
        return q

    def is_blocked(self, key: str) -> bool:
        now = time.monotonic()
        return len(self._prune(key, now)) >= self.max_attempts

    def retry_after_sec(self, key: str) -> int:
        now = time.monotonic()
        q = self._prune(key, now)
        if len(q) < self.max_attempts:
            return 0
        return max(1, int(self.window_sec - (now - q[0])) + 1)

    def record_failure(self, key: str) -> None:
        now = time.monotonic()
        q = self._prune(key, now)
        q.append(now)

    def reset(self, key: str) -> None:
        self._failures.pop(key, None)


async def require_principal(request: Request) -> Principal:
    token = extract_session_token(request)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Vui lòng đăng nhập để tiếp tục.",
        )
    principal = await verify_parent_token(token, request.app.state)
    if not principal:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Phiên đăng nhập hết hạn hoặc không hợp lệ.",
        )
    request.state.principal = principal
    request.state.family_id = principal.family_id
    request.state.user_id = principal.user_id
    return principal


require_parent = require_principal


async def require_owner(principal: Principal = Depends(require_principal)) -> Principal:
    if not principal.is_owner:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Chỉ Chủ gia đình mới được thực hiện thao tác này.",
        )
    return principal


async def require_super(principal: Principal = Depends(require_principal)) -> Principal:
    if not principal.is_super_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Chỉ Super Admin mới được truy cập khu vực này.",
        )
    return principal


async def require_active_family(principal: Principal = Depends(require_principal)) -> Principal:
    if not principal.is_family_active and not principal.is_super_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Tài khoản gia đình đã hết hạn hoặc đang tạm khóa.",
        )
    return principal


def hash_device_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


async def resolve_device_by_token(token: str, app_state: Any) -> dict[str, Any] | None:
    if not token:
        return None
    if hmac.compare_digest(token, app_state.tv_token):
        row = await app_state.db.fetch_one("SELECT * FROM devices WHERE id = 'dev_default'")
        if row:
            data = dict(row)
            data.setdefault("family_id", OWNER_FAMILY_ID)
            return data
        return {
            "id": "dev_default",
            "family_id": OWNER_FAMILY_ID,
            "name": "FPT Play 650",
            "device_type": "tv",
            "is_default": 1,
        }
    row = await app_state.db.fetch_one(
        "SELECT * FROM devices WHERE token_hash = ?", (hash_device_token(token),)
    )
    if not row:
        return None
    data = dict(row)
    data["family_id"] = data.get("family_id") or OWNER_FAMILY_ID
    return data


async def require_tv(request: Request) -> str:
    provided = request.headers.get("x-tv-token", "")
    dev = await resolve_device_by_token(provided, request.app.state)
    if not dev:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="TV token không hợp lệ.",
        )
    request.state.device_id = dev["id"]
    request.state.family_id = dev.get("family_id") or OWNER_FAMILY_ID
    request.state.device_name = dev["name"]
    request.state.device_type = dev["device_type"]
    return provided


async def require_parent_or_tv(request: Request) -> str:
    provided = request.headers.get("x-tv-token", "")
    if provided:
        dev = await resolve_device_by_token(provided, request.app.state)
        if dev:
            request.state.device_id = dev["id"]
            request.state.family_id = dev.get("family_id") or OWNER_FAMILY_ID
            request.state.device_name = dev["name"]
            request.state.device_type = dev["device_type"]
            return "tv"
    token = extract_session_token(request)
    if token:
        principal = await verify_parent_token(token, request.app.state)
        if principal:
            request.state.principal = principal
            request.state.family_id = principal.family_id
            request.state.user_id = principal.user_id
            return "parent"
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Vui lòng đăng nhập hoặc cung cấp TV token hợp lệ.",
    )


ParentDep = Depends(require_principal)
OwnerDep = Depends(require_owner)
SuperDep = Depends(require_super)
ActiveFamilyDep = Depends(require_active_family)
TvDep = Depends(require_tv)
ParentOrTvDep = Depends(require_parent_or_tv)
