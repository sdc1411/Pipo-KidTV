from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import shutil
import sqlite3
import tempfile
import time
import uuid
import zipfile
from datetime import timedelta
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, field_validator
from starlette.background import BackgroundTask

from app import __version__
from app.audit import actor_label, audit_from_principal
from app.db.database import FAMILY_SETTING_KEYS, OWNER_FAMILY_ID, Database
from app.integrations.bot_manager import find_duplicate_bot_token_owner
from app.integrations.web_push import (
    ensure_vapid_keys,
    format_push_summary,
    is_web_push_supported,
    send_web_push,
)
from app.quiz.ai_providers import (
    PROVIDER_CATALOG,
    VALID_PROVIDERS,
    is_valid_thinking_level,
    test_and_list_models,
)
from app.security import ActiveFamilyDep, OwnerDep, ParentDep, Principal, SuperDep, hash_secret
from app.services import build_daily_report_text, notify_parents
from app.timeutil import now_iso, now_local, parse_hhmm

analytics_router = APIRouter(prefix="/api/analytics", tags=["analytics"], dependencies=[ParentDep])
system_router = APIRouter(prefix="/api/system", tags=["system"], dependencies=[ParentDep])


class SystemSettingsPatch(BaseModel):
    warn1_min: int | None = Field(default=None, ge=1, le=30)
    warn2_min: int | None = Field(default=None, ge=1, le=10)
    show_mini_timer: bool | None = None
    tts_warning: bool | None = None
    sfx_enabled: bool | None = None
    tts_read_questions: bool | None = None
    tts_read_explain: bool | None = None
    daily_report_enabled: bool | None = None
    daily_report_time: str | None = None
    standby_sec: int | None = Field(default=None, ge=15, le=300)
    hdmi_cec_enabled: bool | None = None
    adult_auto_lock: str | None = None
    new_parent_pin: str | None = Field(default=None, min_length=4, max_length=6)
    telegram_enabled: bool | None = None
    telegram_token: str | None = None
    telegram_chat_ids: str | None = None
    zalo_enabled: bool | None = None
    zalo_token: str | None = None
    zalo_chat_ids: str | None = None
    web_push_enabled: bool | None = None
    ai_provider: str | None = Field(default=None, pattern="^(gemini|openai|claude)$")
    ai_model: str | None = None
    ai_api_key: str | None = None
    ai_routing: Literal["own_first", "pool_first"] | None = None
    tv_device_ip: str | None = None


class AiConnectionCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    provider: str = Field(pattern="^(gemini|openai|claude)$")
    api_key: str = Field(min_length=8, max_length=512)
    model: str = Field(min_length=1, max_length=100)
    thinking_level: str = ""
    enabled: bool = True
    is_system_pool: bool = False


class AiConnectionPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    provider: str | None = Field(default=None, pattern="^(gemini|openai|claude)$")
    api_key: str | None = None
    model: str | None = Field(default=None, min_length=1, max_length=100)
    thinking_level: str | None = None
    enabled: bool | None = None
    priority: int | None = Field(default=None, ge=1, le=999)
    is_system_pool: bool | None = None


class AiConnectionReorderBody(BaseModel):
    ordered_ids: list[str] = Field(min_length=1)


class AiConnectionTestBody(BaseModel):
    connection_id: str | None = None
    provider: str | None = None
    api_key: str | None = None


class TelegramTestBody(BaseModel):
    token: str | None = None
    chat_ids: str | None = None


class ZaloTestBody(BaseModel):
    token: str | None = None
    chat_ids: str | None = None


class ZaloDiscoverBody(BaseModel):
    token: str | None = None


# Push services of Chrome/Android, Firefox, Safari and Edge.
PUSH_SERVICE_HOSTS = (
    ".googleapis.com",
    ".google.com",
    ".push.services.mozilla.com",
    ".push.apple.com",
    ".notify.windows.com",
)


class PushSubscribeBody(BaseModel):
    endpoint: str = Field(min_length=8)
    p256dh: str = ""
    auth: str = ""
    user_agent: str = ""

    @field_validator("endpoint")
    @classmethod
    def _known_push_service(cls, value: str) -> str:
        # The server calls this URL, so it must not point at the local network.
        url = urlsplit(value.strip())
        host = (url.hostname or "").lower()
        if url.scheme != "https" or not host.endswith(PUSH_SERVICE_HOSTS):
            raise ValueError("Dịch vụ thông báo đẩy của trình duyệt này không được hỗ trợ.")
        return value.strip()


