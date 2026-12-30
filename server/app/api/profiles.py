from __future__ import annotations

import json
import re
import uuid
from pathlib import Path
from typing import Any

from fastapi import APIRouter, File, HTTPException, Request, UploadFile, status
from pydantic import BaseModel, Field

from app.audit import actor_label, audit_from_principal
from app.db.database import OWNER_FAMILY_ID, is_allowed_by_default
from app.licensing import ensure_quota
from app.quiz.engine import compute_daily_limit_min, get_or_create_daily_usage
from app.quiz.grades import normalize_grade, sanitize_quiz_grades
from app.security import ActiveFamilyDep, ParentDep, Principal, hash_secret
from app.services import redeem_child_stars
from app.timeutil import now_iso, parse_hhmm, today_str

router = APIRouter(prefix="/api/profiles", tags=["profiles"], dependencies=[ParentDep])


class ProfileCreate(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    grade: str = Field(default="Lớp 1", min_length=1, max_length=40)
    grade_group: str | None = None
    quiz_grades: list[str] | None = None
    avatar: str = "🧒"
    color: str = "#48B158"
    bg_soft: str = "#DCFCE7"
    unlock_mode: str = "session"
    require_quiz_to_unlock: bool = True
    questions_to_unlock: int = Field(default=5, ge=1, le=20)
    session_duration_min: int = Field(default=30, ge=5, le=240)
    weekday_limit_min: int = Field(default=60, ge=10, le=600)
    weekend_limit_min: int = Field(default=120, ge=10, le=720)


class ProfilePatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=60)
    grade: str | None = None
    grade_group: str | None = None
    quiz_grades: list[str] | None = None
    avatar: str | None = None
    color: str | None = None
    bg_soft: str | None = None
    unlock_mode: str | None = None
    require_quiz_to_unlock: bool | None = None
    questions_to_unlock: int | None = Field(default=None, ge=1, le=20)
    session_duration_min: int | None = Field(default=None, ge=5, le=240)
    wrong_penalty_extra_q: int | None = Field(default=None, ge=0, le=5)
    wrong_lock_sec: int | None = Field(default=None, ge=0, le=15)
    weekday_limit_min: int | None = Field(default=None, ge=10, le=600)
    weekend_limit_min: int | None = Field(default=None, ge=10, le=720)
    max_overtime_per_day: int | None = Field(default=None, ge=0, le=20)
    allow_earn_by_quiz: bool | None = None
    child_pin_enabled: bool | None = None
    child_pin: str | None = Field(default=None, max_length=6)
    notify_on_unlock: bool | None = None
    star_reward_target: int | None = Field(default=None, ge=10, le=500)
    star_reward_min: int | None = Field(default=None, ge=5, le=120)
    subject_weights: dict[str, int] | None = None
    pinned_exam_packs: list[str] | None = None


class ScheduleCreate(BaseModel):
    label: str = Field(min_length=1, max_length=80)
    start_hhmm: str
    end_hhmm: str
    days_mask: int = Field(default=127, ge=1, le=127)
    enabled: bool = True


class SchedulePatch(BaseModel):
    label: str | None = None
    start_hhmm: str | None = None
    end_hhmm: str | None = None
    days_mask: int | None = Field(default=None, ge=1, le=127)
    enabled: bool | None = None


class AppRuleUpdate(BaseModel):
    allowed: bool


def _infer_grade_group(grade: str) -> str:
    return normalize_grade(grade)


