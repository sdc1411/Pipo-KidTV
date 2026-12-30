from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import secrets
import time
import uuid
from datetime import timedelta
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Body, HTTPException, Query, Request, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.api.analytics_system import verify_apk_share_sig
from app.api.profiles import serialize_profile
from app.audit import actor_label, audit_from_principal
from app.db.database import LOCKED_PACKAGES, OWNER_FAMILY_ID, is_allowed_by_default
from app.integrations.bot_manager import is_family_active
from app.integrations.web_push import notify_web_push
from app.licensing import build_tv_license_payload, ensure_quota
from app.quiz.badges import compute_badges_for_children
from app.quiz.engine import (
    add_app_used_seconds,
    add_used_seconds,
    compute_daily_limit_min,
    generate_quiz_pack,
    get_or_create_daily_usage,
    has_completed_quiz_today,
    record_quiz_completion,
)
from app.security import (
    ActiveFamilyDep,
    ParentDep,
    ParentOrTvDep,
    Principal,
    TvDep,
    hash_device_token,
    verify_secret,
)
from app.services import (
    grant_bonus_minutes,
    notify_parents,
    redeem_child_stars,
    redeem_reward_item,
    run_in_background,
    send_adult_mode_command,
    send_lock_command,
    send_standby_command,
)
from app.timeutil import now_iso, now_local, today_str

control_router = APIRouter(prefix="/api/control", tags=["control"], dependencies=[ParentDep])
devices_router = APIRouter(prefix="/api/devices", tags=["devices"], dependencies=[ParentDep])
tv_router = APIRouter(prefix="/api/tv", tags=["tv"])


class DeviceTargetBody(BaseModel):
    device_id: str | None = None