@analytics_router.get("/summary")
async def analytics_summary(
    request: Request,
    days: int = Query(default=7, ge=1, le=90),
    child_id: str | None = Query(default=None),
) -> dict:
    db = request.app.state.db
    fam_id = request.state.family_id
    now_dt = now_local(db.settings.timezone)
    date_list = [(now_dt - timedelta(days=i)).strftime("%Y-%m-%d") for i in range(days - 1, -1, -1)]
    since_date = date_list[0]
    selected_child = (child_id or "").strip() or None

    if selected_child:
        child_ok = await db.fetch_one(
            "SELECT id FROM child_profiles WHERE id = ? AND family_id = ? AND archived = 0",
            (selected_child, fam_id),
        )
        if not child_ok:
            raise HTTPException(status_code=404, detail="Không tìm thấy hồ sơ bé.")

    profiles = await db.fetch_all(
        "SELECT id, name, grade, color, stars, streak FROM child_profiles WHERE family_id = ? AND archived = 0 ORDER BY sort_order",
        (fam_id,),
    )
    usage_rows = await db.fetch_all(
        """
        SELECT du.date_str, du.child_id, du.used_seconds, du.sessions_unlocked
        FROM daily_usage du
        JOIN child_profiles cp ON cp.id = du.child_id
        WHERE cp.family_id = ? AND du.date_str >= ?
        """,
        (fam_id, since_date),
    )
    usage_map: dict[tuple[str, str], int] = {
        (r["date_str"], r["child_id"]): int(r["used_seconds"]) // 60 for r in usage_rows
    }

    daily_series: list[dict[str, Any]] = []
    for d in date_list:
        entry: dict[str, Any] = {"date": d, "by_child": {}}
        for p in profiles:
            entry["by_child"][p["id"]] = usage_map.get((d, p["id"]), 0)
        daily_series.append(entry)

    since_iso = f"{since_date}T00:00:00"
    child_clause = " AND qa.child_id = ?" if selected_child else ""
    child_params: tuple[Any, ...] = (
        (fam_id, since_iso, selected_child) if selected_child else (fam_id, since_iso)
    )

    attempt_rows = await db.fetch_all(
        f"""
        SELECT qa.subject_id, COUNT(*) AS total, SUM(qa.is_correct) AS correct
        FROM quiz_attempts qa
        JOIN child_profiles cp ON cp.id = qa.child_id
        WHERE cp.family_id = ? AND qa.created_at >= ?{child_clause}
        GROUP BY qa.subject_id
        """,
        child_params,
    )
    total_attempts = sum(int(r["total"]) for r in attempt_rows)
    total_correct = sum(int(r["correct"] or 0) for r in attempt_rows)
    accuracy_pct = round((total_correct / total_attempts) * 100) if total_attempts > 0 else 0

    weakest_rows = await db.fetch_all(
        f"""
        SELECT qa.subject_id, qa.topic, COUNT(*) AS total,
               SUM(CASE WHEN qa.is_correct = 0 THEN 1 ELSE 0 END) AS wrong
        FROM quiz_attempts qa
        JOIN child_profiles cp ON cp.id = qa.child_id
        WHERE cp.family_id = ? AND qa.created_at >= ? AND qa.topic != ''{child_clause}
        GROUP BY qa.subject_id, qa.topic
        HAVING wrong > 0
        ORDER BY (CAST(wrong AS FLOAT) / COUNT(*)) DESC, wrong DESC
        LIMIT 5
        """,
        child_params,
    )

    app_child_clause = " AND dau.child_id = ?" if selected_child else ""
    app_params: tuple[Any, ...] = (
        (fam_id, since_date, selected_child) if selected_child else (fam_id, since_date)
    )
    app_rows = await db.fetch_all(
        f"""
        SELECT dau.package_name, MAX(dau.app_label) AS app_label, SUM(dau.used_seconds) AS used_seconds
        FROM daily_app_usage dau
        JOIN child_profiles cp ON cp.id = dau.child_id
        WHERE cp.family_id = ? AND dau.date_str >= ?{app_child_clause}
        GROUP BY dau.package_name
        HAVING used_seconds > 0
        ORDER BY used_seconds DESC
        LIMIT 8
        """,
        app_params,
    )

    by_child_rows = await db.fetch_all(
        """
        SELECT qa.child_id, COUNT(*) AS total, SUM(qa.is_correct) AS correct
        FROM quiz_attempts qa
        JOIN child_profiles cp ON cp.id = qa.child_id
        WHERE cp.family_id = ? AND qa.created_at >= ?
        GROUP BY qa.child_id
        """,
        (fam_id, since_iso),
    )

    return {
        "days": days,
        "child_id": selected_child,
        "profiles": profiles,
        "daily_series": daily_series,
        "total_attempts": total_attempts,
        "total_correct": total_correct,
        "accuracy_pct": accuracy_pct,
        "by_subject": [
            {
                "subject_id": r["subject_id"],
                "total": int(r["total"]),
                "correct": int(r["correct"] or 0),
                "accuracy_pct": round((int(r["correct"] or 0) / int(r["total"])) * 100) if r["total"] else 0,
            }
            for r in attempt_rows
        ],
        "by_child_quiz": [
            {
                "child_id": r["child_id"],
                "total": int(r["total"]),
                "correct": int(r["correct"] or 0),
                "accuracy_pct": round((int(r["correct"] or 0) / int(r["total"])) * 100) if r["total"] else 0,
            }
            for r in by_child_rows
        ],
        "app_usage": [
            {
                "package_name": r["package_name"],
                "app_label": r["app_label"] or r["package_name"],
                "used_seconds": int(r["used_seconds"] or 0),
                "used_minutes": max(1, round(int(r["used_seconds"] or 0) / 60)),
            }
            for r in app_rows
        ],
        "weakest_topics": [
            {
                "subject_id": r["subject_id"],
                "topic": r["topic"],
                "wrong": int(r["wrong"]),
                "total": int(r["total"]),
            }
            for r in weakest_rows
        ],
    }


@analytics_router.post("/send-daily-report")
async def send_daily_report_now(request: Request) -> dict:
    db = request.app.state.db
    fam_id = request.state.family_id
    report = await build_daily_report_text(db, family_id=fam_id)
    lines = [ln.strip() for ln in report.splitlines() if ln.strip()]
    push_body = lines[1] if len(lines) > 1 else "Xem báo cáo học tập hôm nay."
    notify_parents(
        request.app.state,
        report,
        "📊 Tổng kết Pipo KidTV hôm nay",
        push_body,
        family_id=fam_id,
    )
    return {"ok": True, "report": report}


