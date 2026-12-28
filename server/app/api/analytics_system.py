from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from app.integrations.web_push import format_push_summary
from app.security import ParentDep, hash_secret
from app.timeutil import now_iso, now_local

analytics_router = APIRouter(prefix="/api/analytics", tags=["analytics"], dependencies=[ParentDep])
system_router = APIRouter(prefix="/api/system", tags=["system"], dependencies=[ParentDep])


class SystemSettingsPatch(BaseModel):
    warn1_min: int | None = Field(default=None, ge=1, le=30)
    warn2_min: int | None = Field(default=None, ge=1, le=10)
    show_mini_timer: bool | None = None
    tts_warning: bool | None = None
    sfx_enabled: bool | None = None
    tts_read_questions: bool | None = None
    standby_sec: int | None = Field(default=None, ge=15, le=300)
    hdmi_cec_enabled: bool | None = None
    adult_auto_lock: str | None = None
    new_parent_pin: str | None = Field(default=None, min_length=4, max_length=6)
    telegram_enabled: bool | None = None
    telegram_token: str | None = None
    telegram_chat_ids: str | None = None
    web_push_enabled: bool | None = None
    ai_provider: str | None = Field(default=None, pattern="^(gemini|openai)$")
    ai_model: str | None = None
    ai_api_key: str | None = None
    tv_device_ip: str | None = None


class TelegramTestBody(BaseModel):
    token: str | None = None
    chat_ids: str | None = None


class PushSubscribeBody(BaseModel):
    endpoint: str = Field(min_length=8)
    p256dh: str = ""
    auth: str = ""
    user_agent: str = ""