class DeviceCreateBody(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    device_type: Literal["tv", "phone", "tablet"] = "phone"
    ip_address: str = Field(default="", max_length=64)


class DevicePatchBody(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=60)
    device_type: Literal["tv", "phone", "tablet"] | None = None
    ip_address: str | None = Field(default=None, max_length=64)


class AddMinutesBody(BaseModel):
    child_id: str
    minutes: int = Field(ge=1, le=240)


class AdultModeBody(BaseModel):
    enabled: bool
    duration_min: int | None = Field(default=120, ge=5, le=720)
    device_id: str | None = None


class VerifyPinBody(BaseModel):
    pin: str = Field(min_length=4, max_length=6)
    child_id: str | None = None


class QuizStartBody(BaseModel):
    child_id: str
    count: int | None = Field(default=None, ge=1, le=50)
    exclude_ids: list[str] = Field(default_factory=list)
    subject_id: str | None = None


class UnlockDirectBody(BaseModel):
    child_id: str


class QuizAttemptItem(BaseModel):
    question_id: str = ""
    subject_id: str = "math"
    topic: str = ""
    is_correct: bool
    is_makeup: bool = False


class QuizCompleteBody(BaseModel):
    child_id: str
    results: list[QuizAttemptItem]
    grant_session: bool = True
    earn_bonus: bool = False
    base_goal: int | None = Field(default=None, ge=1, le=50)
    submission_id: str | None = Field(default=None, max_length=64)


class PairDeviceBody(BaseModel):
    code: str = Field(min_length=4, max_length=16)


class RedeemStarsBody(BaseModel):
    child_id: str


class RedeemRewardBody(BaseModel):
    child_id: str
    reward_id: str


class OvertimeCreateBody(BaseModel):
    child_id: str
    requested_minutes: int = Field(ge=1, le=120)
    reason: str = Field(default="", max_length=200)


class HeartbeatBody(BaseModel):
    mode: str = Field(
        default="lock",
        pattern="^(lock|quiz|quiz_summary|reward_store|watch|timeout|bedtime|adult)$",
    )
    active_child_id: str | None = None
    active_app_package: str | None = None
    active_app_label: str | None = None
    used_delta_sec: int = Field(default=0, ge=0, le=300)
    app_delta_sec: int = Field(default=0, ge=0, le=300)
    session_remaining_sec: int = Field(default=0, ge=0)
    adult_mode: bool = False
    apk_version: str | None = None
    device_type: Literal["tv", "phone", "tablet"] | None = None
    accessibility_enabled: bool | None = None
    overlay_enabled: bool | None = None
    usage_stats_enabled: bool | None = None


class UsageReportBody(BaseModel):
    report_id: str = Field(min_length=8, max_length=64)
    child_id: str
    date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    seconds: int = Field(ge=1, le=86400)


class AppSyncItem(BaseModel):
    package_name: str = Field(min_length=1, max_length=200)
    label: str = Field(min_length=1, max_length=100)


class AppSyncBody(BaseModel):
    apps: list[AppSyncItem]


async def _merged_devices(db: Any, hub: Any, family_id: str) -> list[dict[str, Any]]:
    rows = await db.fetch_all(
        """
        SELECT id, name, device_type, ip_address, apk_version, is_default, last_seen_at, created_at
        FROM devices
        WHERE family_id = ?
        ORDER BY is_default DESC, created_at ASC
        """,
        (family_id,),
    )
    out: list[dict[str, Any]] = []
    for r in rows:
        did = r["id"]
        live = hub.device_states.get(did, {})
        out.append(
            {
                "id": did,
                "name": r["name"],
                "device_type": r["device_type"],
                "ip_address": r["ip_address"] or "",
                "is_default": bool(r["is_default"]),
                "online": bool(live.get("online", False)),
                "mode": live.get("mode", "lock"),
                "active_child_id": live.get("active_child_id"),
                "active_child_name": live.get("active_child_name"),
                "active_app_package": live.get("active_app_package"),
                "active_app_label": live.get("active_app_label") or "Chưa mở ứng dụng",
                "session_remaining_sec": int(live.get("session_remaining_sec", 0) or 0),
                "adult_mode": bool(live.get("adult_mode", False)),
                "adult_expires_at": live.get("adult_expires_at"),
                "apk_version": live.get("apk_version") or r["apk_version"],
                "accessibility_enabled": live.get("accessibility_enabled"),
                "overlay_enabled": live.get("overlay_enabled"),
                "usage_stats_enabled": live.get("usage_stats_enabled"),
                "last_heartbeat_at": live.get("last_heartbeat_at"),
                "last_seen_at": r["last_seen_at"],
                "created_at": r["created_at"],
            }
        )
    return out


# ==================== DEVICES ROUTES ====================

@devices_router.get("")
async def list_devices(request: Request) -> dict:
    fam_id = request.state.family_id
    items = await _merged_devices(request.app.state.db, request.app.state.hub, fam_id)
    return {"devices": items}


@devices_router.post("", status_code=status.HTTP_201_CREATED, dependencies=[ActiveFamilyDep])
async def create_device(body: DeviceCreateBody, request: Request) -> dict:
    db = request.app.state.db
    hub = request.app.state.hub
    fam_id = request.state.family_id
    await ensure_quota(db, fam_id, "devices")
    did = f"dev_{uuid.uuid4().hex[:8]}"
    token = secrets.token_urlsafe(24)
    ts = now_iso(db.settings.timezone)
    await db.execute(
        """
        INSERT INTO devices (id, family_id, name, device_type, token_hash, token_enc, ip_address, is_default, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?)
        """,
        (
            did,
            fam_id,
            body.name.strip(),
            body.device_type,
            hash_device_token(token),
            db.encrypt_value(token),
            body.ip_address.strip(),
            ts,
        ),
    )
    hub._ensure_device_state(did, body.name.strip(), body.device_type, family_id=fam_id)
    await hub.broadcast_to_parents(
        "live_update", hub.snapshot_live(family_id=fam_id), family_id=fam_id
    )
    items = await _merged_devices(db, hub, fam_id)
    created = next(d for d in items if d["id"] == did)
    return {**created, "device_token": token}


@devices_router.patch("/{device_id}", dependencies=[ActiveFamilyDep])
async def update_device(device_id: str, body: DevicePatchBody, request: Request) -> dict:
    db = request.app.state.db
    hub = request.app.state.hub
    fam_id = request.state.family_id
    existing = await db.fetch_one(
        "SELECT * FROM devices WHERE id = ? AND family_id = ?", (device_id, fam_id)
    )
    if not existing:
        raise HTTPException(status_code=404, detail="Không tìm thấy thiết bị.")
    data = body.model_dump(exclude_unset=True, exclude_none=True)
    if "name" in data:
        data["name"] = str(data["name"]).strip()
    if "ip_address" in data:
        data["ip_address"] = str(data["ip_address"]).strip()
    if data:
        set_clause = ", ".join(f"{k} = ?" for k in data)
        await db.execute(
            f"UPDATE devices SET {set_clause} WHERE id = ? AND family_id = ?",
            (*data.values(), device_id, fam_id),
        )
        if device_id in hub.device_states:
            if "name" in data:
                hub.device_states[device_id]["device_name"] = data["name"]
            if "device_type" in data:
                hub.device_states[device_id]["device_type"] = data["device_type"]
        await hub.broadcast_to_parents(
            "live_update", hub.snapshot_live(family_id=fam_id), family_id=fam_id
        )
    items = await _merged_devices(db, hub, fam_id)
    return next(d for d in items if d["id"] == device_id)


@devices_router.delete("/{device_id}", dependencies=[ActiveFamilyDep])
async def delete_device(device_id: str, request: Request) -> dict:
    db = request.app.state.db
    hub = request.app.state.hub
    fam_id = request.state.family_id
    existing = await db.fetch_one(
        "SELECT * FROM devices WHERE id = ? AND family_id = ?", (device_id, fam_id)
    )
    if not existing:
        raise HTTPException(status_code=404, detail="Không tìm thấy thiết bị.")
    if existing["is_default"]:
        raise HTTPException(status_code=400, detail="Không thể xóa thiết bị TV mặc định của hệ thống.")
    await hub.close_device(device_id)
    hub.drop_device_state(device_id)
    await db.execute("DELETE FROM devices WHERE id = ? AND family_id = ?", (device_id, fam_id))
    await hub.broadcast_to_parents(
        "live_update", hub.snapshot_live(family_id=fam_id), family_id=fam_id
    )
    return {"ok": True}


@devices_router.get("/{device_id}/token")
async def get_device_token(device_id: str, request: Request) -> dict:
    db = request.app.state.db
    fam_id = request.state.family_id
    row = await db.fetch_one(
        "SELECT id, token_enc, is_default FROM devices WHERE id = ? AND family_id = ?",
        (device_id, fam_id),
    )
    if not row:
        raise HTTPException(status_code=404, detail="Không tìm thấy thiết bị.")
    tok = db.decrypt_value(str(row["token_enc"] or ""))
    if not tok and row["is_default"] and fam_id == OWNER_FAMILY_ID:
        tok = request.app.state.tv_token
    return {"device_id": device_id, "device_token": tok}


@devices_router.post("/{device_id}/rotate-token", dependencies=[ActiveFamilyDep])
async def rotate_device_token(device_id: str, request: Request) -> dict:
    db = request.app.state.db
    hub = request.app.state.hub
    fam_id = request.state.family_id
    row = await db.fetch_one(
        "SELECT * FROM devices WHERE id = ? AND family_id = ?", (device_id, fam_id)
    )
    if not row:
        raise HTTPException(status_code=404, detail="Không tìm thấy thiết bị.")
    new_token = secrets.token_urlsafe(24)
    await db.execute(
        "UPDATE devices SET token_hash = ?, token_enc = ? WHERE id = ? AND family_id = ?",
        (hash_device_token(new_token), db.encrypt_value(new_token), device_id, fam_id),
    )
    if row["is_default"] and fam_id == OWNER_FAMILY_ID:
        await db.set_setting("tv_token", new_token)
        request.app.state.tv_token = new_token
    await hub.close_device(device_id)
    await hub.broadcast_to_parents(
        "live_update", hub.snapshot_live(family_id=fam_id), family_id=fam_id
    )
    return {"device_id": device_id, "device_token": new_token}


@devices_router.post("/{device_id}/pairing-code", dependencies=[ActiveFamilyDep])
async def create_device_pairing_code(device_id: str, request: Request) -> dict:
    db = request.app.state.db
    fam_id = request.state.family_id
    row = await db.fetch_one(
        "SELECT id, name, device_type FROM devices WHERE id = ? AND family_id = ?",
        (device_id, fam_id),
    )
    if not row:
        raise HTTPException(status_code=404, detail="Không tìm thấy thiết bị.")

    code = f"{secrets.randbelow(1_000_000):06d}"
    tz_name = db.settings.timezone
    now_dt = now_local(tz_name)
    created_at = now_dt.isoformat(timespec="seconds")
    expires_at = (now_dt + timedelta(minutes=5)).isoformat(timespec="seconds")

    await db.conn.execute(
        "DELETE FROM device_pairing_codes WHERE device_id = ? AND family_id = ? AND used_at IS NULL",
        (device_id, fam_id),
    )
    await db.conn.execute(
        """
        INSERT INTO device_pairing_codes (code_hash, family_id, device_id, expires_at, used_at, created_at)
        VALUES (?, ?, ?, ?, NULL, ?)
        """,
        (hash_device_token(code), fam_id, device_id, expires_at, created_at),
    )
    await db.conn.commit()
    pub_url = (await db.get_setting("public_base_url", "")).strip().rstrip("/")
    return {
        "device_id": row["id"],
        "device_name": row["name"],
        "device_type": row["device_type"],
        "code": code,
        "expires_at": expires_at,
        "expires_in_sec": 300,
        "server_url": pub_url or f"http://{db.settings.lan_host}:{db.settings.http_port}",
    }


# ==================== PARENT CONTROL ROUTES ====================

@control_router.get("/live")
async def get_live_status(request: Request) -> dict:
    db = request.app.state.db
    hub = request.app.state.hub
    fam_id = request.state.family_id
    state = hub.snapshot_live(family_id=fam_id)
    state["devices"] = await _merged_devices(db, hub, fam_id)
    state["online_devices_count"] = sum(1 for d in state["devices"] if d["online"])
    pending = await db.fetch_one(
        "SELECT COUNT(*) AS c FROM overtime_requests WHERE family_id = ? AND status = 'pending'",
        (fam_id,),
    )
    state["pending_overtime_count"] = int(pending["c"]) if pending else 0
    return state


async def _verify_family_device_if_given(db: Any, family_id: str, device_id: str | None) -> str | None:
    clean_id = (device_id or "").strip() or None
    if clean_id:
        row = await db.fetch_one(
            "SELECT id FROM devices WHERE id = ? AND family_id = ?", (clean_id, family_id)
        )
        if not row:
            raise HTTPException(status_code=404, detail="Không tìm thấy thiết bị.")
    return clean_id


@control_router.post("/lock", dependencies=[ActiveFamilyDep])
async def lock_tv(request: Request, body: DeviceTargetBody | None = Body(default=None)) -> dict:
    fam_id = request.state.family_id
    dev_id = await _verify_family_device_if_given(
        request.app.state.db, fam_id, body.device_id if body else None
    )
    sent = await send_lock_command(request.app.state, family_id=fam_id, device_id=dev_id)
    principal: Principal = request.state.principal
    await audit_from_principal(
        request.app.state.db,
        principal,
        category="control",
        action="lock",
        summary=f"{actor_label(principal)} khóa màn hình {'thiết bị ' + dev_id if dev_id else 'tất cả thiết bị'}",
        target_type="device",
        target_id=dev_id or "all",
    )
    return {"ok": True, "delivered_tv_clients": sent}


@control_router.post("/add-minutes", dependencies=[ActiveFamilyDep])
async def add_minutes(body: AddMinutesBody, request: Request) -> dict:
    fam_id = request.state.family_id
    child = await request.app.state.db.fetch_one(
        "SELECT id, name FROM child_profiles WHERE id = ? AND family_id = ? AND archived = 0",
        (body.child_id, fam_id),
    )
    if not child:
        raise HTTPException(status_code=404, detail="Không tìm thấy hồ sơ bé.")
    res = await grant_bonus_minutes(
        request.app.state, body.child_id, body.minutes, family_id=fam_id
    )
    principal: Principal = request.state.principal
    await audit_from_principal(
        request.app.state.db,
        principal,
        category="control",
        action="add_minutes",
        summary=f"{actor_label(principal)} cộng +{body.minutes} phút cho {child['name']}",
        target_type="child",
        target_id=body.child_id,
        meta={"minutes": body.minutes},
    )
    await request.app.state.hub.broadcast_to_parents(
        "config_updated", {"scope": "usage"}, family_id=fam_id
    )
    return {"ok": True, **res}


@control_router.post("/adult-mode", dependencies=[ActiveFamilyDep])
async def set_adult_mode(body: AdultModeBody, request: Request) -> dict:
    fam_id = request.state.family_id
    dev_id = await _verify_family_device_if_given(
        request.app.state.db, fam_id, body.device_id
    )
    res = await send_adult_mode_command(
        request.app.state,
        body.enabled,
        body.duration_min,
        family_id=fam_id,
        device_id=dev_id,
    )
    principal: Principal = request.state.principal
    await audit_from_principal(
        request.app.state.db,
        principal,
        category="control",
        action="adult_mode_on" if body.enabled else "adult_mode_off",
        summary=(
            f"{actor_label(principal)} bật chế độ Người lớn ({body.duration_min or 120} phút)"
            if body.enabled
            else f"{actor_label(principal)} tắt chế độ Người lớn"
        ),
        target_type="device",
        target_id=dev_id or "all",
    )
    return res


@control_router.post("/standby", dependencies=[ActiveFamilyDep])
async def standby_tv(request: Request, body: DeviceTargetBody | None = Body(default=None)) -> dict:
    fam_id = request.state.family_id
    dev_id = await _verify_family_device_if_given(
        request.app.state.db, fam_id, body.device_id if body else None
    )
    sent = await send_standby_command(request.app.state, family_id=fam_id, device_id=dev_id)
    principal: Principal = request.state.principal
    await audit_from_principal(
        request.app.state.db,
        principal,
        category="control",
        action="standby",
        summary=f"{actor_label(principal)} đưa TV về chế độ chờ",
        target_type="device",
        target_id=dev_id or "all",
    )
    return {"ok": True, "delivered_tv_clients": sent}


@control_router.post("/trigger-update", dependencies=[ActiveFamilyDep])
async def trigger_tv_update(
    request: Request, body: DeviceTargetBody | None = Body(default=None)
) -> dict:
    fam_id = request.state.family_id
    dev_id = await _verify_family_device_if_given(
        request.app.state.db, fam_id, body.device_id if body else None
    )
    apk_path: Path = request.app.state.db.settings.apk_dir / "pipo-kidtv-tv.apk"
    if not apk_path.is_file():
        raise HTTPException(status_code=400, detail="Chưa có file APK phát hành trên server.")
    sent = await request.app.state.hub.broadcast_to_tv(
        "control_command",
        {"command": "install_update"},
        family_id=fam_id,
        device_id=dev_id,
    )
    return {"ok": True, "delivered_tv_clients": sent}


@control_router.get("/apps")
async def list_tv_apps(request: Request) -> dict:
    fam_id = getattr(request.state, "family_id", OWNER_FAMILY_ID)
    rows = await request.app.state.db.fetch_all(
        "SELECT * FROM tv_apps WHERE family_id = ? ORDER BY is_system_locked DESC, label ASC",
        (fam_id,),
    )
    for r in rows:
        r["is_system_locked"] = bool(r["is_system_locked"])
    return {"apps": rows}


# ==================== TV DEVICE ROUTES (require X-TV-Token) ====================


@tv_router.post("/pair")
async def tv_pair_with_code(body: PairDeviceBody, request: Request) -> dict:
    client_ip = request.client.host if request.client else "unknown"
    limiter = request.app.state.pair_limiter
    if limiter.is_blocked(client_ip):
        wait = limiter.retry_after_sec(client_ip)
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Nhập sai mã ghép nối quá nhiều lần. Vui lòng thử lại sau {wait} giây.",
            headers={"Retry-After": str(wait)},
        )

    clean_code = "".join(ch for ch in body.code if ch.isdigit())
    if len(clean_code) != 6:
        limiter.record_failure(client_ip)
        raise HTTPException(status_code=400, detail="Mã ghép nối phải gồm đúng 6 chữ số.")

    db = request.app.state.db
    now_str = now_iso(db.settings.timezone)
    code_hash = hash_device_token(clean_code)
    cur = await db.conn.execute(
        """
        UPDATE device_pairing_codes
        SET used_at = ?
        WHERE code_hash = ? AND used_at IS NULL AND expires_at >= ?
        """,
        (now_str, code_hash, now_str),
    )
    claimed = cur.rowcount == 1
    await cur.close()
    await db.conn.commit()
    if not claimed:
        limiter.record_failure(client_ip)
        raise HTTPException(status_code=400, detail="Mã ghép nối không đúng hoặc đã hết hạn.")

    pair_row = await db.fetch_one(
        "SELECT device_id FROM device_pairing_codes WHERE code_hash = ?", (code_hash,)
    )
    dev_row = (
        await db.fetch_one(
            "SELECT id, name, device_type, token_enc, is_default FROM devices WHERE id = ?",
            (pair_row["device_id"],),
        )
        if pair_row
        else None
    )
    if not dev_row:
        raise HTTPException(status_code=404, detail="Không tìm thấy thiết bị tương ứng.")

    token = db.decrypt_value(str(dev_row["token_enc"] or ""))
    if not token and dev_row["is_default"]:
        token = request.app.state.tv_token
    if not token:
        raise HTTPException(status_code=500, detail="Không đọc được token thiết bị.")

    limiter.reset(client_ip)
    return {
        "ok": True,
        "device_id": dev_row["id"],
        "device_name": dev_row["name"],
        "device_type": dev_row["device_type"],
        "device_token": token,
    }