def _mask_secret(val: str) -> str:
    if not val:
        return ""
    if len(val) <= 8:
        return "••••"
    return f"{val[:4]}••••{val[-4:]}"


def _serialize_ai_connection(r: dict[str, Any]) -> dict[str, Any]:
    prov = str(r["provider"])
    key_tail = str(r.get("key_tail") or "")
    return {
        "id": r["id"],
        "name": r["name"],
        "provider": prov,
        "provider_label": PROVIDER_CATALOG.get(prov, {}).get("label", prov),
        "key_tail": key_tail,
        "key_masked": f"••••{key_tail}" if key_tail else "••••",
        "model": r["model"],
        "thinking_level": r.get("thinking_level") or "",
        "priority": int(r["priority"]),
        "enabled": bool(r["enabled"]),
        "last_test_status": r.get("last_test_status"),
        "last_tested_at": r.get("last_tested_at"),
        "created_at": r["created_at"],
        "is_system_pool": r.get("family_id") is None,
    }


@system_router.get("/settings")
async def get_system_settings(request: Request) -> dict:
    db = request.app.state.db
    fam_id = request.state.family_id
    g = await db.get_all_settings()
    s = await db.get_all_family_settings(fam_id)
    push_count = await db.fetch_one(
        "SELECT COUNT(*) AS c FROM push_subscriptions WHERE family_id = ?", (fam_id,)
    )
    if fam_id == OWNER_FAMILY_ID:
        ai_cnt_row = await db.fetch_one(
            "SELECT COUNT(*) AS c FROM ai_connections WHERE enabled = 1 AND (family_id = ? OR family_id IS NULL)",
            (fam_id,),
        )
        ai_total_row = await db.fetch_one(
            "SELECT COUNT(*) AS c FROM ai_connections WHERE family_id = ? OR family_id IS NULL",
            (fam_id,),
        )
    else:
        ai_cnt_row = await db.fetch_one(
            "SELECT COUNT(*) AS c FROM ai_connections WHERE enabled = 1 AND family_id = ?",
            (fam_id,),
        )
        ai_total_row = await db.fetch_one(
            "SELECT COUNT(*) AS c FROM ai_connections WHERE family_id = ?",
            (fam_id,),
        )
    enabled_ai_count = int(ai_cnt_row["c"]) if ai_cnt_row else 0
    total_ai_count = int(ai_total_row["c"]) if ai_total_row else 0
    pool_cnt_row = await db.fetch_one(
        "SELECT COUNT(*) AS c FROM ai_connections WHERE enabled = 1 AND family_id IS NULL"
    )
    pool_cnt = int(pool_cnt_row["c"]) if pool_cnt_row else 0
    fam_q_row = await db.fetch_one(
        "SELECT ai_monthly_quota FROM families WHERE id = ?", (fam_id,)
    )
    fam_quota = int(fam_q_row["ai_monthly_quota"]) if fam_q_row else 0
    has_legacy_key = bool(s.get("ai_api_key", "").strip())
    return {
        "warn1_min": int(s.get("warn1_min", "5")),
        "warn2_min": int(s.get("warn2_min", "1")),
        "show_mini_timer": s.get("show_mini_timer", "true").lower() == "true",
        "tts_warning": s.get("tts_warning", "true").lower() == "true",
        "sfx_enabled": s.get("sfx_enabled", "true").lower() == "true",
        "tts_read_questions": s.get("tts_read_questions", "true").lower() == "true",
        "tts_read_explain": s.get("tts_read_explain", "true").lower() == "true",
        "daily_report_enabled": s.get("daily_report_enabled", "false").lower() == "true",
        "daily_report_time": s.get("daily_report_time", "21:00"),
        "standby_sec": int(s.get("standby_sec", "60")),
        "hdmi_cec_enabled": s.get("hdmi_cec_enabled", "true").lower() == "true",
        "adult_auto_lock": s.get("adult_auto_lock", "120"),
        "telegram_enabled": s.get("telegram_enabled", "false").lower() == "true",
        "telegram_token_set": bool(s.get("telegram_token", "")),
        "telegram_token_masked": _mask_secret(s.get("telegram_token", "")),
        "telegram_chat_ids": s.get("telegram_chat_ids", ""),
        "zalo_enabled": s.get("zalo_enabled", "false").lower() == "true",
        "zalo_token_set": bool(s.get("zalo_token", "")),
        "zalo_token_masked": _mask_secret(s.get("zalo_token", "")),
        "zalo_chat_ids": s.get("zalo_chat_ids", ""),
        "web_push_enabled": s.get("web_push_enabled", "false").lower() == "true",
        "web_push_supported": is_web_push_supported(),
        "web_push_subscribers": int(push_count["c"]) if push_count else 0,
        "ai_provider": s.get("ai_provider", "gemini"),
        "ai_model": s.get("ai_model", "gemini-2.5-flash"),
        "ai_api_key_set": (enabled_ai_count > 0) or has_legacy_key or (pool_cnt > 0 and fam_quota > 0),
        "ai_api_key_masked": _mask_secret(s.get("ai_api_key", "")),
        "ai_connections_count": total_ai_count,
        "ai_routing": s.get("ai_routing", "own_first"),
        "ai_pool_available": pool_cnt > 0,
        "tv_apk_version_code": int(g.get("tv_apk_version_code", "1")),
        "tv_apk_version_name": g.get("tv_apk_version_name", "1.0.0"),
        "tv_apk_available": (db.settings.apk_dir / "pipo-kidtv-tv.apk").is_file(),
        "tv_device_ip": g.get("tv_device_ip", "192.168.1.65") if fam_id == OWNER_FAMILY_ID else "",
    }