@analytics_router.get("/summary")
async def analytics_summary(
    request: Request,
    days: int = Query(default=7, ge=1, le=90),
) -> dict:
    db = request.app.state.db
    now_dt = now_local(db.settings.timezone)
    date_list = [(now_dt - timedelta(days=i)).strftime("%Y-%m-%d") for i in range(days - 1, -1, -1)]
    since_date = date_list[0]

    profiles = await db.fetch_all(
        "SELECT id, name, grade, color, stars, streak FROM child_profiles WHERE archived = 0 ORDER BY sort_order"
    )
    usage_rows = await db.fetch_all(
        "SELECT date_str, child_id, used_seconds, sessions_unlocked FROM daily_usage WHERE date_str >= ?",
        (since_date,),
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
    attempt_rows = await db.fetch_all(
        """
        SELECT subject_id, COUNT(*) AS total, SUM(is_correct) AS correct
        FROM quiz_attempts
        WHERE created_at >= ?
        GROUP BY subject_id
        """,
        (since_iso,),
    )
    total_attempts = sum(int(r["total"]) for r in attempt_rows)
    total_correct = sum(int(r["correct"] or 0) for r in attempt_rows)
    accuracy_pct = round((total_correct / total_attempts) * 100) if total_attempts > 0 else 0

    weakest_rows = await db.fetch_all(
        """
        SELECT subject_id, topic, COUNT(*) AS total, SUM(CASE WHEN is_correct = 0 THEN 1 ELSE 0 END) AS wrong
        FROM quiz_attempts
        WHERE created_at >= ? AND topic != ''
        GROUP BY subject_id, topic
        HAVING wrong > 0
        ORDER BY (CAST(wrong AS FLOAT) / COUNT(*)) DESC, wrong DESC
        LIMIT 5
        """,
        (since_iso,),
    )

    return {
        "days": days,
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


def _mask_secret(val: str) -> str:
    if not val:
        return ""
    if len(val) <= 8:
        return "••••"
    return f"{val[:4]}••••{val[-4:]}"


@system_router.get("/settings")
async def get_system_settings(request: Request) -> dict:
    db = request.app.state.db
    s = await db.get_all_settings()
    push_count = await db.fetch_one("SELECT COUNT(*) AS c FROM push_subscriptions")
    return {
        "warn1_min": int(s.get("warn1_min", "5")),
        "warn2_min": int(s.get("warn2_min", "1")),
        "show_mini_timer": s.get("show_mini_timer", "true").lower() == "true",
        "tts_warning": s.get("tts_warning", "true").lower() == "true",
        "sfx_enabled": s.get("sfx_enabled", "true").lower() == "true",
        "tts_read_questions": s.get("tts_read_questions", "true").lower() == "true",
        "standby_sec": int(s.get("standby_sec", "60")),
        "hdmi_cec_enabled": s.get("hdmi_cec_enabled", "true").lower() == "true",
        "adult_auto_lock": s.get("adult_auto_lock", "120"),
        "telegram_enabled": s.get("telegram_enabled", "false").lower() == "true",
        "telegram_token_set": bool(s.get("telegram_token", "")),
        "telegram_token_masked": _mask_secret(s.get("telegram_token", "")),
        "telegram_chat_ids": s.get("telegram_chat_ids", ""),
        "web_push_enabled": s.get("web_push_enabled", "false").lower() == "true",
        "web_push_subscribers": int(push_count["c"]) if push_count else 0,
        "ai_provider": s.get("ai_provider", "gemini"),
        "ai_model": s.get("ai_model", "gemini-2.0-flash"),
        "ai_api_key_set": bool(s.get("ai_api_key", "")),
        "ai_api_key_masked": _mask_secret(s.get("ai_api_key", "")),
        "tv_apk_version_code": int(s.get("tv_apk_version_code", "1")),
        "tv_apk_version_name": s.get("tv_apk_version_name", "1.0.0"),
        "tv_device_ip": s.get("tv_device_ip", "192.168.1.65"),
    }


@system_router.patch("/settings")
async def patch_system_settings(body: SystemSettingsPatch, request: Request) -> dict:
    db = request.app.state.db
    data = body.model_dump(exclude_unset=True)

    if "new_parent_pin" in data and data["new_parent_pin"]:
        pin = data.pop("new_parent_pin")
        if not pin.isdigit():
            raise HTTPException(status_code=400, detail="Mã PIN chỉ được gồm chữ số.")
        await db.set_setting("parent_pin_hash", hash_secret(pin))

    bool_keys = {
        "show_mini_timer",
        "tts_warning",
        "sfx_enabled",
        "tts_read_questions",
        "hdmi_cec_enabled",
        "telegram_enabled",
        "web_push_enabled",
    }
    for key, val in data.items():
        if val is None:
            continue
        if key in bool_keys:
            await db.set_setting(key, "true" if val else "false")
        else:
            await db.set_setting(key, str(val))

    await request.app.state.hub.broadcast_to_tv("config_updated", {"scope": "system"})
    return await get_system_settings(request)


@system_router.get("/tv-token")
async def get_tv_token(request: Request) -> dict:
    return {"tv_token": request.app.state.tv_token}


@system_router.post("/telegram/test")
async def test_telegram(body: TelegramTestBody, request: Request) -> dict:
    db = request.app.state.db
    token = body.token or await db.get_setting("telegram_token", "")
    chats = body.chat_ids if body.chat_ids is not None else await db.get_setting("telegram_chat_ids", "")
    try:
        return await request.app.state.telegram.send_test(token, chats)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Gửi tin test thất bại: {exc}") from exc


@system_router.get("/push/subscriptions")
async def list_push_subscriptions(request: Request) -> dict:
    rows = await request.app.state.db.fetch_all("SELECT * FROM push_subscriptions ORDER BY created_at DESC")
    return {"subscriptions": [format_push_summary(r) for r in rows]}


@system_router.post("/push/subscribe")
async def subscribe_push(body: PushSubscribeBody, request: Request) -> dict:
    db = request.app.state.db
    sid = f"ps_{uuid.uuid4().hex[:10]}"
    ts = now_iso(db.settings.timezone)
    await db.execute(
        """
        INSERT INTO push_subscriptions (id, endpoint, p256dh, auth, user_agent, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(endpoint) DO UPDATE SET
            p256dh = excluded.p256dh,
            auth = excluded.auth,
            user_agent = excluded.user_agent
        """,
        (sid, body.endpoint, body.p256dh, body.auth, body.user_agent, ts),
    )
    return {"ok": True}


@system_router.delete("/push/subscribe")
async def unsubscribe_push(request: Request, endpoint: str = Query(...)) -> dict:
    await request.app.state.db.execute("DELETE FROM push_subscriptions WHERE endpoint = ?", (endpoint,))
    return {"ok": True}