@tv_router.get("/bootstrap", dependencies=[TvDep])
async def tv_bootstrap(request: Request) -> dict:
    db = request.app.state.db
    fam_id = request.state.family_id
    settings = await db.get_all_family_settings(fam_id)
    if fam_id == OWNER_FAMILY_ID and not settings:
        settings = await db.get_all_settings()
    profiles_rows = await db.fetch_all(
        "SELECT * FROM child_profiles WHERE family_id = ? AND archived = 0 ORDER BY sort_order, created_at",
        (fam_id,),
    )
    profiles = [await serialize_profile(db, r, include_pin_hash=True) for r in profiles_rows]
    badges_by_child = await compute_badges_for_children(db, profiles)
    for p in profiles:
        b_list = badges_by_child.get(p["id"], [])
        p["badges"] = b_list
        p["badges_unlocked"] = sum(1 for b in b_list if b["unlocked"])
    subjects = await db.fetch_all(
        "SELECT * FROM subjects WHERE family_id IS NULL OR family_id = ? ORDER BY sort_order, created_at",
        (fam_id,),
    )
    for s in subjects:
        s["tts_enabled"] = bool(s["tts_enabled"])
        s["is_builtin"] = bool(s["is_builtin"])
        s["has_generator"] = bool(s["has_generator"])

    # Small offline fallback pack per profile so TV keeps working if LAN drops
    offline_questions: dict[str, list[dict[str, Any]]] = {}
    for p in profiles:
        offline_questions[p["id"]] = await generate_quiz_pack(
            db, p["id"], count=18, family_id=fam_id
        )

    reward_rows = await db.fetch_all(
        "SELECT * FROM reward_items WHERE family_id = ? AND enabled = 1 ORDER BY sort_order ASC, created_at ASC",
        (fam_id,),
    )
    rewards = [
        {
            "id": r["id"],
            "title": r["title"],
            "icon": r["icon"],
            "description": r.get("description") or "",
            "star_cost": int(r["star_cost"]),
            "reward_type": r["reward_type"],
            "minutes_value": int(r.get("minutes_value") or 0),
            "child_id": r.get("child_id") or "",
            "enabled": bool(r["enabled"]),
            "sort_order": int(r.get("sort_order") or 0),
        }
        for r in reward_rows
    ]
    recent_redemptions = await db.fetch_all(
        """
        SELECT id, child_id, reward_id, device_id, reward_title, reward_icon,
               reward_type, star_cost, minutes_value, status, created_at, decided_at
        FROM reward_redemptions
        WHERE family_id = ?
        ORDER BY created_at DESC
        LIMIT 30
        """,
        (fam_id,),
    )

    fam_row = await db.fetch_one(
        "SELECT id, name, status, expires_at FROM families WHERE id = ?", (fam_id,)
    )
    return {
        "server_time": now_iso(db.settings.timezone),
        "license": build_tv_license_payload(fam_row, today_str(db.settings.timezone)),
        "profiles": profiles,
        "subjects": subjects,
        "rewards": rewards,
        "recent_redemptions": recent_redemptions,
        "settings": {
            "warn1_min": int(settings.get("warn1_min", "5")),
            "warn2_min": int(settings.get("warn2_min", "1")),
            "show_mini_timer": settings.get("show_mini_timer", "true").lower() == "true",
            "tts_warning": settings.get("tts_warning", "true").lower() == "true",
            "sfx_enabled": settings.get("sfx_enabled", "true").lower() == "true",
            "tts_read_questions": settings.get("tts_read_questions", "true").lower() == "true",
            "tts_read_explain": settings.get("tts_read_explain", "true").lower() == "true",
            "standby_sec": int(settings.get("standby_sec", "60")),
            "hdmi_cec_enabled": settings.get("hdmi_cec_enabled", "true").lower() == "true",
            "adult_auto_lock": settings.get("adult_auto_lock", "120"),
            "parent_pin_hash": settings.get("parent_pin_hash", ""),
            "parent_pin_length": int(settings.get("parent_pin_length", "0") or 0),
        },
        "offline_questions": offline_questions,
    }