async def serialize_profile(db: Any, row: dict[str, Any], *, include_pin_hash: bool = False) -> dict[str, Any]:
    schedules = await db.fetch_all(
        "SELECT * FROM blocked_schedules WHERE child_id = ? ORDER BY start_hhmm",
        (row["id"],),
    )
    child_fam = row.get("family_id") or OWNER_FAMILY_ID
    apps = await db.fetch_all(
        """
        SELECT a.package_name, a.label, a.is_system_locked, a.last_seen_at, r.allowed
        FROM tv_apps a
        LEFT JOIN child_app_rules r
            ON r.family_id = a.family_id AND r.package_name = a.package_name AND r.child_id = ?
        WHERE a.family_id = ?
        ORDER BY a.is_system_locked DESC, a.label ASC
        """,
        (row["id"], child_fam),
    )
    today = today_str(db.settings.timezone)
    usage = await get_or_create_daily_usage(db, row["id"], today)
    daily_limit_min = compute_daily_limit_min(row, usage, db.settings.timezone)
    used_min = int(usage["used_seconds"]) // 60

    primary_grade = normalize_grade(row.get("grade_group") or row.get("grade"))
    try:
        raw_qg = json.loads(row.get("quiz_grades_json") or "[]")
    except json.JSONDecodeError:
        raw_qg = []
    quiz_grades = sanitize_quiz_grades(raw_qg if isinstance(raw_qg, list) else None, primary_grade)
    try:
        raw_pinned = json.loads(row.get("pinned_exam_packs_json") or "[]")
    except json.JSONDecodeError:
        raw_pinned = []
    pinned_exam_packs = [str(p).strip() for p in raw_pinned if str(p).strip()] if isinstance(raw_pinned, list) else []

    return {
        "id": row["id"],
        "name": row["name"],
        "grade": row["grade"],
        "grade_group": primary_grade,
        "quiz_grades": quiz_grades,
        "avatar": row["avatar"],
        "avatar_url": row.get("avatar_url") or "",
        "color": row["color"],
        "bg_soft": row["bg_soft"],
        "stars": int(row["stars"]),
        "streak": int(row["streak"]),
        "last_active_date": row["last_active_date"],
        "unlock_mode": row["unlock_mode"],
        "require_quiz_to_unlock": bool(row.get("require_quiz_to_unlock", 1)),
        "questions_to_unlock": int(row["questions_to_unlock"]),
        "session_duration_min": int(row["session_duration_min"]),
        "wrong_penalty_extra_q": int(row["wrong_penalty_extra_q"]),
        "wrong_lock_sec": int(row["wrong_lock_sec"]),
        "weekday_limit_min": int(row["weekday_limit_min"]),
        "weekend_limit_min": int(row["weekend_limit_min"]),
        "max_overtime_per_day": int(row["max_overtime_per_day"]),
        "allow_earn_by_quiz": bool(row["allow_earn_by_quiz"]),
        "child_pin_enabled": bool(row["child_pin_enabled"]),
        "child_pin": "",
        "child_pin_set": bool(row.get("child_pin")),
        "child_pin_length": int(row.get("child_pin_length") or 0),
        **({"child_pin_hash": row.get("child_pin") or ""} if include_pin_hash else {}),
        "notify_on_unlock": bool(row["notify_on_unlock"]),
        "star_reward_target": int(row["star_reward_target"]),
        "star_reward_min": int(row["star_reward_min"]),
        "subject_weights": json.loads(row["subject_weights_json"] or "{}"),
        "pinned_exam_packs": pinned_exam_packs,
        "today_used_seconds": int(usage["used_seconds"]),
        "today_used_min": used_min,
        "today_limit_min": daily_limit_min,
        "today_remaining_min": max(0, daily_limit_min - used_min),
        "today_bonus_min": int(usage["bonus_minutes_granted"]),
        "today_overtime_requests": int(usage["overtime_requests_count"]),
        "session_expires_at": usage.get("session_expires_at"),
        "blocked_schedules": [
            {
                "id": s["id"],
                "child_id": s["child_id"],
                "label": s["label"],
                "start_hhmm": s["start_hhmm"],
                "end_hhmm": s["end_hhmm"],
                "days_mask": int(s["days_mask"]),
                "enabled": bool(s["enabled"]),
            }
            for s in schedules
        ],
        "apps": [
            {
                "package_name": a["package_name"],
                "label": a["label"],
                "is_system_locked": bool(a["is_system_locked"]),
                "allowed": (
                    is_allowed_by_default(a["package_name"], bool(a["is_system_locked"]))
                    if a["is_system_locked"] or a["allowed"] is None
                    else bool(a["allowed"])
                ),
                "last_seen_at": a["last_seen_at"],
            }
            for a in apps
        ],
    }


async def _notify_config_changed(request: Request) -> None:
    fam_id = request.state.family_id
    await request.app.state.hub.broadcast_to_tv(
        "config_updated", {"scope": "profiles"}, family_id=fam_id
    )
    await request.app.state.hub.broadcast_to_parents(
        "config_updated", {"scope": "profiles"}, family_id=fam_id
    )


@router.get("")
async def list_profiles(request: Request) -> dict:
    db = request.app.state.db
    fam_id = request.state.family_id
    rows = await db.fetch_all(
        "SELECT * FROM child_profiles WHERE family_id = ? AND archived = 0 ORDER BY sort_order, created_at",
        (fam_id,),
    )
    items = [await serialize_profile(db, r) for r in rows]
    return {"profiles": items}


