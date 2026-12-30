from __future__ import annotations

import asyncio
import base64
import json
import logging
from typing import Any

from app.db.database import OWNER_FAMILY_ID, Database

logger = logging.getLogger(__name__)

try:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from pywebpush import WebPushException, webpush

    _HAS_WEBPUSH = True
except ImportError:
    serialization = None  # type: ignore[assignment]
    ec = None  # type: ignore[assignment]
    WebPushException = Exception  # type: ignore[assignment,misc]
    webpush = None  # type: ignore[assignment]
    _HAS_WEBPUSH = False

_VAPID_CLAIMS = {"sub": "mailto:admin@pipokidtv.local"}


def is_web_push_supported() -> bool:
    return _HAS_WEBPUSH


def generate_vapid_keypair() -> tuple[str, str]:
    """Generate a VAPID keypair: (public_b64u, private_pem)."""
    if not _HAS_WEBPUSH or ec is None or serialization is None:
        raise RuntimeError("Thiếu gói pywebpush/cryptography trên server.")
    private_key = ec.generate_private_key(ec.SECP256R1())
    private_pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("ascii")
    public_bytes = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.X962,
        format=serialization.PublicFormat.UncompressedPoint,
    )
    public_b64u = base64.urlsafe_b64encode(public_bytes).rstrip(b"=").decode("ascii")
    return public_b64u, private_pem


async def ensure_vapid_keys(db: Database) -> tuple[str, str]:
    pub = (await db.get_setting("vapid_public_key", "")).strip()
    priv = (await db.get_setting("vapid_private_key", "")).strip()
    if pub and priv:
        return pub, priv
    pub, priv = generate_vapid_keypair()
    await db.set_setting("vapid_public_key", pub)
    await db.set_setting("vapid_private_key", priv)
    return pub, priv


def _send_single_push(
    sub: dict[str, Any],
    payload_json: str,
    private_pem: str,
) -> tuple[bool, bool, str]:
    """Run blocking pywebpush call in worker thread.

    Returns (ok, should_delete_subscription, error_text).
    """
    assert webpush is not None
    subscription_info = {
        "endpoint": sub["endpoint"],
        "keys": {
            "p256dh": sub["p256dh"],
            "auth": sub["auth"],
        },
    }
    try:
        webpush(
            subscription_info=subscription_info,
            data=payload_json,
            vapid_private_key=private_pem,
            vapid_claims=dict(_VAPID_CLAIMS),
            timeout=10,
        )
        return True, False, ""
    except WebPushException as exc:
        resp = getattr(exc, "response", None)
        code = getattr(resp, "status_code", None)
        if code in (404, 410):
            return False, True, f"HTTP {code}"
        logger.warning("Web Push delivery failed for %s: %s", sub["endpoint"], exc)
        return False, False, str(exc)
    except Exception as exc:
        logger.warning("Web Push unexpected error for %s: %s", sub["endpoint"], exc)
        return False, False, str(exc)


async def send_web_push(
    db: Database,
    title: str,
    body: str,
    url: str = "/",
    *,
    family_id: str = OWNER_FAMILY_ID,
    force: bool = False,
) -> dict[str, Any]:
    if not is_web_push_supported():
        return {
            "ok": False,
            "sent": 0,
            "total": 0,
            "removed": 0,
            "detail": "Server chưa cài pywebpush.",
        }
    if not force:
        from app.integrations.bot_manager import is_family_active

        if not await is_family_active(db, family_id):
            return {
                "ok": False,
                "sent": 0,
                "total": 0,
                "removed": 0,
                "detail": "Tài khoản gia đình đã hết hạn hoặc đang tạm khóa.",
            }
        raw_enabled = await db.get_family_setting(family_id, "web_push_enabled", "")
        if not raw_enabled and family_id == OWNER_FAMILY_ID:
            raw_enabled = await db.get_setting("web_push_enabled", "false")
        enabled = raw_enabled.lower() == "true"
        if not enabled:
            return {
                "ok": False,
                "sent": 0,
                "total": 0,
                "removed": 0,
                "detail": "Web Push đang tắt.",
            }

    subs = await db.fetch_all(
        "SELECT id, endpoint, p256dh, auth FROM push_subscriptions WHERE family_id = ?",
        (family_id,),
    )
    if not subs:
        return {
            "ok": False,
            "sent": 0,
            "total": 0,
            "removed": 0,
            "detail": "Chưa có thiết bị nào đăng ký nhận thông báo.",
        }

    _pub, private_pem = await ensure_vapid_keys(db)
    payload_json = json.dumps(
        {
            "title": title,
            "body": body,
            "url": url,
            "icon": "/icon-192.png",
            "badge": "/favicon-32.png",
        },
        ensure_ascii=False,
    )

    sent = 0
    removed = 0
    for sub in subs:
        ok, should_delete, _err = await asyncio.to_thread(
            _send_single_push, sub, payload_json, private_pem
        )
        if ok:
            sent += 1
        elif should_delete:
            await db.execute(
                "DELETE FROM push_subscriptions WHERE endpoint = ? AND family_id = ?",
                (sub["endpoint"], family_id),
            )
            removed += 1

    if sent > 0:
        detail = f"Đã gửi thông báo đẩy tới {sent}/{len(subs)} thiết bị."
    elif removed > 0:
        detail = f"Đã dọn {removed} đăng ký hết hạn. Hãy bật lại thông báo trên máy này."
    else:
        detail = "Không gửi được thông báo đẩy tới thiết bị nào."
    return {"ok": sent > 0, "sent": sent, "total": len(subs), "removed": removed, "detail": detail}


async def notify_web_push(
    db: Database,
    title: str,
    body: str,
    url: str = "/",
    *,
    family_id: str = OWNER_FAMILY_ID,
) -> int:
    res = await send_web_push(db, title, body, url, family_id=family_id, force=False)
    return int(res["sent"])


def format_push_summary(sub: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": sub["id"],
        "endpoint": sub["endpoint"],
        "user_agent": sub.get("user_agent", ""),
        "created_at": sub.get("created_at", ""),
    }