@tv_router.post("/verify-pin", dependencies=[TvDep])
async def tv_verify_pin(body: VerifyPinBody, request: Request) -> dict:
    db = request.app.state.db
    fam_id = request.state.family_id
    dev_id = getattr(request.state, "device_id", "dev_default")
    limiter = request.app.state.pin_limiter
    scope_key = f"{fam_id}:child:{body.child_id}" if body.child_id else f"{fam_id}:parent"
    if limiter.is_blocked(scope_key):
        wait = limiter.retry_after_sec(scope_key)
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Nhập sai mã PIN quá 5 lần. Vui lòng thử lại sau {wait} giây.",
            headers={"Retry-After": str(wait)},
        )

    if body.child_id:
        child = await db.fetch_one(
            "SELECT name, child_pin_enabled, child_pin FROM child_profiles WHERE id = ? AND family_id = ? AND archived = 0",
            (body.child_id, fam_id),
        )
        if not child:
            raise HTTPException(status_code=404, detail="Không tìm thấy hồ sơ bé.")
        if not child["child_pin_enabled"]:
            return {"ok": True, "scope": "child"}
        stored_pin = str(child["child_pin"] or "")
        ok = (
            verify_secret(body.pin, stored_pin)
            if stored_pin.startswith("pbkdf2_sha256$")
            else hmac.compare_digest(body.pin, stored_pin)
        )
        if ok:
            limiter.reset(scope_key)
        else:
            limiter.record_failure(scope_key)
            if limiter.is_blocked(scope_key):
                notify_parents(
                    request.app.state,
                    f"🚨 Cảnh báo: Đã có 5 lần nhập sai mã PIN riêng của {child['name']} trên TV! Bàn phím PIN đã tạm khóa 60 giây.",
                    "🚨 Cảnh báo PIN trên TV",
                    f"Nhập sai PIN của {child['name']} 5 lần liên tiếp",
                    family_id=fam_id,
                )
        return {"ok": ok, "scope": "child"}

    stored_hash = await db.get_family_setting(fam_id, "parent_pin_hash", "")
    if not stored_hash and fam_id == OWNER_FAMILY_ID:
        stored_hash = await db.get_setting("parent_pin_hash", "")
    ok = verify_secret(body.pin, stored_hash)
    if ok:
        limiter.reset(scope_key)
        if await db.get_family_setting(fam_id, "parent_pin_length", "0") != str(len(body.pin)):
            await db.set_family_setting(fam_id, "parent_pin_length", str(len(body.pin)))
            if fam_id == OWNER_FAMILY_ID:
                await db.set_setting("parent_pin_length", str(len(body.pin)))
        live = request.app.state.hub.update_live(
            family_id=fam_id, device_id=dev_id, mode="adult", adult_mode=True
        )
        await request.app.state.hub.broadcast_to_parents("live_update", live, family_id=fam_id)
    else:
        limiter.record_failure(scope_key)
        if limiter.is_blocked(scope_key):
            notify_parents(
                request.app.state,
                "🚨 Cảnh báo: Đã có 5 lần nhập sai mã PIN Bố Mẹ trên TV! Bàn phím PIN đã tạm khóa 60 giây.",
                "🚨 Cảnh báo PIN trên TV",
                "Nhập sai PIN Bố Mẹ 5 lần liên tiếp",
                family_id=fam_id,
            )
    return {"ok": ok, "scope": "parent"}


