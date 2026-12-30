from __future__ import annotations

import secrets
import uuid
from typing import Any, Literal

from fastapi import HTTPException, status

from app.db.database import (
    DEFAULT_MESSAGE_TEMPLATES,
    DEFAULT_REWARD_ITEMS,
    DEFAULT_TV_APPS,
)
from app.security import hash_secret
from app.timeutil import today_str

UNLIMITED_THRESHOLD = 99
_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def generate_activation_code() -> str:
    p1 = "".join(secrets.choice(_CODE_ALPHABET) for _ in range(4))
    p2 = "".join(secrets.choice(_CODE_ALPHABET) for _ in range(4))
    return f"PIPO-{p1}-{p2}"


def generate_temp_password() -> str:
    return "Pipo@" + "".join(secrets.choice(_CODE_ALPHABET) for _ in range(8))


def compute_effective_family_status(
    raw_status: str, expires_at: str | None, today_s: str
) -> str:
    if raw_status == "suspended":
        return "suspended"
    exp_date = str(expires_at)[:10] if expires_at else ""
    if exp_date and exp_date < today_s:
        return "expired"
    if raw_status == "expired" and (not exp_date or exp_date >= today_s):
        return "active"
    return "active" if raw_status == "active" else raw_status


def build_tv_license_payload(family: dict[str, Any] | None, today_s: str) -> dict[str, Any]:
    if not family:
        return {
            "status": "active",
            "family_name": "",
            "expires_at": None,
            "can_unlock_with_pin": True,
            "message": "",
        }
    eff = compute_effective_family_status(
        str(family["status"]), family.get("expires_at"), today_s
    )
    name = str(family["name"])
    if eff == "expired":
        msg = (
            f"Tài khoản {name} đã hết hạn sử dụng. "
            "Chế độ khóa TV đang tạm ngừng tự động để không ảnh hưởng sinh hoạt gia đình."
        )
    elif eff == "suspended":
        msg = (
            f"Tài khoản {name} đang tạm khóa. "
            "Chế độ khóa TV đang tạm ngừng tự động. Vui lòng liên hệ quản trị viên."
        )
    else:
        msg = ""
    return {
        "status": eff,
        "family_name": name,
        "expires_at": family.get("expires_at"),
        "can_unlock_with_pin": True,
        "message": msg,
    }


async def ensure_quota(
    db: Any, family_id: str, resource: Literal["children", "devices"]
) -> None:
    fam = await db.fetch_one(
        "SELECT max_children, max_devices FROM families WHERE id = ?",
        (family_id,),
    )
    if not fam:
        return
    if resource == "children":
        limit = int(fam["max_children"])
        if limit < UNLIMITED_THRESHOLD:
            row = await db.fetch_one(
                "SELECT COUNT(*) AS c FROM child_profiles WHERE family_id = ? AND archived = 0",
                (family_id,),
            )
            count = int(row["c"]) if row else 0
            if count >= limit:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Đã đạt giới hạn {count}/{limit} hồ sơ bé. Vui lòng liên hệ quản trị viên để nâng hạn mức.",
                )
    else:
        limit = int(fam["max_devices"])
        if limit < UNLIMITED_THRESHOLD:
            row = await db.fetch_one(
                "SELECT COUNT(*) AS c FROM devices WHERE family_id = ?",
                (family_id,),
            )
            count = int(row["c"]) if row else 0
            if count >= limit:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Đã đạt giới hạn {count}/{limit} thiết bị. Vui lòng liên hệ quản trị viên để nâng hạn mức.",
                )


async def seed_new_family_defaults(
    db: Any, family_id: str, parent_pin: str, ts: str
) -> None:
    defaults = {
        "parent_pin_hash": hash_secret(parent_pin),
        "parent_pin_length": str(len(parent_pin)),
        "warn1_min": "5",
        "warn2_min": "1",
        "show_mini_timer": "true",
        "tts_warning": "true",
        "sfx_enabled": "true",
        "tts_read_questions": "true",
        "tts_read_explain": "true",
        "daily_report_enabled": "false",
        "daily_report_time": "21:00",
        "daily_report_last_sent_date": "",
        "standby_sec": "60",
        "hdmi_cec_enabled": "true",
        "adult_auto_lock": "120",
        "telegram_enabled": "false",
        "telegram_token": "",
        "telegram_chat_ids": "",
        "zalo_enabled": "false",
        "zalo_token": "",
        "zalo_chat_ids": "",
        "web_push_enabled": "false",
        "ai_routing": "own_first",
    }
    for k, v in defaults.items():
        await db.conn.execute(
            """
            INSERT OR IGNORE INTO family_settings (family_id, key, value, updated_at)
            VALUES (?, ?, ?, ?)
            """,
            (family_id, k, v, ts),
        )

    for pkg, label, sys_lock, _default_allowed in DEFAULT_TV_APPS:
        await db.conn.execute(
            """
            INSERT OR IGNORE INTO tv_apps (family_id, package_name, label, is_system_locked, last_seen_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (family_id, pkg, label, sys_lock, ts),
        )

    for _tid, emoji, text, order in DEFAULT_MESSAGE_TEMPLATES:
        await db.conn.execute(
            """
            INSERT INTO message_templates (id, family_id, emoji, text, sort_order)
            VALUES (?, ?, ?, ?, ?)
            """,
            (f"tpl_{uuid.uuid4().hex[:8]}", family_id, emoji, text, order),
        )

    for _rid, title, icon, desc, cost, rtype, mins, sort_ord in DEFAULT_REWARD_ITEMS:
        await db.conn.execute(
            """
            INSERT INTO reward_items (
                id, family_id, title, icon, description, star_cost, reward_type,
                minutes_value, child_id, enabled, sort_order, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, '', 1, ?, ?)
            """,
            (f"rw_{uuid.uuid4().hex[:8]}", family_id, title, icon, desc, cost, rtype, mins, sort_ord, ts),
        )

    await db.conn.commit()


async def sweep_expired_families(db: Any) -> int:
    today_s = today_str(db.settings.timezone)
    cur = await db.conn.execute(
        """
        UPDATE families
        SET status = 'expired'
        WHERE status = 'active'
          AND expires_at IS NOT NULL
          AND expires_at != ''
          AND substr(expires_at, 1, 10) < ?
        """,
        (today_s,),
    )
    affected = cur.rowcount if cur.rowcount is not None and cur.rowcount >= 0 else 0
    await cur.close()
    if affected:
        await db.conn.commit()
    return affected
