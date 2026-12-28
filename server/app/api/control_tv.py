from __future__ import annotations

import json
import uuid
from datetime import timedelta
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.api.profiles import serialize_profile
from app.integrations.web_push import notify_web_push
from app.quiz.engine import (
    compute_daily_limit_min,
    generate_quiz_pack,
    get_or_create_daily_usage,
    record_quiz_completion,
)
from app.security import ParentDep, TvDep, verify_secret
from app.services import grant_bonus_minutes
from app.timeutil import now_iso, now_local, today_str

control_router = APIRouter(prefix="/api/control", tags=["control"], dependencies=[ParentDep])
tv_router = APIRouter(prefix="/api/tv", tags=["tv"])


class AddMinutesBody(BaseModel):
    child_id: str
    minutes: int = Field(ge=1, le=240)


class AdultModeBody(BaseModel):
    enabled: bool
    duration_min: int | None = Field(default=120, ge=5, le=720)


class VerifyPinBody(BaseModel):
    pin: str = Field(min_length=4, max_length=6)
    child_id: str | None = None


class QuizStartBody(BaseModel):
    child_id: str
    count: int | None = Field(default=None, ge=1, le=50)
    exclude_ids: list[str] = Field(default_factory=list)


class UnlockDirectBody(BaseModel):
    child_id: str


class QuizAttemptItem(BaseModel):
    question_id: str = ""
    subject_id: str = "math"
    topic: str = ""
    is_correct: bool


class QuizCompleteBody(BaseModel):
    child_id: str
    results: list[QuizAttemptItem]
    grant_session: bool = True


class OvertimeCreateBody(BaseModel):
    child_id: str
    requested_minutes: int = Field(ge=1, le=120)
    reason: str = Field(default="", max_length=200)


class HeartbeatBody(BaseModel):
    mode: str = Field(default="lock", pattern="^(lock|quiz|watch|timeout|bedtime|adult)$")
    active_child_id: str | None = None
    active_app_package: str | None = None
    active_app_label: str | None = None
    used_delta_sec: int = Field(default=0, ge=0, le=300)
    session_remaining_sec: int = Field(default=0, ge=0)
    adult_mode: bool = False
    apk_version: str | None = None


class AppSyncItem(BaseModel):
    package_name: str = Field(min_length=1, max_length=200)
    label: str = Field(min_length=1, max_length=100)


class AppSyncBody(BaseModel):
    apps: list[AppSyncItem]


# ==================== PARENT CONTROL ROUTES ====================

@control_router.get("/live")
async def get_live_status(request: Request) -> dict:
    db = request.app.state.db
    state = dict(request.app.state.hub.tv_live_state)
    pending = await db.fetch_one("SELECT COUNT(*) AS c FROM overtime_requests WHERE status = 'pending'")
    state["pending_overtime_count"] = int(pending["c"]) if pending else 0
    return state


@control_router.post("/lock")
async def lock_tv(request: Request) -> dict:
    hub = request.app.state.hub
    hub.update_live(mode="lock", adult_mode=False, adult_expires_at=None)
    sent = await hub.broadcast_to_tv("control_command", {"command": "lock"})
    await hub.broadcast_to_parents("live_update", dict(hub.tv_live_state))
    return {"ok": True, "delivered_tv_clients": sent}


@control_router.post("/add-minutes")
async def add_minutes(body: AddMinutesBody, request: Request) -> dict:
    res = await grant_bonus_minutes(request.app.state, body.child_id, body.minutes)
    await request.app.state.hub.broadcast_to_parents("config_updated", {"scope": "usage"})
    return {"ok": True, **res}


@control_router.post("/adult-mode")
async def set_adult_mode(body: AdultModeBody, request: Request) -> dict:
    hub = request.app.state.hub
    tz = request.app.state.db.settings.timezone
    exp = None
    if body.enabled and body.duration_min:
        exp = (now_local(tz) + timedelta(minutes=body.duration_min)).isoformat(timespec="seconds")
    hub.update_live(
        mode="adult" if body.enabled else "lock",
        adult_mode=body.enabled,
        adult_expires_at=exp,
    )
    await hub.broadcast_to_tv(
        "control_command",
        {"command": "adult_mode", "enabled": body.enabled, "duration_min": body.duration_min, "expires_at": exp},
    )
    await hub.broadcast_to_parents("live_update", dict(hub.tv_live_state))
    return {"ok": True, "adult_mode": body.enabled, "expires_at": exp}