@tv_router.post("/unlock-direct", dependencies=[TvDep])
async def tv_unlock_direct(body: UnlockDirectBody, request: Request) -> dict:
    db = request.app.state.db
    fam_id = request.state.family_id
    profile = await db.fetch_one(
        "SELECT * FROM child_profiles WHERE id = ? AND family_id = ? AND archived = 0",
        (body.child_id, fam_id),
    )
    if not profile:
        raise HTTPException(status_code=404, detail="Không tìm thấy hồ sơ bé.")
    needs_quiz = bool(profile.get("require_quiz_to_unlock", 1))
    if needs_quiz and profile["unlock_mode"] == "daily":
        # "1 lần đầu ngày": one finished quiz opens the TV for the rest of the day
        needs_quiz = not await has_completed_quiz_today(db, body.child_id)
    if needs_quiz:
        raise HTTPException(
            status_code=400,
            detail="Hồ sơ này đang bật yêu cầu làm bài tập.",
        )

    tz_name = db.settings.timezone
    now_dt = now_local(tz_name)
    today = today_str(tz_name)
    usage = await get_or_create_daily_usage(db, body.child_id, today)
    daily_limit_min = compute_daily_limit_min(profile, usage, tz_name)
    remaining_daily_sec = max(0, daily_limit_min * 60 - int(usage["used_seconds"]))

    if remaining_daily_sec <= 0:
        return {
            "child_id": body.child_id,
            "child_name": profile["name"],
            "granted_minutes": 0,
            "granted_seconds": 0,
            "remaining_daily_minutes": 0,
            "out_of_quota": True,
        }

    granted_sec = (
        remaining_daily_sec
        if profile["unlock_mode"] == "daily"
        else min(remaining_daily_sec, int(profile["session_duration_min"]) * 60)
    )
    session_expires_at = (now_dt + timedelta(seconds=granted_sec)).isoformat(timespec="seconds")
    await db.conn.execute(
        """
        UPDATE daily_usage
        SET sessions_unlocked = sessions_unlocked + 1,
            session_expires_at = ?
        WHERE date_str = ? AND child_id = ?
        """,
        (session_expires_at, today, body.child_id),
    )
    await db.conn.commit()

    result = {
        "child_id": body.child_id,
        "child_name": profile["name"],
        "granted_minutes": granted_sec // 60,
        "granted_seconds": granted_sec,
        "remaining_daily_minutes": remaining_daily_sec // 60,
        "session_expires_at": session_expires_at,
        "out_of_quota": False,
        "mode": "direct",
    }
    hub = request.app.state.hub
    dev_id = getattr(request.state, "device_id", "dev_default")
    live = hub.update_live(
        family_id=fam_id,
        device_id=dev_id,
        mode="watch",
        active_child_id=body.child_id,
        active_child_name=profile["name"],
        session_remaining_sec=granted_sec,
    )
    await hub.broadcast_to_parents("tv_unlocked", result, family_id=fam_id)
    await hub.broadcast_to_parents("live_update", live, family_id=fam_id)
    if profile["notify_on_unlock"]:
        why = "đã làm bài hôm nay" if profile.get("require_quiz_to_unlock", 1) else "không cần làm bài"
        notify_parents(
            request.app.state,
            f"📺 {profile['name']} vừa mở TV trực tiếp ({why}, mở {result['granted_minutes']} phút).",
            "Pipo KidTV",
            f"{profile['name']} vừa mở TV trực tiếp ({result['granted_minutes']} phút)",
            family_id=fam_id,
        )
    return result


@tv_router.post("/quiz/start", dependencies=[TvDep])
async def tv_quiz_start(body: QuizStartBody, request: Request) -> dict:
    db = request.app.state.db
    fam_id = request.state.family_id
    try:
        questions = await generate_quiz_pack(
            db,
            body.child_id,
            count=body.count,
            exclude_ids=body.exclude_ids,
            subject_id=body.subject_id,
            family_id=fam_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"child_id": body.child_id, "questions": questions}


@tv_router.post("/quiz/complete", dependencies=[TvDep])
async def tv_quiz_complete(body: QuizCompleteBody, request: Request) -> dict:
    db = request.app.state.db
    fam_id = request.state.family_id
    before_row = await db.fetch_one(
        "SELECT id, stars, streak FROM child_profiles WHERE id = ? AND family_id = ? AND archived = 0",
        (body.child_id, fam_id),
    )
    if not before_row:
        raise HTTPException(status_code=404, detail="Không tìm thấy hồ sơ bé.")
    before_badges = (await compute_badges_for_children(db, [before_row])).get(body.child_id, [])
    before_unlocked: set[str] = {b["id"] for b in before_badges if b["unlocked"]}

    try:
        result = await record_quiz_completion(
            db,
            body.child_id,
            [r.model_dump() for r in body.results],
            grant_session=body.grant_session,
            earn_bonus=body.earn_bonus,
            base_goal=body.base_goal,
            submission_id=body.submission_id,
            family_id=fam_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    if result.get("duplicate"):
        return result

    after_row = await db.fetch_one(
        "SELECT id, stars, streak FROM child_profiles WHERE id = ? AND family_id = ? AND archived = 0",
        (body.child_id, fam_id),
    )
    if after_row:
        after_badges = (await compute_badges_for_children(db, [after_row])).get(body.child_id, [])
        result["badges"] = after_badges
        result["newly_unlocked_badges"] = [
            b for b in after_badges if b["unlocked"] and b["id"] not in before_unlocked
        ]
    else:
        result["badges"] = []
        result["newly_unlocked_badges"] = []

    profile = await db.fetch_one(
        "SELECT notify_on_unlock FROM child_profiles WHERE id = ? AND family_id = ?",
        (body.child_id, fam_id),
    )
    hub = request.app.state.hub
    dev_id = getattr(request.state, "device_id", "dev_default")
    if not body.grant_session:
        # Study-for-stars mode: keep device in lock/study state (do not show timeout or unlock TV).
        live = hub.update_live(
            family_id=fam_id,
            device_id=dev_id,
            mode="lock",
            active_child_id=body.child_id,
            active_child_name=result["child_name"],
            session_remaining_sec=0,
        )
        await hub.broadcast_to_parents("config_updated", {"scope": "rewards"}, family_id=fam_id)
        await hub.broadcast_to_parents("config_updated", {"scope": "profiles"}, family_id=fam_id)
        await hub.broadcast_to_parents("live_update", live, family_id=fam_id)
        notify_parents(
            request.app.state,
            (
                f"⭐ {result['child_name']} vừa làm bài tích sao: "
                f"+{result['stars_earned']} ⭐ ({result['correct_count']}/{result['total_count']} câu đúng)."
            ),
            "Pipo KidTV",
            f"{result['child_name']} tích +{result['stars_earned']} ⭐",
            family_id=fam_id,
        )
        return result
    if result["granted_seconds"] <= 0:
        # Quota is used up: stars are still earned, but the TV was not unlocked.
        live = hub.update_live(
            family_id=fam_id,
            device_id=dev_id,
            mode="timeout",
            active_child_id=body.child_id,
            active_child_name=result["child_name"],
            session_remaining_sec=0,
        )
        await hub.broadcast_to_parents("config_updated", {"scope": "usage"}, family_id=fam_id)
        await hub.broadcast_to_parents("config_updated", {"scope": "rewards"}, family_id=fam_id)
        await hub.broadcast_to_parents("live_update", live, family_id=fam_id)
        return result

    live = hub.update_live(
        family_id=fam_id,
        device_id=dev_id,
        mode="watch",
        active_child_id=body.child_id,
        active_child_name=result["child_name"],
        session_remaining_sec=result["granted_seconds"],
    )
    await hub.broadcast_to_parents("tv_unlocked", result, family_id=fam_id)
    await hub.broadcast_to_parents("config_updated", {"scope": "rewards"}, family_id=fam_id)
    await hub.broadcast_to_parents("live_update", live, family_id=fam_id)
    if profile and profile["notify_on_unlock"]:
        earned_min = int(result.get("earned_bonus_minutes", 0))
        if earned_min > 0:
            quiz_msg = f"📝 {result['child_name']} vừa làm thêm bài tập đổi +{earned_min} phút thưởng ({result['correct_count']}/{result['total_count']} câu đúng, +{result['stars_earned']} ⭐)."
            push_body = f"{result['child_name']} làm thêm bài tập đổi +{earned_min} phút"
        else:
            quiz_msg = f"📺 {result['child_name']} vừa mở khóa TV ({result['correct_count']}/{result['total_count']} câu đúng, +{result['stars_earned']} ⭐, mở {result['granted_minutes']} phút)."
            push_body = f"{result['child_name']} vừa mở khóa TV ({result['granted_minutes']} phút)"
        notify_parents(request.app.state, quiz_msg, "Pipo KidTV", push_body, family_id=fam_id)
    return result


@tv_router.post("/redeem-stars", dependencies=[TvDep])
async def tv_redeem_stars(body: RedeemStarsBody, request: Request) -> dict:
    fam_id = request.state.family_id
    try:
        res = await redeem_child_stars(
            request.app.state, body.child_id, family_id=fam_id, notify_tv=False
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc).strip("'\"")) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    hub = request.app.state.hub
    dev_id = getattr(request.state, "device_id", "dev_default")
    live = hub.update_live(
        family_id=fam_id,
        device_id=dev_id,
        mode="watch",
        active_child_id=body.child_id,
        active_child_name=res["child_name"],
        session_remaining_sec=res["granted_seconds"],
    )
    await hub.broadcast_to_parents("config_updated", {"scope": "profiles"}, family_id=fam_id)
    await hub.broadcast_to_parents("live_update", live, family_id=fam_id)
    notify_parents(
        request.app.state,
        f"⭐ {res['child_name']} vừa đổi {res['stars_spent']} sao lấy +{res['minutes']} phút xem TV!",
        "Pipo KidTV",
        f"{res['child_name']} đổi {res['stars_spent']} sao (+{res['minutes']} phút)",
        family_id=fam_id,
    )
    return res