@router.post("", status_code=status.HTTP_201_CREATED, dependencies=[ActiveFamilyDep])
async def create_profile(body: ProfileCreate, request: Request) -> dict:
    db = request.app.state.db
    fam_id = request.state.family_id
    await ensure_quota(db, fam_id, "children")
    if body.unlock_mode not in ("session", "daily"):
        raise HTTPException(status_code=400, detail="unlock_mode phải là 'session' hoặc 'daily'.")
    pid = f"kid_{uuid.uuid4().hex[:8]}"
    gg = normalize_grade(body.grade_group or body.grade)
    qg = sanitize_quiz_grades(body.quiz_grades, gg)
    subjects = await db.fetch_all(
        "SELECT id FROM subjects WHERE family_id IS NULL OR family_id = ?",
        (fam_id,),
    )
    weights = {s["id"]: (50 if s["id"] in ("math", "eng") else 0) for s in subjects}
    ts = now_iso(db.settings.timezone)
    await db.conn.execute(
        """
        INSERT INTO child_profiles (
            id, family_id, name, grade, grade_group, quiz_grades_json, avatar, color, bg_soft,
            unlock_mode, require_quiz_to_unlock, questions_to_unlock, session_duration_min,
            weekday_limit_min, weekend_limit_min, subject_weights_json, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            pid,
            fam_id,
            body.name.strip(),
            gg,
            gg,
            json.dumps(qg, ensure_ascii=False),
            body.avatar,
            body.color,
            body.bg_soft,
            body.unlock_mode,
            1 if body.require_quiz_to_unlock else 0,
            body.questions_to_unlock,
            body.session_duration_min,
            body.weekday_limit_min,
            body.weekend_limit_min,
            json.dumps(weights),
            ts,
        ),
    )
    apps = await db.fetch_all(
        "SELECT package_name, is_system_locked FROM tv_apps WHERE family_id = ?",
        (fam_id,),
    )
    for app_row in apps:
        await db.conn.execute(
            "INSERT OR IGNORE INTO child_app_rules (family_id, child_id, package_name, allowed) VALUES (?, ?, ?, ?)",
            (
                fam_id,
                pid,
                app_row["package_name"],
                1 if is_allowed_by_default(app_row["package_name"], bool(app_row["is_system_locked"])) else 0,
            ),
        )
    await db.conn.commit()
    principal: Principal = request.state.principal
    await audit_from_principal(
        db,
        principal,
        category="profile",
        action="create",
        summary=f"{actor_label(principal)} tạo hồ sơ bé {body.name.strip()} ({gg})",
        target_type="child",
        target_id=pid,
        meta={"name": body.name.strip(), "grade": gg},
    )
    await _notify_config_changed(request)
    row = await db.fetch_one("SELECT * FROM child_profiles WHERE id = ?", (pid,))
    assert row is not None
    return await serialize_profile(db, row)


@router.patch("/{profile_id}", dependencies=[ActiveFamilyDep])
async def update_profile(profile_id: str, body: ProfilePatch, request: Request) -> dict:
    db = request.app.state.db
    fam_id = request.state.family_id
    existing = await db.fetch_one(
        "SELECT * FROM child_profiles WHERE id = ? AND family_id = ? AND archived = 0",
        (profile_id, fam_id),
    )
    if not existing:
        raise HTTPException(status_code=404, detail="Không tìm thấy hồ sơ bé.")

    updates: dict[str, Any] = {}
    data = body.model_dump(exclude_unset=True)
    if "child_pin" in data and data["child_pin"] is None:
        data["child_pin"] = ""
    # Every column is NOT NULL: an explicit null means "leave it as it is".
    data = {k: v for k, v in data.items() if v is not None}
    if "unlock_mode" in data and data["unlock_mode"] not in ("session", "daily"):
        raise HTTPException(status_code=400, detail="unlock_mode phải là 'session' hoặc 'daily'.")
    if "subject_weights" in data and data["subject_weights"] is not None:
        updates["subject_weights_json"] = json.dumps(
            {str(k): max(0, int(v)) for k, v in data.pop("subject_weights").items()}
        )
    if "pinned_exam_packs" in data and data["pinned_exam_packs"] is not None:
        cleaned_pins = list(
            dict.fromkeys(str(p).strip() for p in data.pop("pinned_exam_packs") if str(p).strip())
        )
        updates["pinned_exam_packs_json"] = json.dumps(cleaned_pins, ensure_ascii=False)
    if "grade" in data and data["grade"] is not None:
        exact_g = normalize_grade(data["grade"])
        data["grade"] = exact_g
        data["grade_group"] = exact_g
    elif "grade_group" in data and data["grade_group"] is not None:
        exact_g = normalize_grade(data["grade_group"])
        data["grade_group"] = exact_g
    if "quiz_grades" in data and data["quiz_grades"] is not None:
        primary_g = data.get("grade_group") or normalize_grade(existing["grade_group"] or existing["grade"])
        updates["quiz_grades_json"] = json.dumps(
            sanitize_quiz_grades(data.pop("quiz_grades"), primary_g),
            ensure_ascii=False,
        )
    elif "grade_group" in data and data["grade_group"] is not None:
        try:
            cur_qg = json.loads(existing.get("quiz_grades_json") or "[]")
        except json.JSONDecodeError:
            cur_qg = []
        merged = sanitize_quiz_grades([*cur_qg, data["grade_group"]], data["grade_group"])
        updates["quiz_grades_json"] = json.dumps(merged, ensure_ascii=False)
    if "child_pin" in data:
        raw_pin = str(data.pop("child_pin") or "").strip()
        pin_enabled = data.get("child_pin_enabled")
        if pin_enabled is None:
            pin_enabled = bool(existing["child_pin_enabled"])
        if raw_pin:
            if not re.fullmatch(r"[0-9]{4,6}", raw_pin):
                if pin_enabled:
                    raise HTTPException(
                        status_code=400, detail="Mã PIN riêng của bé phải gồm 4–6 chữ số."
                    )
                updates["child_pin"] = ""
                updates["child_pin_length"] = 0
            else:
                updates["child_pin"] = hash_secret(raw_pin)
                updates["child_pin_length"] = len(raw_pin)
    bool_fields = {"require_quiz_to_unlock", "allow_earn_by_quiz", "child_pin_enabled", "notify_on_unlock"}
    for k, v in data.items():
        if k in bool_fields:
            updates[k] = 1 if v else 0
        else:
            updates[k] = v

    if updates:
        set_clause = ", ".join(f"{k} = ?" for k in updates)
        params = (*updates.values(), profile_id, fam_id)
        await db.execute(
            f"UPDATE child_profiles SET {set_clause} WHERE id = ? AND family_id = ?", params
        )
        await _notify_config_changed(request)

    row = await db.fetch_one(
        "SELECT * FROM child_profiles WHERE id = ? AND family_id = ?", (profile_id, fam_id)
    )
    assert row is not None
    return await serialize_profile(db, row)


@router.delete("/{profile_id}", dependencies=[ActiveFamilyDep])
async def delete_profile(profile_id: str, request: Request) -> dict:
    db = request.app.state.db
    fam_id = request.state.family_id
    exists = await db.fetch_one(
        "SELECT id, name FROM child_profiles WHERE id = ? AND family_id = ? AND archived = 0",
        (profile_id, fam_id),
    )
    if not exists:
        raise HTTPException(status_code=404, detail="Không tìm thấy hồ sơ bé.")
    cnt = await db.fetch_one(
        "SELECT COUNT(*) AS c FROM child_profiles WHERE family_id = ? AND archived = 0",
        (fam_id,),
    )
    if cnt and int(cnt["c"]) <= 1:
        raise HTTPException(status_code=400, detail="Cần giữ lại ít nhất 1 hồ sơ bé.")
    await db.execute(
        "UPDATE child_profiles SET archived = 1 WHERE id = ? AND family_id = ?",
        (profile_id, fam_id),
    )
    principal: Principal = request.state.principal
    await audit_from_principal(
        db,
        principal,
        category="profile",
        action="delete",
        summary=f"{actor_label(principal)} xóa hồ sơ bé {exists['name']}",
        target_type="child",
        target_id=profile_id,
    )
    await _notify_config_changed(request)
    return {"ok": True}


@router.post("/{profile_id}/schedules", status_code=status.HTTP_201_CREATED, dependencies=[ActiveFamilyDep])
async def add_schedule(profile_id: str, body: ScheduleCreate, request: Request) -> dict:
    db = request.app.state.db
    fam_id = request.state.family_id
    exists = await db.fetch_one(
        "SELECT id FROM child_profiles WHERE id = ? AND family_id = ? AND archived = 0",
        (profile_id, fam_id),
    )
    if not exists:
        raise HTTPException(status_code=404, detail="Không tìm thấy hồ sơ bé.")
    try:
        parse_hhmm(body.start_hhmm)
        parse_hhmm(body.end_hhmm)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    sid = f"bs_{uuid.uuid4().hex[:10]}"
    await db.execute(
        """
        INSERT INTO blocked_schedules (id, child_id, label, start_hhmm, end_hhmm, days_mask, enabled)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (sid, profile_id, body.label.strip(), body.start_hhmm, body.end_hhmm, body.days_mask, 1 if body.enabled else 0),
    )
    await _notify_config_changed(request)
    return {
        "id": sid,
        "child_id": profile_id,
        "label": body.label.strip(),
        "start_hhmm": body.start_hhmm,
        "end_hhmm": body.end_hhmm,
        "days_mask": body.days_mask,
        "enabled": body.enabled,
    }