@control_router.post("/standby")
async def standby_tv(request: Request) -> dict:
    hub = request.app.state.hub
    hub.update_live(mode="timeout", adult_mode=False)
    sent = await hub.broadcast_to_tv("control_command", {"command": "standby"})
    await hub.broadcast_to_parents("live_update", dict(hub.tv_live_state))
    return {"ok": True, "delivered_tv_clients": sent}


@control_router.get("/apps")
async def list_tv_apps(request: Request) -> dict:
    rows = await request.app.state.db.fetch_all(
        "SELECT * FROM tv_apps ORDER BY is_system_locked DESC, label ASC"
    )
    for r in rows:
        r["is_system_locked"] = bool(r["is_system_locked"])
    return {"apps": rows}


# ==================== TV DEVICE ROUTES (require X-TV-Token) ====================

@tv_router.get("/bootstrap", dependencies=[TvDep])
async def tv_bootstrap(request: Request) -> dict:
    db = request.app.state.db
    settings = await db.get_all_settings()
    profiles_rows = await db.fetch_all(
        "SELECT * FROM child_profiles WHERE archived = 0 ORDER BY sort_order, created_at"
    )
    profiles = [await serialize_profile(db, r) for r in profiles_rows]
    subjects = await db.fetch_all("SELECT * FROM subjects ORDER BY sort_order, created_at")
    for s in subjects:
        s["tts_enabled"] = bool(s["tts_enabled"])
        s["is_builtin"] = bool(s["is_builtin"])
        s["has_generator"] = bool(s["has_generator"])

    # Small offline fallback pack per profile so TV keeps working if LAN drops
    offline_questions: dict[str, list[dict[str, Any]]] = {}
    for p in profiles:
        offline_questions[p["id"]] = await generate_quiz_pack(db, p["id"], count=18)

    return {
        "server_time": now_iso(db.settings.timezone),
        "profiles": profiles,
        "subjects": subjects,
        "settings": {
            "warn1_min": int(settings.get("warn1_min", "5")),
            "warn2_min": int(settings.get("warn2_min", "1")),
            "show_mini_timer": settings.get("show_mini_timer", "true").lower() == "true",
            "tts_warning": settings.get("tts_warning", "true").lower() == "true",
            "sfx_enabled": settings.get("sfx_enabled", "true").lower() == "true",
            "tts_read_questions": settings.get("tts_read_questions", "true").lower() == "true",
            "standby_sec": int(settings.get("standby_sec", "60")),
            "hdmi_cec_enabled": settings.get("hdmi_cec_enabled", "true").lower() == "true",
            "adult_auto_lock": settings.get("adult_auto_lock", "120"),
            "parent_pin_hash": settings.get("parent_pin_hash", ""),
        },
        "offline_questions": offline_questions,
    }


@tv_router.post("/verify-pin", dependencies=[TvDep])
async def tv_verify_pin(body: VerifyPinBody, request: Request) -> dict:
    db = request.app.state.db
    if body.child_id:
        child = await db.fetch_one(
            "SELECT child_pin_enabled, child_pin FROM child_profiles WHERE id = ? AND archived = 0",
            (body.child_id,),
        )
        if not child:
            raise HTTPException(status_code=404, detail="Không tìm thấy hồ sơ bé.")
        if not child["child_pin_enabled"]:
            return {"ok": True, "scope": "child"}
        return {"ok": body.pin == (child["child_pin"] or ""), "scope": "child"}

    stored_hash = await db.get_setting("parent_pin_hash", "")
    ok = verify_secret(body.pin, stored_hash)
    if ok:
        request.app.state.hub.update_live(mode="adult", adult_mode=True)
        await request.app.state.hub.broadcast_to_parents("live_update", dict(request.app.state.hub.tv_live_state))
    return {"ok": ok, "scope": "parent"}


@tv_router.post("/unlock-direct", dependencies=[TvDep])
async def tv_unlock_direct(body: UnlockDirectBody, request: Request) -> dict:
    db = request.app.state.db
    profile = await db.fetch_one(
        "SELECT * FROM child_profiles WHERE id = ? AND archived = 0", (body.child_id,)
    )
    if not profile:
        raise HTTPException(status_code=404, detail="Không tìm thấy hồ sơ bé.")
    if bool(profile.get("require_quiz_to_unlock", 1)):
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
    hub.update_live(
        mode="watch",
        active_child_id=body.child_id,
        active_child_name=profile["name"],
        session_remaining_sec=granted_sec,
    )
    await hub.broadcast_to_parents("tv_unlocked", result)
    await hub.broadcast_to_parents("live_update", dict(hub.tv_live_state))
    if profile["notify_on_unlock"]:
        unlock_msg = f"📺 {profile['name']} vừa mở TV trực tiếp (không cần làm bài, mở {result['granted_minutes']} phút)."
        await request.app.state.telegram.send_message(unlock_msg)
        await request.app.state.zalo.send_message(unlock_msg)
        await notify_web_push(
            db,
            "Pipo KidTV",
            f"{profile['name']} vừa mở TV trực tiếp ({result['granted_minutes']} phút)",
        )
    return result