@tv_router.get("/rewards", dependencies=[TvDep])
async def tv_list_rewards(request: Request, child_id: str | None = None) -> dict:
    db = request.app.state.db
    fam_id = request.state.family_id
    cid = (child_id or "").strip()
    if cid:
        prof = await db.fetch_one(
            "SELECT stars FROM child_profiles WHERE id = ? AND family_id = ? AND archived = 0",
            (cid, fam_id),
        )
        if not prof:
            raise HTTPException(status_code=404, detail="Không tìm thấy hồ sơ bé.")
        rows = await db.fetch_all(
            """
            SELECT * FROM reward_items
            WHERE family_id = ? AND enabled = 1 AND (child_id = '' OR child_id = ?)
            ORDER BY sort_order ASC, created_at ASC
            """,
            (fam_id, cid),
        )
        redemptions = await db.fetch_all(
            """
            SELECT id, child_id, reward_id, device_id, reward_title, reward_icon,
                   reward_type, star_cost, minutes_value, status, created_at, decided_at
            FROM reward_redemptions
            WHERE family_id = ? AND child_id = ?
            ORDER BY created_at DESC
            LIMIT 30
            """,
            (fam_id, cid),
        )
        stars = int(prof["stars"])
    else:
        rows = await db.fetch_all(
            "SELECT * FROM reward_items WHERE family_id = ? AND enabled = 1 ORDER BY sort_order ASC, created_at ASC",
            (fam_id,),
        )
        redemptions = await db.fetch_all(
            """
            SELECT id, child_id, reward_id, device_id, reward_title, reward_icon,
                   reward_type, star_cost, minutes_value, status, created_at, decided_at
            FROM reward_redemptions
            WHERE family_id = ?
            ORDER BY created_at DESC
            LIMIT 30
            """,
            (fam_id,),
        )
        stars = 0

    items = [
        {
            "id": r["id"],
            "title": r["title"],
            "icon": r["icon"],
            "description": r.get("description") or "",
            "star_cost": int(r["star_cost"]),
            "reward_type": r["reward_type"],
            "minutes_value": int(r.get("minutes_value") or 0),
            "child_id": r.get("child_id") or "",
            "enabled": bool(r["enabled"]),
            "sort_order": int(r.get("sort_order") or 0),
        }
        for r in rows
    ]
    return {"items": items, "redemptions": redemptions, "stars": stars}


@tv_router.post("/rewards/redeem", dependencies=[TvDep])
async def tv_redeem_reward(body: RedeemRewardBody, request: Request) -> dict:
    fam_id = request.state.family_id
    dev_id = getattr(request.state, "device_id", "dev_default")
    try:
        res = await redeem_reward_item(
            request.app.state,
            body.child_id,
            body.reward_id,
            family_id=fam_id,
            device_id=dev_id,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc).strip("'\"")) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    hub = request.app.state.hub
    await hub.broadcast_to_parents("reward_redeemed", res, family_id=fam_id)
    await hub.broadcast_to_parents("config_updated", {"scope": "rewards"}, family_id=fam_id)
    await hub.broadcast_to_tv("config_updated", {"scope": "rewards"}, family_id=fam_id)
    if res["reward_type"] == "tv_minutes":
        msg = (
            f"🎁 {res['child_name']} vừa đổi {res['star_cost']} ⭐ lấy "
            f"{res['reward_icon']} {res['reward_title']} (đã cộng tự động)."
        )
        push_body = f"{res['child_name']} đổi {res['reward_title']} ({res['star_cost']} ⭐)"
        notify_parents(request.app.state, msg, "Pipo KidTV — Đổi quà", push_body, family_id=fam_id)
    else:
        push_body = f"{res['child_name']} xin đổi quà: {res['reward_title']} ({res['star_cost']} ⭐)"
        jobs = [
            notify_web_push(
                request.app.state.db, "Pipo KidTV — Đổi quà", push_body, family_id=fam_id
            ),
        ]
        if await is_family_active(request.app.state.db, fam_id):
            bm = request.app.state.bot_manager
            jobs.append(bm.get_telegram_worker(fam_id).notify_reward_redemption(res))
            jobs.append(bm.get_zalo_worker(fam_id).notify_reward_redemption(res))
        run_in_background(request.app.state, *jobs)
    return res