@router.patch("/schedules/{schedule_id}", dependencies=[ActiveFamilyDep])
async def update_schedule(schedule_id: str, body: SchedulePatch, request: Request) -> dict:
    db = request.app.state.db
    fam_id = request.state.family_id
    existing = await db.fetch_one(
        """
        SELECT s.* FROM blocked_schedules s
        JOIN child_profiles p ON p.id = s.child_id
        WHERE s.id = ? AND p.family_id = ?
        """,
        (schedule_id, fam_id),
    )
    if not existing:
        raise HTTPException(status_code=404, detail="Không tìm thấy khung giờ cấm.")
    data = body.model_dump(exclude_unset=True, exclude_none=True)
    for tfield in ("start_hhmm", "end_hhmm"):
        if tfield in data and data[tfield] is not None:
            try:
                parse_hhmm(data[tfield])
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
    if "enabled" in data:
        data["enabled"] = 1 if data["enabled"] else 0
    if data:
        set_clause = ", ".join(f"{k} = ?" for k in data)
        await db.execute(f"UPDATE blocked_schedules SET {set_clause} WHERE id = ?", (*data.values(), schedule_id))
        await _notify_config_changed(request)
    row = await db.fetch_one("SELECT * FROM blocked_schedules WHERE id = ?", (schedule_id,))
    assert row is not None
    row["enabled"] = bool(row["enabled"])
    return row