@tv_router.post("/quiz/start", dependencies=[TvDep])
async def tv_quiz_start(body: QuizStartBody, request: Request) -> dict:
    db = request.app.state.db
    try:
        questions = await generate_quiz_pack(
            db, body.child_id, count=body.count, exclude_ids=body.exclude_ids
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"child_id": body.child_id, "questions": questions}


@tv_router.post("/quiz/complete", dependencies=[TvDep])
async def tv_quiz_complete(body: QuizCompleteBody, request: Request) -> dict:
    db = request.app.state.db
    try:
        result = await record_quiz_completion(
            db,
            body.child_id,
            [r.model_dump() for r in body.results],
            grant_session=body.grant_session,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    profile = await db.fetch_one("SELECT notify_on_unlock FROM child_profiles WHERE id = ?", (body.child_id,))
    hub = request.app.state.hub
    hub.update_live(
        mode="watch",
        active_child_id=body.child_id,
        active_child_name=result["child_name"],
        session_remaining_sec=result["granted_seconds"],
    )
    await hub.broadcast_to_parents("tv_unlocked", result)
    await hub.broadcast_to_parents("live_update", dict(hub.tv_live_state))
    if profile and profile["notify_on_unlock"]:
        quiz_msg = f"📺 {result['child_name']} vừa mở khóa TV ({result['correct_count']}/{result['total_count']} câu đúng, +{result['stars_earned']} ⭐, mở {result['granted_minutes']} phút)."
        await request.app.state.telegram.send_message(quiz_msg)
        await request.app.state.zalo.send_message(quiz_msg)
        await notify_web_push(
            db,
            "Pipo KidTV",
            f"{result['child_name']} vừa mở khóa TV ({result['granted_minutes']} phút)",
        )
    return result


@tv_router.post("/overtime-request", dependencies=[TvDep], status_code=status.HTTP_201_CREATED)
async def tv_overtime_request(body: OvertimeCreateBody, request: Request) -> dict:
    db = request.app.state.db
    profile = await db.fetch_one(
        "SELECT * FROM child_profiles WHERE id = ? AND archived = 0", (body.child_id,)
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
    await db.conn.execute(
        """
        INSERT INTO overtime_requests (id, child_id, requested_minutes, reason, status, created_at)
        VALUES (?, ?, ?, ?, 'pending', ?)
        """,
        (req_id, body.child_id, body.requested_minutes, body.reason.strip(), ts),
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
        "requested_minutes": body.requested_minutes,
        "approved_minutes": None,
        "reason": body.reason.strip(),
        "status": "pending",
        "created_at": ts,
    }
    await request.app.state.hub.broadcast_to_parents("overtime_created", payload)
    await request.app.state.telegram.notify_overtime_request(payload)
    await request.app.state.zalo.notify_overtime_request(payload)
    await notify_web_push(
        db,
        "🙏 Yêu cầu xin thêm giờ",
        f"{profile['name']} xin +{body.requested_minutes} phút: {body.reason.strip()}",
    )
    return payload


@tv_router.post("/messages/{message_id}/ack", dependencies=[TvDep])
async def tv_ack_message(message_id: str, request: Request) -> dict:
    db = request.app.state.db
    existing = await db.fetch_one("SELECT * FROM tv_messages WHERE id = ?", (message_id,))
    if not existing:
        raise HTTPException(status_code=404, detail="Không tìm thấy tin nhắn.")
    ts = now_iso(db.settings.timezone)
    acked_by = request.app.state.hub.tv_live_state.get("active_child_name") or "Bé"
    await db.execute(
        "UPDATE tv_messages SET status = 'acked', acked_by = ?, acked_at = ? WHERE id = ?",
        (acked_by, ts, message_id),
    )
    payload = {"id": message_id, "status": "acked", "acked_by": acked_by, "acked_at": ts}
    await request.app.state.hub.broadcast_to_parents("message_acked", payload)
    ack_msg = f"✅ {acked_by} đã bấm OK xác nhận đọc tin nhắn: \"{existing['text']}\""
    await request.app.state.telegram.send_message(ack_msg)
    await request.app.state.zalo.send_message(ack_msg)
    return payload


@tv_router.post("/heartbeat", dependencies=[TvDep])
async def tv_heartbeat(body: HeartbeatBody, request: Request) -> dict:
    db = request.app.state.db
    child_name = None
    remaining_daily_sec = None
    if body.active_child_id:
        p = await db.fetch_one("SELECT * FROM child_profiles WHERE id = ?", (body.active_child_id,))
        if p:
            child_name = p["name"]
            today = today_str(db.settings.timezone)
            usage = await get_or_create_daily_usage(db, body.active_child_id, today)
            if body.used_delta_sec > 0 and not body.adult_mode and body.mode == "watch":
                new_used = int(usage["used_seconds"]) + body.used_delta_sec
                await db.execute(
                    "UPDATE daily_usage SET used_seconds = ? WHERE date_str = ? AND child_id = ?",
                    (new_used, today, body.active_child_id),
                )
                usage["used_seconds"] = new_used
            daily_limit = compute_daily_limit_min(p, usage, db.settings.timezone)
            remaining_daily_sec = max(0, daily_limit * 60 - int(usage["used_seconds"]))

    hub = request.app.state.hub
    state = hub.update_live(
        online=True,
        mode=body.mode,
        active_child_id=body.active_child_id,
        active_child_name=child_name or hub.tv_live_state.get("active_child_name"),
        active_app_package=body.active_app_package,
        active_app_label=body.active_app_label or body.active_app_package or "Đang chờ",
        session_remaining_sec=body.session_remaining_sec,
        adult_mode=body.adult_mode,
        apk_version=body.apk_version,
    )
    await hub.broadcast_to_parents("live_update", state)
    return {"ok": True, "server_time": now_iso(db.settings.timezone), "remaining_daily_sec": remaining_daily_sec}


@tv_router.post("/apps/sync", dependencies=[TvDep])
async def tv_sync_apps(body: AppSyncBody, request: Request) -> dict:
    db = request.app.state.db
    ts = now_iso(db.settings.timezone)
    locked_packages = {"com.android.settings", "com.google.android.packageinstaller"}
    profiles = await db.fetch_all("SELECT id FROM child_profiles")

    for app in body.apps:
        is_locked = 1 if app.package_name in locked_packages else 0
        await db.conn.execute(
            """
            INSERT INTO tv_apps (package_name, label, is_system_locked, last_seen_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(package_name) DO UPDATE SET
                label = excluded.label,
                is_system_locked = MAX(tv_apps.is_system_locked, excluded.is_system_locked),
                last_seen_at = excluded.last_seen_at
            """,
            (app.package_name, app.label, is_locked, ts),
        )
        default_allow = 0 if (is_locked or app.package_name == "com.android.vending") else 1
        for p in profiles:
            await db.conn.execute(
                "INSERT OR IGNORE INTO child_app_rules (child_id, package_name, allowed) VALUES (?, ?, ?)",
                (p["id"], app.package_name, default_allow),
            )
    await db.conn.commit()
    await request.app.state.hub.broadcast_to_parents("config_updated", {"scope": "apps"})
    return {"ok": True, "synced": len(body.apps)}


@tv_router.get("/app-version")
async def tv_app_version(request: Request) -> dict:
    db = request.app.state.db
    code = int(await db.get_setting("tv_apk_version_code", "1"))
    name = await db.get_setting("tv_apk_version_name", "1.0.0")
    apk_path: Path = db.settings.apk_dir / "pipo-kidtv-tv.apk"
    return {
        "version_code": code,
        "version_name": name,
        "apk_available": apk_path.is_file(),
        "download_url": "/api/tv/app-apk",
    }


@tv_router.get("/app-apk")
async def tv_app_apk(request: Request) -> FileResponse:
    apk_path: Path = request.app.state.db.settings.apk_dir / "pipo-kidtv-tv.apk"
    if not apk_path.is_file():
        raise HTTPException(status_code=404, detail="Chưa có file APK phát hành trên server.")
    return FileResponse(apk_path, filename="pipo-kidtv-tv.apk", media_type="application/vnd.android.package-archive")


# Keep json import referenced cleanly
_ = json.dumps