@tv_router.post("/overtime-request", dependencies=[TvDep], status_code=status.HTTP_201_CREATED)
async def tv_overtime_request(body: OvertimeCreateBody, request: Request) -> dict:
    db = request.app.state.db
    fam_id = request.state.family_id
    profile = await db.fetch_one(
        "SELECT * FROM child_profiles WHERE id = ? AND family_id = ? AND archived = 0",
        (body.child_id, fam_id),
    )
    if not profile:
        raise HTTPException(status_code=404, detail="Không tìm thấy hồ sơ bé.")

    today = today_str(db.settings.timezone)
    usage = await get_or_create_daily_usage(db, body.child_id, today)
    max_req = int(profile["max_overtime_per_day"])
    if max_req >= 0 and int(usage["overtime_requests_count"]) >= max_req:
        raise HTTPException(
            status_code=400,
            detail=f"Bé đã dùng hết {max_req} lượt xin thêm giờ hôm nay.",
        )

    req_id = f"ot_{uuid.uuid4().hex[:8]}"
    ts = now_iso(db.settings.timezone)
    dev_id = getattr(request.state, "device_id", "dev_default")
    dev_name = getattr(request.state, "device_name", "FPT Play 650")
    dev_type = getattr(request.state, "device_type", "tv")
    await db.conn.execute(
        """
        INSERT INTO overtime_requests (id, family_id, child_id, device_id, requested_minutes, reason, status, created_at)
        VALUES (?, ?, ?, ?, ?, ?, 'pending', ?)
        """,
        (req_id, fam_id, body.child_id, dev_id, body.requested_minutes, body.reason.strip(), ts),
    )
    await db.conn.execute(
        """
        UPDATE daily_usage
        SET overtime_requests_count = overtime_requests_count + 1
        WHERE date_str = ? AND child_id = ?
        """,
        (today, body.child_id),
    )
    await db.conn.commit()

    payload = {
        "id": req_id,
        "child_id": body.child_id,
        "child_name": profile["name"],
        "child_grade": profile["grade"],
        "device_id": dev_id,
        "device_name": dev_name,
        "device_type": dev_type,
        "requested_minutes": body.requested_minutes,
        "approved_minutes": None,
        "reason": body.reason.strip(),
        "status": "pending",
        "created_at": ts,
    }
    await request.app.state.hub.broadcast_to_parents("overtime_created", payload, family_id=fam_id)
    jobs = [
        notify_web_push(
            db,
            "🙏 Yêu cầu xin thêm giờ",
            f"{profile['name']} xin +{body.requested_minutes} phút: {body.reason.strip()}",
            family_id=fam_id,
        ),
    ]
    if await is_family_active(db, fam_id):
        bm = request.app.state.bot_manager
        jobs.append(bm.get_telegram_worker(fam_id).notify_overtime_request(payload))
        jobs.append(bm.get_zalo_worker(fam_id).notify_overtime_request(payload))
    run_in_background(request.app.state, *jobs)
    return payload


@tv_router.get("/overtime-request/{request_id}", dependencies=[TvDep])
async def tv_overtime_status(request_id: str, request: Request) -> dict:
    """Lets a waiting TV recover a decision it missed while its WebSocket was down."""
    row = await request.app.state.db.fetch_one(
        """
        SELECT id, child_id, requested_minutes, approved_minutes, status
        FROM overtime_requests WHERE id = ? AND family_id = ?
        """,
        (request_id, request.state.family_id),
    )
    if not row:
        raise HTTPException(status_code=404, detail="Không tìm thấy yêu cầu xin thêm giờ.")
    return row


@tv_router.post("/messages/{message_id}/ack", dependencies=[TvDep])
async def tv_ack_message(message_id: str, request: Request) -> dict:
    db = request.app.state.db
    fam_id = request.state.family_id
    dev_id = getattr(request.state, "device_id", "dev_default")
    existing = await db.fetch_one(
        "SELECT * FROM tv_messages WHERE id = ? AND family_id = ?", (message_id, fam_id)
    )
    if not existing:
        raise HTTPException(status_code=404, detail="Không tìm thấy tin nhắn.")
    ts = now_iso(db.settings.timezone)
    dev_state = request.app.state.hub.device_states.get(dev_id, {})
    acked_by = dev_state.get("active_child_name") or "Bé"
    await db.execute(
        "UPDATE tv_messages SET status = 'acked', acked_by = ?, acked_at = ? WHERE id = ? AND family_id = ?",
        (acked_by, ts, message_id, fam_id),
    )
    payload = {"id": message_id, "status": "acked", "acked_by": acked_by, "acked_at": ts}
    await request.app.state.hub.broadcast_to_parents("message_acked", payload, family_id=fam_id)
    ack_msg = f"✅ {acked_by} đã bấm OK xác nhận đọc tin nhắn: \"{existing['text']}\""
    notify_parents(request.app.state, ack_msg, family_id=fam_id)
    return payload


@tv_router.post("/heartbeat", dependencies=[TvDep])
async def tv_heartbeat(body: HeartbeatBody, request: Request) -> dict:
    db = request.app.state.db
    fam_id = request.state.family_id
    child_name = None
    remaining_daily_sec = None
    if body.active_child_id:
        p = await db.fetch_one(
            "SELECT * FROM child_profiles WHERE id = ? AND family_id = ?",
            (body.active_child_id, fam_id),
        )
        if p:
            child_name = p["name"]
            today = today_str(db.settings.timezone)
            usage = await get_or_create_daily_usage(db, body.active_child_id, today)
            if body.used_delta_sec > 0 and not body.adult_mode and body.mode == "watch":
                usage = await add_used_seconds(db, body.active_child_id, today, body.used_delta_sec)
            app_sec = body.app_delta_sec if body.app_delta_sec > 0 else body.used_delta_sec
            if (
                app_sec > 0
                and not body.adult_mode
                and body.mode == "watch"
                and body.active_app_package
            ):
                await add_app_used_seconds(
                    db,
                    body.active_child_id,
                    today,
                    body.active_app_package,
                    body.active_app_label or body.active_app_package,
                    app_sec,
                )
            daily_limit = compute_daily_limit_min(p, usage, db.settings.timezone)
            remaining_daily_sec = max(0, daily_limit * 60 - int(usage["used_seconds"]))

    hub = request.app.state.hub
    dev_id = getattr(request.state, "device_id", "dev_default")
    dev_name = getattr(request.state, "device_name", "FPT Play 650")
    dev_type = body.device_type or getattr(request.state, "device_type", "tv")
    ts_hb = now_iso(db.settings.timezone)
    await db.execute(
        """
        UPDATE devices
        SET last_seen_at = ?,
            apk_version = COALESCE(?, apk_version),
            device_type = CASE WHEN is_default = 0 AND ? IS NOT NULL THEN ? ELSE device_type END
        WHERE id = ? AND family_id = ?
        """,
        (ts_hb, body.apk_version, body.device_type, body.device_type, dev_id, fam_id),
    )
    prev_state = hub.device_states.get(dev_id, {})
    prev_acc = prev_state.get("accessibility_enabled")
    prev_ovl = prev_state.get("overlay_enabled")

    guard_updates: dict[str, Any] = {}
    if body.accessibility_enabled is not None:
        guard_updates["accessibility_enabled"] = body.accessibility_enabled
    if body.overlay_enabled is not None:
        guard_updates["overlay_enabled"] = body.overlay_enabled
    if body.usage_stats_enabled is not None:
        guard_updates["usage_stats_enabled"] = body.usage_stats_enabled

    missing_perms: list[str] = []
    if body.accessibility_enabled is False:
        missing_perms.append("Trợ năng (Accessibility)")
    if body.overlay_enabled is False:
        missing_perms.append("Lớp phủ màn hình (Overlay)")
    if missing_perms:
        now_mono = time.monotonic()
        alert_map = getattr(request.app.state, "guard_alert_map", {})
        last_alert = float(alert_map.get(dev_id, 0.0))
        newly_broken = (
            (body.accessibility_enabled is False and prev_acc is not False)
            or (body.overlay_enabled is False and prev_ovl is not False)
        )
        if newly_broken or (now_mono - last_alert) >= 1800:
            alert_map[dev_id] = now_mono
            request.app.state.guard_alert_map = alert_map
            perm_text = ", ".join(missing_perms)
            notify_parents(
                request.app.state,
                f"⚠️ Cảnh báo bảo vệ {dev_name}: Quyền {perm_text} đang bị tắt! Bé có thể mở ứng dụng bị chặn.",
                f"⚠️ Lớp bảo vệ {dev_name} bị tắt",
                f"Quyền {perm_text} đang tắt trên {dev_name}",
                family_id=fam_id,
            )

    state = hub.update_live(
        family_id=fam_id,
        device_id=dev_id,
        device_name=dev_name,
        device_type=dev_type,
        online=True,
        mode=body.mode,
        active_child_id=body.active_child_id,
        active_child_name=child_name or prev_state.get("active_child_name"),
        active_app_package=body.active_app_package,
        active_app_label=body.active_app_label or body.active_app_package or "Đang chờ",
        session_remaining_sec=body.session_remaining_sec,
        adult_mode=body.adult_mode,
        apk_version=body.apk_version,
        **guard_updates,
    )
    await hub.broadcast_to_parents("live_update", state, family_id=fam_id)
    fam_row = await db.fetch_one(
        "SELECT id, name, status, expires_at FROM families WHERE id = ?", (fam_id,)
    )
    return {
        "ok": True,
        "server_time": now_iso(db.settings.timezone),
        "remaining_daily_sec": remaining_daily_sec,
        "license": build_tv_license_payload(fam_row, today_str(db.settings.timezone)),
    }