@router.delete("/schedules/{schedule_id}", dependencies=[ActiveFamilyDep])
async def delete_schedule(schedule_id: str, request: Request) -> dict:
    db = request.app.state.db
    fam_id = request.state.family_id
    existing = await db.fetch_one(
        """
        SELECT s.id FROM blocked_schedules s
        JOIN child_profiles p ON p.id = s.child_id
        WHERE s.id = ? AND p.family_id = ?
        """,
        (schedule_id, fam_id),
    )
    if not existing:
        raise HTTPException(status_code=404, detail="Không tìm thấy khung giờ cấm.")
    await db.execute("DELETE FROM blocked_schedules WHERE id = ?", (schedule_id,))
    await _notify_config_changed(request)
    return {"ok": True}


@router.put("/{profile_id}/apps/{package_name}", dependencies=[ActiveFamilyDep])
async def update_app_rule(
    profile_id: str, package_name: str, body: AppRuleUpdate, request: Request
) -> dict:
    db = request.app.state.db
    fam_id = request.state.family_id
    child = await db.fetch_one(
        "SELECT id FROM child_profiles WHERE id = ? AND family_id = ? AND archived = 0",
        (profile_id, fam_id),
    )
    if not child:
        raise HTTPException(status_code=404, detail="Không tìm thấy hồ sơ bé.")
    app_row = await db.fetch_one(
        "SELECT * FROM tv_apps WHERE family_id = ? AND package_name = ?",
        (fam_id, package_name),
    )
    if not app_row:
        raise HTTPException(status_code=404, detail="Không tìm thấy ứng dụng trên TV.")
    if app_row["is_system_locked"] and body.allowed:
        raise HTTPException(
            status_code=400,
            detail="Ứng dụng hệ thống này được khóa bảo vệ bắt buộc.",
        )
    await db.execute(
        """
        INSERT INTO child_app_rules (family_id, child_id, package_name, allowed)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(child_id, package_name) DO UPDATE SET allowed = excluded.allowed
        """,
        (fam_id, profile_id, package_name, 1 if body.allowed else 0),
    )
    await _notify_config_changed(request)
    return {"child_id": profile_id, "package_name": package_name, "allowed": body.allowed}


@router.post("/{profile_id}/redeem-stars", dependencies=[ActiveFamilyDep])
async def redeem_stars(profile_id: str, request: Request) -> dict:
    try:
        res = await redeem_child_stars(
            request.app.state,
            profile_id,
            family_id=request.state.family_id,
            notify_tv=True,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc).strip("'\"")) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await _notify_config_changed(request)
    return res