@system_router.get("/ai-connections")
async def list_ai_connections(request: Request) -> dict:
    fam_id = request.state.family_id
    if fam_id == OWNER_FAMILY_ID:
        rows = await request.app.state.db.fetch_all(
            "SELECT * FROM ai_connections WHERE family_id = ? OR family_id IS NULL ORDER BY priority ASC, created_at ASC",
            (fam_id,),
        )
    else:
        rows = await request.app.state.db.fetch_all(
            "SELECT * FROM ai_connections WHERE family_id = ? ORDER BY priority ASC, created_at ASC",
            (fam_id,),
        )
    return {
        "connections": [_serialize_ai_connection(r) for r in rows],
        "catalog": PROVIDER_CATALOG,
    }


@system_router.post("/ai-connections", status_code=201, dependencies=[OwnerDep, ActiveFamilyDep])
async def create_ai_connection(body: AiConnectionCreate, request: Request) -> dict:
    db = request.app.state.db
    principal: Principal = request.state.principal
    fam_id = request.state.family_id
    if body.is_system_pool and not principal.is_super_admin:
        raise HTTPException(
            status_code=403,
            detail="Chỉ Super Admin mới được thêm kết nối vào pool AI hệ thống.",
        )
    level = body.thinking_level.strip().lower()
    if not is_valid_thinking_level(body.provider, level):
        raise HTTPException(
            status_code=400,
            detail=f"Mức suy nghĩ '{level}' không hợp lệ cho {body.provider}.",
        )
    key = body.api_key.strip()
    if len(key) < 8:
        raise HTTPException(status_code=400, detail="API Key phải có ít nhất 8 ký tự.")
    target_fam_id = None if (body.is_system_pool and principal.is_super_admin) else fam_id
    if target_fam_id is None:
        max_row = await db.fetch_one(
            "SELECT COALESCE(MAX(priority), 0) AS m FROM ai_connections WHERE family_id IS NULL"
        )
    else:
        max_row = await db.fetch_one(
            "SELECT COALESCE(MAX(priority), 0) AS m FROM ai_connections WHERE family_id = ?",
            (target_fam_id,),
        )
    priority = int(max_row["m"]) + 1 if max_row else 1
    cid = f"ai_{uuid.uuid4().hex[:10]}"
    ts = now_iso(db.settings.timezone)
    await db.execute(
        """
        INSERT INTO ai_connections (
            id, family_id, name, provider, api_key, key_tail, model,
            thinking_level, priority, enabled, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            cid,
            target_fam_id,
            body.name.strip(),
            body.provider,
            db.encrypt_value(key),
            key[-4:],
            body.model.strip(),
            level,
            priority,
            1 if body.enabled else 0,
            ts,
        ),
    )
    row = await db.fetch_one("SELECT * FROM ai_connections WHERE id = ?", (cid,))
    assert row is not None
    await audit_from_principal(
        db,
        principal,
        category="settings",
        action="ai_create",
        summary=f"{actor_label(principal)} thêm kết nối AI: {body.name.strip()} ({body.provider})",
        target_type="ai_connection",
        target_id=cid,
    )
    return _serialize_ai_connection(row)


async def _get_owned_ai_connection(db: Any, conn_id: str, principal: Principal) -> dict[str, Any]:
    row = await db.fetch_one("SELECT * FROM ai_connections WHERE id = ?", (conn_id,))
    if not row:
        raise HTTPException(status_code=404, detail="Không tìm thấy kết nối AI.")
    rfam = row.get("family_id")
    if rfam is None:
        if not principal.is_super_admin:
            raise HTTPException(status_code=404, detail="Không tìm thấy kết nối AI.")
    elif rfam != principal.family_id:
        raise HTTPException(status_code=404, detail="Không tìm thấy kết nối AI.")
    return row


@system_router.patch("/ai-connections/{conn_id}", dependencies=[OwnerDep, ActiveFamilyDep])
async def update_ai_connection(conn_id: str, body: AiConnectionPatch, request: Request) -> dict:
    db = request.app.state.db
    existing = await _get_owned_ai_connection(db, conn_id, request.state.principal)

    data = body.model_dump(exclude_unset=True)
    next_provider = str(data.get("provider") or existing["provider"])
    if next_provider not in VALID_PROVIDERS:
        raise HTTPException(status_code=400, detail="Nhà cung cấp AI không hợp lệ.")
    if "thinking_level" in data and data["thinking_level"] is not None:
        lvl = str(data["thinking_level"]).strip().lower()
        if not is_valid_thinking_level(next_provider, lvl):
            raise HTTPException(
                status_code=400,
                detail=f"Mức suy nghĩ '{lvl}' không hợp lệ cho {next_provider}.",
            )
        data["thinking_level"] = lvl

    updates: dict[str, Any] = {}
    if "name" in data and data["name"] is not None:
        updates["name"] = str(data["name"]).strip()
    if "provider" in data and data["provider"] is not None:
        updates["provider"] = next_provider
    if "model" in data and data["model"] is not None:
        updates["model"] = str(data["model"]).strip()
    if "thinking_level" in data and data["thinking_level"] is not None:
        updates["thinking_level"] = data["thinking_level"]
    if "priority" in data and data["priority"] is not None:
        updates["priority"] = int(data["priority"])
    if "enabled" in data and data["enabled"] is not None:
        updates["enabled"] = 1 if data["enabled"] else 0
    if "is_system_pool" in data and data["is_system_pool"] is not None:
        principal_chk: Principal = request.state.principal
        if not principal_chk.is_super_admin:
            raise HTTPException(
                status_code=403,
                detail="Chỉ Super Admin mới được đổi trạng thái pool AI hệ thống.",
            )
        updates["family_id"] = None if data["is_system_pool"] else principal_chk.family_id
    if "api_key" in data and data["api_key"] is not None and str(data["api_key"]).strip():
        new_key = str(data["api_key"]).strip()
        if len(new_key) < 8:
            raise HTTPException(status_code=400, detail="API Key phải có ít nhất 8 ký tự.")
        updates["api_key"] = db.encrypt_value(new_key)
        updates["key_tail"] = new_key[-4:]
        updates["last_test_status"] = None
        updates["last_tested_at"] = None

    if updates:
        set_clause = ", ".join(f"{k} = ?" for k in updates)
        await db.execute(f"UPDATE ai_connections SET {set_clause} WHERE id = ?", (*updates.values(), conn_id))

    row = await db.fetch_one("SELECT * FROM ai_connections WHERE id = ?", (conn_id,))
    assert row is not None
    if updates:
        principal: Principal = request.state.principal
        await audit_from_principal(
            db,
            principal,
            category="settings",
            action="ai_update",
            summary=f"{actor_label(principal)} cập nhật kết nối AI: {row['name']}",
            target_type="ai_connection",
            target_id=conn_id,
        )
    return _serialize_ai_connection(row)


@system_router.post("/ai-connections/reorder", dependencies=[OwnerDep, ActiveFamilyDep])
async def reorder_ai_connections(body: AiConnectionReorderBody, request: Request) -> dict:
    db = request.app.state.db
    fam_id = request.state.family_id
    if fam_id == OWNER_FAMILY_ID:
        rows = await db.fetch_all(
            "SELECT id FROM ai_connections WHERE family_id = ? OR family_id IS NULL",
            (fam_id,),
        )
    else:
        rows = await db.fetch_all(
            "SELECT id FROM ai_connections WHERE family_id = ?", (fam_id,)
        )
    existing_ids = {r["id"] for r in rows}
    if len(set(body.ordered_ids)) != len(body.ordered_ids) or set(body.ordered_ids) != existing_ids:
        raise HTTPException(status_code=400, detail="Danh sách thứ tự không khớp với các kết nối hiện có.")
    for idx, cid in enumerate(body.ordered_ids, start=1):
        await db.conn.execute("UPDATE ai_connections SET priority = ? WHERE id = ?", (idx, cid))
    await db.conn.commit()
    if fam_id == OWNER_FAMILY_ID:
        updated = await db.fetch_all(
            "SELECT * FROM ai_connections WHERE family_id = ? OR family_id IS NULL ORDER BY priority ASC, created_at ASC",
            (fam_id,),
        )
    else:
        updated = await db.fetch_all(
            "SELECT * FROM ai_connections WHERE family_id = ? ORDER BY priority ASC, created_at ASC",
            (fam_id,),
        )
    return {"connections": [_serialize_ai_connection(r) for r in updated]}


@system_router.delete("/ai-connections/{conn_id}", dependencies=[OwnerDep, ActiveFamilyDep])
async def delete_ai_connection(conn_id: str, request: Request) -> dict:
    db = request.app.state.db
    existing = await _get_owned_ai_connection(db, conn_id, request.state.principal)
    await db.execute("DELETE FROM ai_connections WHERE id = ?", (conn_id,))
    principal: Principal = request.state.principal
    await audit_from_principal(
        db,
        principal,
        category="settings",
        action="ai_delete",
        summary=f"{actor_label(principal)} xóa kết nối AI: {existing['name']}",
        target_type="ai_connection",
        target_id=conn_id,
    )
    return {"ok": True}


@system_router.post("/ai-connections/test", dependencies=[OwnerDep])
async def test_ai_connection(body: AiConnectionTestBody, request: Request) -> dict:
    db = request.app.state.db
    key = (body.api_key or "").strip()
    prov = (body.provider or "").strip().lower()
    conn_id = (body.connection_id or "").strip()

    if not key and conn_id:
        row = await _get_owned_ai_connection(db, conn_id, request.state.principal)
        key = db.decrypt_value(str(row["api_key"]))
        prov = prov or str(row["provider"])

    result = await test_and_list_models(prov, key)
    if conn_id:
        ts = now_iso(db.settings.timezone)
        await db.execute(
            "UPDATE ai_connections SET last_test_status = ?, last_tested_at = ? WHERE id = ?",
            (result["status"], ts, conn_id),
        )
    return result


@system_router.patch("/settings", dependencies=[OwnerDep, ActiveFamilyDep])
async def patch_system_settings(body: SystemSettingsPatch, request: Request) -> dict:
    db = request.app.state.db
    fam_id = request.state.family_id
    data = body.model_dump(exclude_unset=True)

    if "new_parent_pin" in data and data["new_parent_pin"]:
        pin = data.pop("new_parent_pin")
        if not pin.isdigit():
            raise HTTPException(status_code=400, detail="Mã PIN chỉ được gồm chữ số.")
        pin_hash = hash_secret(pin)
        await db.set_family_setting(fam_id, "parent_pin_hash", pin_hash)
        await db.set_family_setting(fam_id, "parent_pin_length", str(len(pin)))
        if fam_id == OWNER_FAMILY_ID:
            await db.set_setting("parent_pin_hash", pin_hash)
            await db.set_setting("parent_pin_length", str(len(pin)))

    if "daily_report_time" in data and data["daily_report_time"] is not None:
        try:
            hh, mm = divmod(parse_hhmm(str(data["daily_report_time"])), 60)
            data["daily_report_time"] = f"{hh:02d}:{mm:02d}"
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="Giờ gửi tổng kết phải theo định dạng HH:MM.") from exc

    for tok_key in ("telegram_token", "zalo_token"):
        tok_val = str(data.get(tok_key) or "").strip() if tok_key in data and data[tok_key] is not None else ""
        if tok_val:
            dup_owner = await find_duplicate_bot_token_owner(
                db, tok_key, tok_val, exclude_family_id=fam_id
            )
            if dup_owner is not None:
                raise HTTPException(
                    status_code=409,
                    detail="Bot Token này đã được một gia đình khác sử dụng. Mỗi gia đình cần tạo Bot riêng.",
                )

    bool_keys = {
        "show_mini_timer",
        "tts_warning",
        "sfx_enabled",
        "tts_read_questions",
        "tts_read_explain",
        "daily_report_enabled",
        "hdmi_cec_enabled",
        "telegram_enabled",
        "zalo_enabled",
        "web_push_enabled",
    }
    for key, val in data.items():
        if val is None:
            continue
        encoded = ("true" if val else "false") if key in bool_keys else str(val)
        if key in FAMILY_SETTING_KEYS:
            await db.set_family_setting(fam_id, key, encoded)
            if fam_id == OWNER_FAMILY_ID:
                await db.set_setting(key, encoded)
        elif key == "tv_device_ip" and fam_id == OWNER_FAMILY_ID:
            await db.set_setting(key, encoded)

    principal: Principal = request.state.principal
    changed_keys = sorted(data.keys())
    if "new_parent_pin" in body.model_dump(exclude_unset=True) and body.new_parent_pin:
        changed_keys.append("parent_pin")
    if changed_keys:
        await audit_from_principal(
            db,
            principal,
            category="settings",
            action="update",
            summary=f"{actor_label(principal)} cập nhật cài đặt hệ thống ({', '.join(changed_keys)})",
            target_type="family_settings",
            target_id=fam_id,
            meta={"keys": changed_keys},
        )
    bot_setting_keys = {
        "telegram_enabled",
        "telegram_token",
        "telegram_chat_ids",
        "zalo_enabled",
        "zalo_token",
        "zalo_chat_ids",
    }
    if any(k in data for k in bot_setting_keys):
        await request.app.state.bot_manager.reload_family(fam_id)

    await request.app.state.hub.broadcast_to_tv(
        "config_updated", {"scope": "system"}, family_id=fam_id
    )
    return await get_system_settings(request)


@system_router.get("/tv-token")
async def get_tv_token(request: Request) -> dict:
    fam_id = request.state.family_id
    if fam_id == OWNER_FAMILY_ID:
        return {"tv_token": request.app.state.tv_token}
    db = request.app.state.db
    row = await db.fetch_one(
        "SELECT token_enc FROM devices WHERE family_id = ? ORDER BY created_at ASC LIMIT 1",
        (fam_id,),
    )
    if not row:
        raise HTTPException(status_code=404, detail="Gia đình chưa có thiết bị nào.")
    return {"tv_token": db.decrypt_value(str(row["token_enc"] or ""))}


@system_router.post("/telegram/test", dependencies=[OwnerDep])
async def test_telegram(body: TelegramTestBody, request: Request) -> dict:
    db = request.app.state.db
    fam_id = request.state.family_id
    token = body.token or await db.get_family_setting(fam_id, "telegram_token", "")
    chats = (
        body.chat_ids
        if body.chat_ids is not None
        else await db.get_family_setting(fam_id, "telegram_chat_ids", "")
    )
    try:
        return await request.app.state.bot_manager.get_telegram_worker(fam_id).send_test(token, chats)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Gửi tin test thất bại: {exc}") from exc


@system_router.post("/zalo/test", dependencies=[OwnerDep])
async def test_zalo(body: ZaloTestBody, request: Request) -> dict:
    db = request.app.state.db
    fam_id = request.state.family_id
    token = (body.token or "").strip() or await db.get_family_setting(fam_id, "zalo_token", "")
    chats = (
        body.chat_ids
        if body.chat_ids is not None
        else await db.get_family_setting(fam_id, "zalo_chat_ids", "")
    )
    try:
        return await request.app.state.bot_manager.get_zalo_worker(fam_id).send_test(token, chats)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Gửi tin test Zalo thất bại: {exc}") from exc


@system_router.post("/zalo/discover-chats", dependencies=[OwnerDep])
async def discover_zalo_chats(body: ZaloDiscoverBody, request: Request) -> dict:
    db = request.app.state.db
    fam_id = request.state.family_id
    token = (body.token or "").strip() or await db.get_family_setting(fam_id, "zalo_token", "")
    return await request.app.state.bot_manager.get_zalo_worker(fam_id).discover_chat_ids(token)


@system_router.get("/push/vapid-public-key")
async def get_vapid_public_key(request: Request) -> dict:
    if not is_web_push_supported():
        raise HTTPException(status_code=503, detail="Server chưa cài pywebpush.")
    pub, _priv = await ensure_vapid_keys(request.app.state.db)
    return {"public_key": pub, "supported": True}


@system_router.post("/push/test")
async def test_web_push(request: Request) -> dict:
    return await send_web_push(
        request.app.state.db,
        "PIPO KidTV",
        "✅ Kết nối thông báo đẩy Web Push thành công!",
        "/",
        family_id=request.state.family_id,
        force=True,
    )


@system_router.get("/push/subscriptions")
async def list_push_subscriptions(request: Request) -> dict:
    rows = await request.app.state.db.fetch_all(
        "SELECT * FROM push_subscriptions WHERE family_id = ? ORDER BY created_at DESC",
        (request.state.family_id,),
    )
    return {"subscriptions": [format_push_summary(r) for r in rows]}


@system_router.post("/push/subscribe", dependencies=[ActiveFamilyDep])
async def subscribe_push(body: PushSubscribeBody, request: Request) -> dict:
    db = request.app.state.db
    principal: Principal = request.state.principal
    fam_id = principal.family_id
    sid = f"ps_{uuid.uuid4().hex[:10]}"
    ts = now_iso(db.settings.timezone)
    await db.execute(
        """
        INSERT INTO push_subscriptions (id, family_id, user_id, endpoint, p256dh, auth, user_agent, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(endpoint) DO UPDATE SET
            family_id = excluded.family_id,
            user_id = excluded.user_id,
            p256dh = excluded.p256dh,
            auth = excluded.auth,
            user_agent = excluded.user_agent
        """,
        (sid, fam_id, principal.user_id, body.endpoint, body.p256dh, body.auth, body.user_agent, ts),
    )
    if (await db.get_family_setting(fam_id, "web_push_enabled", "false")).lower() != "true":
        await db.set_family_setting(fam_id, "web_push_enabled", "true")
        if fam_id == OWNER_FAMILY_ID:
            await db.set_setting("web_push_enabled", "true")
    return {"ok": True}


@system_router.delete("/push/subscribe")
async def unsubscribe_push(request: Request, endpoint: str = Query(...)) -> dict:
    await request.app.state.db.execute(
        "DELETE FROM push_subscriptions WHERE endpoint = ? AND family_id = ?",
        (endpoint, request.state.family_id),
    )
    return {"ok": True}


MAX_BACKUP_BYTES = 100 * 1024 * 1024
REQUIRED_RESTORE_TABLES = frozenset({"child_profiles", "system_settings", "questions"})


def _validate_sqlite_backup(db_file: Path) -> None:
    if not db_file.is_file():
        raise ValueError("Không tìm thấy file cơ sở dữ liệu trong bản sao lưu.")
    with db_file.open("rb") as fh:
        header = fh.read(16)
    if header != b"SQLite format 3\x00":
        raise ValueError("File dữ liệu không phải SQLite hợp lệ.")
    con = sqlite3.connect(str(db_file))
    try:
        tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        intact = con.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    except sqlite3.DatabaseError as exc:
        raise ValueError("File cơ sở dữ liệu bị hỏng hoặc không đọc được.") from exc
    finally:
        con.close()
    if not intact:
        raise ValueError("File cơ sở dữ liệu bị hỏng hoặc không đọc được.")
    missing = REQUIRED_RESTORE_TABLES - tables
    if missing:
        raise ValueError(f"Bản sao lưu thiếu bảng bắt buộc: {', '.join(sorted(missing))}.")


@system_router.get("/backup", dependencies=[SuperDep])
async def download_system_backup(request: Request) -> FileResponse:
    db = request.app.state.db
    media_dir: Path = db.settings.media_dir
    stamp = now_local(db.settings.timezone).strftime("%Y%m%d-%H%M%S")
    tmp_dir = Path(tempfile.mkdtemp(prefix="pipo-backup-"))
    tmp_db = tmp_dir / "pipo_kidtv.db"
    zip_path = tmp_dir / f"pipo-kidtv-backup-{stamp}.zip"
    try:
        await db.backup_to_file(tmp_db)
        media_files = (
            [p for p in media_dir.iterdir() if p.is_file()] if media_dir.is_dir() else []
        )
        manifest = {
            "created_at": now_iso(db.settings.timezone),
            "app_version": __version__,
            "media_count": len(media_files),
        }
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.write(tmp_db, arcname="pipo_kidtv.db")
            zf.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
            for mp in media_files:
                zf.write(mp, arcname=f"question-media/{mp.name}")
    except Exception:
        shutil.rmtree(tmp_dir, ignore_errors=True)
        raise
    return FileResponse(
        zip_path,
        media_type="application/zip",
        filename=f"pipo-kidtv-backup-{stamp}.zip",
        background=BackgroundTask(shutil.rmtree, tmp_dir, True),
    )


@system_router.post("/restore", dependencies=[SuperDep])
async def restore_system_backup(request: Request, file: UploadFile = File(...)) -> dict:
    raw = await file.read()
    if not raw:
        raise HTTPException(status_code=400, detail="File sao lưu trống.")
    if len(raw) > MAX_BACKUP_BYTES:
        raise HTTPException(status_code=400, detail="File sao lưu vượt quá giới hạn 100 MB.")

    db = request.app.state.db
    media_dir: Path = db.settings.media_dir
    tmp_dir = Path(tempfile.mkdtemp(prefix="pipo-restore-"))
    try:
        filename = (file.filename or "").lower()
        candidate_db = tmp_dir / "pipo_kidtv.db"
        extracted_media_dir = tmp_dir / "question-media"

        if filename.endswith(".zip") or raw[:4] == b"PK\x03\x04":
            zip_file = tmp_dir / "upload.zip"
            zip_file.write_bytes(raw)
            try:
                with zipfile.ZipFile(zip_file, "r") as zf:
                    for info in zf.infolist():
                        if info.is_dir():
                            continue
                        norm = info.filename.replace("\\", "/").lstrip("/")
                        if ".." in norm.split("/"):
                            raise HTTPException(status_code=400, detail="File ZIP chứa đường dẫn không an toàn.")
                        if norm == "pipo_kidtv.db" or norm.endswith("/pipo_kidtv.db"):
                            candidate_db.write_bytes(zf.read(info))
                        elif norm.startswith("question-media/"):
                            fname = Path(norm).name
                            if fname and fname not in (".", ".."):
                                extracted_media_dir.mkdir(parents=True, exist_ok=True)
                                (extracted_media_dir / fname).write_bytes(zf.read(info))
            except zipfile.BadZipFile as exc:
                raise HTTPException(status_code=400, detail="File ZIP bị hỏng hoặc không hợp lệ.") from exc
        else:
            candidate_db.write_bytes(raw)

        try:
            await asyncio.to_thread(_validate_sqlite_backup, candidate_db)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        # Open and upgrade the copy first, so a file that cannot start never replaces the live one.
        trial = Database(db.settings.model_copy(update={"db_path": candidate_db}))
        try:
            await trial.connect()
        except Exception as exc:
            raise HTTPException(
                status_code=400, detail="Bản sao lưu không mở được bằng phiên bản hiện tại."
            ) from exc
        finally:
            await trial.close()

        db_path: Path = db.db_path
        bak_path = db_path.with_name(f"{db_path.name}.pre-restore.bak")
        await db.close()
        if db_path.is_file():
            shutil.copy2(db_path, bak_path)
        for suffix in ("-wal", "-shm"):
            side = Path(f"{db_path}{suffix}")
            if side.is_file():
                side.unlink(missing_ok=True)
        try:
            shutil.copy2(candidate_db, db_path)
            await db.connect()
        except Exception as exc:
            await db.close()
            for suffix in ("-wal", "-shm"):
                Path(f"{db_path}{suffix}").unlink(missing_ok=True)
            if bak_path.is_file():
                shutil.copy2(bak_path, db_path)
            await db.connect()
            raise HTTPException(
                status_code=500, detail="Khôi phục thất bại. Dữ liệu cũ đã được giữ nguyên."
            ) from exc

        restored_media = 0
        if extracted_media_dir.is_dir():
            media_dir.mkdir(parents=True, exist_ok=True)
            for mp in extracted_media_dir.iterdir():
                if mp.is_file():
                    shutil.copy2(mp, media_dir / mp.name)
                    restored_media += 1

        request.app.state.secret_key = await db.get_setting("secret_key")
        request.app.state.tv_token = await db.get_setting("tv_token")
        await request.app.state.hub.broadcast_all_families("config_updated", {"scope": "all"})
        return {"ok": True, "restored_media": restored_media}
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


APK_SHARE_TTL_SEC = 900


def make_apk_share_sig(secret_key: str, ttl_sec: int = APK_SHARE_TTL_SEC) -> str:
    exp = int(time.time()) + int(ttl_sec)
    mac = hmac.new(
        secret_key.encode("utf-8"),
        f"apk-share:{exp}".encode(),
        hashlib.sha256,
    ).hexdigest()[:32]
    return f"{exp}.{mac}"


def verify_apk_share_sig(secret_key: str, sig: str) -> bool:
    if not secret_key or not sig or "." not in sig:
        return False
    exp_s, mac = sig.split(".", 1)
    if not exp_s.isdigit() or len(mac) != 32:
        return False
    exp = int(exp_s)
    if exp < int(time.time()):
        return False
    expected = hmac.new(
        secret_key.encode("utf-8"),
        f"apk-share:{exp}".encode(),
        hashlib.sha256,
    ).hexdigest()[:32]
    return hmac.compare_digest(mac, expected)


@system_router.post("/apk-share-link")
async def create_apk_share_link(request: Request) -> dict[str, Any]:
    db = request.app.state.db
    apk_path: Path = db.settings.apk_dir / "pipo-kidtv-tv.apk"
    if not apk_path.is_file():
        raise HTTPException(status_code=400, detail="Chưa có file APK phát hành trên server.")
    ver_name = await db.get_setting("tv_apk_version_name", db.settings.tv_apk_version_name)
    sig = make_apk_share_sig(request.app.state.secret_key, ttl_sec=APK_SHARE_TTL_SEC)
    return {
        "url_path": f"/api/tv/app-apk-share?sig={sig}",
        "expires_in_sec": APK_SHARE_TTL_SEC,
        "version_name": ver_name,
    }