@tv_router.post("/usage", dependencies=[TvDep])
async def tv_report_usage(body: UsageReportBody, request: Request) -> dict:
    """Watched time, retried by the TV until acknowledged (heartbeats may be lost)."""
    db = request.app.state.db
    fam_id = request.state.family_id
    tz_name = db.settings.timezone
    today = today_str(tz_name)
    profile = await db.fetch_one(
        "SELECT * FROM child_profiles WHERE id = ? AND family_id = ?", (body.child_id, fam_id)
    )
    if not profile:
        return {"ok": True, "date": today, "remaining_daily_sec": None}

    now_dt = now_local(tz_name)
    ts = now_dt.isoformat(timespec="seconds")
    oldest = (now_dt - timedelta(days=7)).strftime("%Y-%m-%d")
    day = body.date if oldest <= body.date <= today else today

    cur = await db.conn.execute(
        """
        INSERT OR IGNORE INTO seen_usage_reports (report_id, child_id, date_str, created_at)
        VALUES (?, ?, ?, ?)
        """,
        (body.report_id, body.child_id, day, ts),
    )
    inserted = cur.rowcount == 1
    await cur.close()
    if inserted:
        await db.conn.commit()
        await add_used_seconds(db, body.child_id, day, body.seconds)
        cutoff = (now_dt - timedelta(days=14)).isoformat(timespec="seconds")
        await db.execute("DELETE FROM seen_usage_reports WHERE created_at < ?", (cutoff,))

    usage = await get_or_create_daily_usage(db, body.child_id, today)
    limit_sec = compute_daily_limit_min(profile, usage, tz_name) * 60
    return {
        "ok": True,
        "date": today,
        "remaining_daily_sec": max(0, limit_sec - int(usage["used_seconds"])),
    }


@tv_router.post("/apps/sync", dependencies=[TvDep])
async def tv_sync_apps(body: AppSyncBody, request: Request) -> dict:
    db = request.app.state.db
    fam_id = getattr(request.state, "family_id", OWNER_FAMILY_ID)
    ts = now_iso(db.settings.timezone)
    profiles = await db.fetch_all(
        "SELECT id FROM child_profiles WHERE family_id = ?",
        (fam_id,),
    )

    for app in body.apps:
        is_locked = 1 if app.package_name in LOCKED_PACKAGES else 0
        await db.conn.execute(
            """
            INSERT INTO tv_apps (family_id, package_name, label, is_system_locked, last_seen_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(family_id, package_name) DO UPDATE SET
                label = excluded.label,
                is_system_locked = MAX(tv_apps.is_system_locked, excluded.is_system_locked),
                last_seen_at = excluded.last_seen_at
            """,
            (fam_id, app.package_name, app.label, is_locked, ts),
        )
        default_allow = 1 if is_allowed_by_default(app.package_name, bool(is_locked)) else 0
        for p in profiles:
            await db.conn.execute(
                "INSERT OR IGNORE INTO child_app_rules (family_id, child_id, package_name, allowed) VALUES (?, ?, ?, ?)",
                (fam_id, p["id"], app.package_name, default_allow),
            )
    await db.conn.commit()
    await request.app.state.hub.broadcast_to_parents(
        "config_updated", {"scope": "apps"}, family_id=fam_id
    )
    return {"ok": True, "synced": len(body.apps)}


_apk_hash_cache: dict[tuple[str, int, int], str] = {}


async def _apk_sha256(apk_path: Path) -> str:
    st = apk_path.stat()
    key = (str(apk_path), st.st_mtime_ns, st.st_size)
    if key not in _apk_hash_cache:

        def _digest() -> str:
            with apk_path.open("rb") as fh:
                return hashlib.file_digest(fh, "sha256").hexdigest()

        digest = await asyncio.to_thread(_digest)
        _apk_hash_cache.clear()
        _apk_hash_cache[key] = digest
    return _apk_hash_cache[key]


@tv_router.get("/app-version", dependencies=[ParentOrTvDep])
async def tv_app_version(request: Request) -> dict:
    db = request.app.state.db
    code = int(await db.get_setting("tv_apk_version_code", "1"))
    name = await db.get_setting("tv_apk_version_name", "1.0.0")
    apk_path: Path = db.settings.apk_dir / "pipo-kidtv-tv.apk"
    available = apk_path.is_file()
    apk_size = apk_path.stat().st_size if available else 0
    apk_sha256 = await _apk_sha256(apk_path) if available else ""
    return {
        "version_code": code,
        "version_name": name,
        "apk_available": available,
        "apk_size_bytes": apk_size,
        "apk_sha256": apk_sha256,
        "download_url": "/api/tv/app-apk",
    }


@tv_router.get("/app-apk", dependencies=[ParentOrTvDep])
async def tv_app_apk(request: Request) -> FileResponse:
    apk_path: Path = request.app.state.db.settings.apk_dir / "pipo-kidtv-tv.apk"
    if not apk_path.is_file():
        raise HTTPException(status_code=404, detail="Chưa có file APK phát hành trên server.")
    return FileResponse(apk_path, filename="pipo-kidtv-tv.apk", media_type="application/vnd.android.package-archive")


@tv_router.get("/app-apk-share")
async def tv_app_apk_share(request: Request, sig: str = Query(...)) -> FileResponse:
    if not verify_apk_share_sig(request.app.state.secret_key, sig):
        raise HTTPException(status_code=403, detail="Link tải APK đã hết hạn hoặc không hợp lệ.")
    db = request.app.state.db
    apk_path: Path = db.settings.apk_dir / "pipo-kidtv-tv.apk"
    if not apk_path.is_file():
        raise HTTPException(status_code=404, detail="Chưa có file APK phát hành trên server.")
    ver_name = await db.get_setting("tv_apk_version_name", db.settings.tv_apk_version_name)
    return FileResponse(
        apk_path,
        filename=f"pipo-kidtv-v{ver_name}.apk",
        media_type="application/vnd.android.package-archive",
    )


# Keep json import referenced cleanly
_ = json.dumps