MAX_AVATAR_BYTES = 5 * 1024 * 1024


def _detect_image_ext(data: bytes) -> str | None:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if data.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return ".gif"
    return None


def _remove_old_avatar_file(media_dir: Path, avatar_url: str) -> None:
    if not avatar_url or not avatar_url.startswith("/api/media/avatar_"):
        return
    fname = avatar_url.split("/api/media/", 1)[-1].strip()
    if not fname or "/" in fname or "\\" in fname or ".." in fname:
        return
    root = media_dir.resolve()
    target = (root / fname).resolve()
    if root in target.parents and target.is_file():
        target.unlink(missing_ok=True)


@router.post("/{profile_id}/avatar", dependencies=[ActiveFamilyDep])
async def upload_profile_avatar(
    profile_id: str, request: Request, file: UploadFile = File(...)
) -> dict:
    db = request.app.state.db
    fam_id = request.state.family_id
    existing = await db.fetch_one(
        "SELECT * FROM child_profiles WHERE id = ? AND family_id = ? AND archived = 0",
        (profile_id, fam_id),
    )
    if not existing:
        raise HTTPException(status_code=404, detail="Không tìm thấy hồ sơ bé.")

    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="File ảnh trống.")
    if len(data) > MAX_AVATAR_BYTES:
        raise HTTPException(status_code=400, detail="Ảnh đại diện vượt quá giới hạn 5 MB.")
    ext = _detect_image_ext(data)
    if not ext:
        raise HTTPException(
            status_code=400,
            detail="Chỉ hỗ trợ file ảnh PNG, JPG, WebP hoặc GIF hợp lệ.",
        )

    media_dir: Path = request.app.state.settings.media_dir
    media_dir.mkdir(parents=True, exist_ok=True)
    filename = f"avatar_{profile_id}_{uuid.uuid4().hex[:8]}{ext}"
    (media_dir / filename).write_bytes(data)

    old_url = str(existing.get("avatar_url") or "")
    _remove_old_avatar_file(media_dir, old_url)
    if old_url.startswith("/api/media/"):
        await db.conn.execute(
            "DELETE FROM media_files WHERE filename = ?",
            (old_url.split("/api/media/", 1)[-1].strip(),),
        )
    avatar_url = f"/api/media/{filename}"
    ts = now_iso(db.settings.timezone)
    await db.conn.execute(
        "INSERT OR REPLACE INTO media_files (filename, family_id, kind, created_at) VALUES (?, ?, 'avatar', ?)",
        (filename, fam_id, ts),
    )
    await db.conn.execute(
        "UPDATE child_profiles SET avatar_url = ? WHERE id = ? AND family_id = ?",
        (avatar_url, profile_id, fam_id),
    )
    await db.conn.commit()
    await _notify_config_changed(request)
    updated = await db.fetch_one(
        "SELECT * FROM child_profiles WHERE id = ? AND family_id = ?", (profile_id, fam_id)
    )
    assert updated is not None
    return await serialize_profile(db, updated)


@router.delete("/{profile_id}/avatar", dependencies=[ActiveFamilyDep])
async def delete_profile_avatar(profile_id: str, request: Request) -> dict:
    db = request.app.state.db
    fam_id = request.state.family_id
    existing = await db.fetch_one(
        "SELECT * FROM child_profiles WHERE id = ? AND family_id = ? AND archived = 0",
        (profile_id, fam_id),
    )
    if not existing:
        raise HTTPException(status_code=404, detail="Không tìm thấy hồ sơ bé.")

    media_dir: Path = request.app.state.settings.media_dir
    old_url = str(existing.get("avatar_url") or "")
    _remove_old_avatar_file(media_dir, old_url)
    if old_url.startswith("/api/media/"):
        await db.conn.execute(
            "DELETE FROM media_files WHERE filename = ?",
            (old_url.split("/api/media/", 1)[-1].strip(),),
        )
    await db.conn.execute(
        "UPDATE child_profiles SET avatar_url = '' WHERE id = ? AND family_id = ?",
        (profile_id, fam_id),
    )
    await db.conn.commit()
    await _notify_config_changed(request)
    updated = await db.fetch_one(
        "SELECT * FROM child_profiles WHERE id = ? AND family_id = ?", (profile_id, fam_id)
    )
    assert updated is not None
    return await serialize_profile(db, updated)
