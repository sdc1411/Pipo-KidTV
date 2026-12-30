from __future__ import annotations

import re
import sqlite3
import uuid
from datetime import date
from pathlib import Path
from typing import Any

from fastapi import APIRouter, File, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app import __version__
from app.api.analytics_system import download_system_backup, restore_system_backup
from app.api.google_oauth import (
    build_google_redirect_uri,
    derive_unique_username,
    get_auth_methods,
    get_google_oauth_config,
    normalize_email,
)
from app.db.database import OWNER_FAMILY_ID, OWNER_USER_ID
from app.licensing import (
    compute_effective_family_status,
    generate_activation_code,
    generate_temp_password,
    seed_new_family_defaults,
    sweep_expired_families,
)
from app.security import Principal, SuperDep, hash_secret
from app.timeutil import now_iso, now_local, today_str

admin_router = APIRouter(prefix="/api/admin", tags=["admin"], dependencies=[SuperDep])

_USERNAME_RE = re.compile(r"^[a-zA-Z0-9._-]{3,32}$")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class AdminFamilyCreateBody(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    owner_username: str | None = Field(default=None, max_length=32)
    owner_email: str | None = Field(default=None, max_length=120)
    owner_display_name: str = Field(default="Chủ gia đình", min_length=1, max_length=60)
    owner_password: str | None = Field(default=None, max_length=128)
    parent_pin: str = Field(default="1234", min_length=4, max_length=6)
    max_children: int = Field(default=3, ge=1, le=99)
    max_devices: int = Field(default=3, ge=1, le=99)
    ai_monthly_quota: int = Field(default=10, ge=0, le=500)
    expires_at: str | None = None
    notes: str = Field(default="", max_length=300)


class AdminFamilyPatchBody(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    max_children: int | None = Field(default=None, ge=1, le=99)
    max_devices: int | None = Field(default=None, ge=1, le=99)
    ai_monthly_quota: int | None = Field(default=None, ge=0, le=500)
    expires_at: str | None = None
    notes: str | None = Field(default=None, max_length=300)


class AdminResumeBody(BaseModel):
    expires_at: str | None = None


class AdminResetPasswordBody(BaseModel):
    new_password: str | None = Field(default=None, max_length=128)


class ActivationCodeCreateBody(BaseModel):
    note: str = Field(default="", max_length=160)
    count: int = Field(default=1, ge=1, le=10)
    max_children: int = Field(default=3, ge=1, le=99)
    max_devices: int = Field(default=3, ge=1, le=99)
    ai_monthly_quota: int = Field(default=10, ge=0, le=500)
    duration_days: int | None = Field(default=365, ge=1, le=3650)
    valid_until: str | None = None


class PlatformPatchBody(BaseModel):
    public_base_url: str | None = Field(default=None, max_length=200)
    default_ai_monthly_quota: int | None = Field(default=None, ge=0, le=500)
    server_ai_monthly_cap: int | None = Field(default=None, ge=0, le=100000)
    google_client_id: str | None = Field(default=None, max_length=200)
    google_client_secret: str | None = Field(default=None, max_length=200)
    password_login_enabled: bool | None = None


def _clean_date_or_none(val: str | None) -> str | None:
    if val is None:
        return None
    s = val.strip()
    if not s:
        return None
    short = s[:10]
    if not _DATE_RE.match(short):
        raise HTTPException(status_code=400, detail="Ngày phải theo định dạng YYYY-MM-DD.")
    date.fromisoformat(short)
    return short


def _days_left(expires_at: str | None, today_s: str) -> int | None:
    if not expires_at:
        return None
    try:
        d_exp = date.fromisoformat(str(expires_at)[:10])
        d_today = date.fromisoformat(today_s)
        return (d_exp - d_today).days
    except ValueError:
        return None


def _invite_url_for(code: str, public_base_url: str) -> str:
    base = public_base_url.strip().rstrip("/")
    return f"{base}/?invite={code}" if base else f"/?invite={code}"


async def _notify_license_changed(request: Request, family_id: str) -> None:
    await request.app.state.hub.broadcast_to_tv(
        "config_updated", {"scope": "license"}, family_id=family_id
    )
    await request.app.state.hub.broadcast_to_parents(
        "config_updated", {"scope": "license"}, family_id=family_id
    )


async def _serialize_family_row(
    db: Any, hub: Any, f: dict[str, Any], today_s: str, month_str: str
) -> dict[str, Any]:
    fid = str(f["id"])
    eff = compute_effective_family_status(str(f["status"]), f.get("expires_at"), today_s)
    d_left = _days_left(f.get("expires_at"), today_s)
    expiring_soon = eff == "active" and d_left is not None and d_left <= 14

    owner = await db.fetch_one(
        """
        SELECT id, username, email, display_name, role
        FROM users
        WHERE family_id = ? AND role IN ('owner', 'super_admin')
        ORDER BY CASE WHEN role = 'super_admin' THEN 0 ELSE 1 END, created_at ASC
        LIMIT 1
        """,
        (fid,),
    )
    mem_row = await db.fetch_one("SELECT COUNT(*) AS c FROM users WHERE family_id = ?", (fid,))
    kid_row = await db.fetch_one(
        "SELECT COUNT(*) AS c FROM child_profiles WHERE family_id = ? AND archived = 0", (fid,)
    )
    dev_row = await db.fetch_one("SELECT COUNT(*) AS c FROM devices WHERE family_id = ?", (fid,))
    ai_row = await db.fetch_one(
        "SELECT used_count FROM ai_usage WHERE family_id = ? AND month_str = ?", (fid, month_str)
    )
    byok_row = await db.fetch_one(
        "SELECT COUNT(*) AS c FROM ai_connections WHERE family_id = ? AND enabled = 1", (fid,)
    )
    live_devs = hub.list_device_states(family_id=fid)
    online_devs = sum(1 for d in live_devs if d.get("online"))

    return {
        "id": fid,
        "name": f["name"],
        "status": f["status"],
        "effective_status": eff,
        "expiring_soon": expiring_soon,
        "days_left": d_left,
        "max_children": int(f["max_children"]),
        "max_devices": int(f["max_devices"]),
        "ai_monthly_quota": int(f["ai_monthly_quota"]),
        "expires_at": f.get("expires_at"),
        "notes": f.get("notes") or "",
        "created_at": f["created_at"],
        "owner_username": owner["username"] if owner else "",
        "owner_email": (owner.get("email") or "") if owner else "",
        "owner_display_name": owner["display_name"] if owner else "",
        "members_count": int(mem_row["c"]) if mem_row else 0,
        "children_count": int(kid_row["c"]) if kid_row else 0,
        "devices_total": int(dev_row["c"]) if dev_row else 0,
        "devices_online": online_devs,
        "ai_used": int(ai_row["used_count"]) if ai_row else 0,
        "has_byok": bool(byok_row and int(byok_row["c"]) > 0),
        "is_owner_family": fid == OWNER_FAMILY_ID,
    }


@admin_router.get("/stats")
async def admin_stats(request: Request) -> dict[str, Any]:
    db = request.app.state.db
    hub = request.app.state.hub
    await sweep_expired_families(db)
    tz = db.settings.timezone
    today_s = today_str(tz)
    month_str = now_local(tz).strftime("%Y-%m")

    fam_rows = await db.fetch_all("SELECT id, status, expires_at FROM families")
    counts = {"total": len(fam_rows), "active": 0, "expiring": 0, "expired": 0, "suspended": 0}
    for f in fam_rows:
        eff = compute_effective_family_status(str(f["status"]), f.get("expires_at"), today_s)
        counts[eff] = counts.get(eff, 0) + 1
        d_left = _days_left(f.get("expires_at"), today_s)
        if eff == "active" and d_left is not None and d_left <= 14:
            counts["expiring"] += 1

    dev_rows = await db.fetch_all("SELECT id, device_type FROM devices")
    online_ids = {did for did, st in hub.device_states.items() if st.get("online")}
    online_tv = sum(1 for d in dev_rows if d["id"] in online_ids and d["device_type"] == "tv")
    online_mobile = sum(
        1 for d in dev_rows if d["id"] in online_ids and d["device_type"] in ("phone", "tablet")
    )

    codes_unused_row = await db.fetch_one(
        """
        SELECT COUNT(*) AS c FROM activation_codes
        WHERE status = 'unused' AND (valid_until IS NULL OR valid_until = '' OR substr(valid_until, 1, 10) >= ?)
        """,
        (today_s,),
    )
    ai_sum_row = await db.fetch_one(
        "SELECT COALESCE(SUM(used_count), 0) AS s FROM ai_usage WHERE month_str = ?",
        (month_str,),
    )
    pub_url = (await db.get_setting("public_base_url", "")).strip()
    ai_cap = int(await db.get_setting("server_ai_monthly_cap", "150") or "150")
    apk_ver_name = await db.get_setting("tv_apk_version_name", db.settings.tv_apk_version_name)
    apk_ver_code = int(await db.get_setting("tv_apk_version_code", str(db.settings.tv_apk_version_code)))

    return {
        "families": counts,
        "devices": {
            "total": len(dev_rows),
            "online": online_tv + online_mobile,
            "online_tv": online_tv,
            "online_mobile": online_mobile,
        },
        "activation_codes_unused": int(codes_unused_row["c"]) if codes_unused_row else 0,
        "ai_usage": {
            "month": month_str,
            "used": int(ai_sum_row["s"]) if ai_sum_row else 0,
            "cap": ai_cap,
        },
        "server": {
            "version": __version__,
            "apk_version_name": apk_ver_name,
            "apk_version_code": apk_ver_code,
            "public_base_url": pub_url,
        },
    }


@admin_router.get("/families")
async def admin_list_families(
    request: Request,
    search: str | None = Query(default=None),
    status_filter: str = Query(default="all", alias="status"),
) -> dict[str, Any]:
    db = request.app.state.db
    hub = request.app.state.hub
    await sweep_expired_families(db)
    tz = db.settings.timezone
    today_s = today_str(tz)
    month_str = now_local(tz).strftime("%Y-%m")

    rows = await db.fetch_all("SELECT * FROM families ORDER BY CASE WHEN id = ? THEN 0 ELSE 1 END, created_at DESC", (OWNER_FAMILY_ID,))
    items = [await _serialize_family_row(db, hub, r, today_s, month_str) for r in rows]

    q = (search or "").strip().lower()
    if q:
        items = [
            it
            for it in items
            if q in str(it["name"]).lower()
            or q in str(it["owner_username"]).lower()
            or q in str(it.get("owner_email") or "").lower()
        ]
    sf = status_filter.strip().lower()
    if sf == "active":
        items = [it for it in items if it["effective_status"] == "active"]
    elif sf == "expiring":
        items = [it for it in items if it["expiring_soon"]]
    elif sf == "expired":
        items = [it for it in items if it["effective_status"] == "expired"]
    elif sf == "suspended":
        items = [it for it in items if it["effective_status"] == "suspended"]
    return {"families": items}


@admin_router.post("/families", status_code=status.HTTP_201_CREATED)
async def admin_create_family(body: AdminFamilyCreateBody, request: Request) -> dict[str, Any]:
    db = request.app.state.db
    principal: Principal = request.state.principal
    raw_email = (body.owner_email or "").strip()
    raw_username = (body.owner_username or "").strip().lower()
    if not raw_email and not raw_username:
        raise HTTPException(
            status_code=400,
            detail="Vui lòng nhập email Google hoặc tên đăng nhập chủ gia đình.",
        )

    owner_email: str | None = None
    if raw_email:
        owner_email = normalize_email(raw_email)
        existing_e = await db.fetch_one(
            "SELECT id FROM users WHERE lower(email) = ?", (owner_email,)
        )
        if existing_e:
            raise HTTPException(status_code=409, detail="Email này đã được sử dụng.")

    if raw_username:
        if not _USERNAME_RE.match(raw_username):
            raise HTTPException(
                status_code=400,
                detail="Tên đăng nhập chỉ gồm chữ, số, dấu . _ - (3–32 ký tự).",
            )
        username = raw_username
        existing_u = await db.fetch_one(
            "SELECT id FROM users WHERE lower(username) = ?", (username,)
        )
        if existing_u:
            raise HTTPException(status_code=409, detail="Tên đăng nhập này đã được sử dụng.")
    else:
        assert owner_email is not None
        username = await derive_unique_username(db, owner_email)

    if not body.parent_pin.isdigit():
        raise HTTPException(status_code=400, detail="Mã PIN chỉ gồm chữ số (4–6 số).")

    raw_pw = (body.owner_password or "").strip()
    if raw_pw and len(raw_pw) < 6:
        raise HTTPException(status_code=400, detail="Mật khẩu tối thiểu 6 ký tự.")
    temp_password = raw_pw or generate_temp_password()
    expires_at = _clean_date_or_none(body.expires_at)

    tz = db.settings.timezone
    ts = now_iso(tz)
    fam_id = f"fam_{uuid.uuid4().hex[:8]}"
    uid = f"usr_{uuid.uuid4().hex[:8]}"

    try:
        async with db.transaction() as tx:
            await tx.execute(
                """
                INSERT INTO families (
                    id, name, status, max_children, max_devices, ai_monthly_quota,
                    expires_at, notes, created_at
                ) VALUES (?, ?, 'active', ?, ?, ?, ?, ?, ?)
                """,
                (
                    fam_id,
                    body.name.strip(),
                    body.max_children,
                    body.max_devices,
                    body.ai_monthly_quota,
                    expires_at,
                    body.notes.strip(),
                    ts,
                ),
            )
            await tx.execute(
                """
                INSERT INTO users (
                    id, family_id, username, email, display_name, avatar_emoji,
                    role, password_hash, active, created_by, created_at
                ) VALUES (?, ?, ?, ?, ?, '👨', 'owner', ?, 1, ?, ?)
                """,
                (
                    uid,
                    fam_id,
                    username,
                    owner_email,
                    body.owner_display_name.strip(),
                    hash_secret(temp_password),
                    principal.user_id,
                    ts,
                ),
            )
    except sqlite3.IntegrityError as exc:
        raise HTTPException(status_code=409, detail="Tên đăng nhập hoặc email này đã được sử dụng.") from exc

    await seed_new_family_defaults(db, fam_id, body.parent_pin, ts)
    fam_row = await db.fetch_one("SELECT * FROM families WHERE id = ?", (fam_id,))
    assert fam_row is not None
    serialized = await _serialize_family_row(
        db, request.app.state.hub, fam_row, today_str(tz), now_local(tz).strftime("%Y-%m")
    )
    return {**serialized, "temp_password": temp_password}


@admin_router.patch("/families/{family_id}")
async def admin_update_family(
    family_id: str, body: AdminFamilyPatchBody, request: Request
) -> dict[str, Any]:
    db = request.app.state.db
    existing = await db.fetch_one("SELECT * FROM families WHERE id = ?", (family_id,))
    if not existing:
        raise HTTPException(status_code=404, detail="Không tìm thấy gia đình.")

    data = body.model_dump(exclude_unset=True)
    updates: dict[str, Any] = {}
    if "name" in data and data["name"] is not None:
        updates["name"] = str(data["name"]).strip()
    if "max_children" in data and data["max_children"] is not None:
        updates["max_children"] = int(data["max_children"])
    if "max_devices" in data and data["max_devices"] is not None:
        updates["max_devices"] = int(data["max_devices"])
    if "ai_monthly_quota" in data and data["ai_monthly_quota"] is not None:
        updates["ai_monthly_quota"] = int(data["ai_monthly_quota"])
    if "notes" in data and data["notes"] is not None:
        updates["notes"] = str(data["notes"]).strip()

    tz = db.settings.timezone
    today_s = today_str(tz)
    if "expires_at" in data:
        new_exp = _clean_date_or_none(data["expires_at"])
        updates["expires_at"] = new_exp
        if existing["status"] == "expired" and (new_exp is None or new_exp >= today_s):
            updates["status"] = "active"

    if updates:
        set_clause = ", ".join(f"{k} = ?" for k in updates)
        await db.execute(
            f"UPDATE families SET {set_clause} WHERE id = ?",
            (*updates.values(), family_id),
        )
        if "expires_at" in data:
            await request.app.state.bot_manager.reload_family(family_id)
        await _notify_license_changed(request, family_id)

    row = await db.fetch_one("SELECT * FROM families WHERE id = ?", (family_id,))
    assert row is not None
    return await _serialize_family_row(
        db, request.app.state.hub, row, today_s, now_local(tz).strftime("%Y-%m")
    )


@admin_router.post("/families/{family_id}/suspend")
async def admin_suspend_family(family_id: str, request: Request) -> dict[str, Any]:
    if family_id == OWNER_FAMILY_ID:
        raise HTTPException(status_code=400, detail="Không thể tạm khóa gia đình chủ hệ thống.")
    db = request.app.state.db
    existing = await db.fetch_one("SELECT id FROM families WHERE id = ?", (family_id,))
    if not existing:
        raise HTTPException(status_code=404, detail="Không tìm thấy gia đình.")
    await db.execute("UPDATE families SET status = 'suspended' WHERE id = ?", (family_id,))
    await request.app.state.bot_manager.stop_family(family_id)
    await _notify_license_changed(request, family_id)
    row = await db.fetch_one("SELECT * FROM families WHERE id = ?", (family_id,))
    assert row is not None
    tz = db.settings.timezone
    return await _serialize_family_row(
        db, request.app.state.hub, row, today_str(tz), now_local(tz).strftime("%Y-%m")
    )


@admin_router.post("/families/{family_id}/resume")
async def admin_resume_family(
    family_id: str,
    request: Request,
    body: AdminResumeBody | None = None,
) -> dict[str, Any]:
    db = request.app.state.db
    existing = await db.fetch_one("SELECT * FROM families WHERE id = ?", (family_id,))
    if not existing:
        raise HTTPException(status_code=404, detail="Không tìm thấy gia đình.")
    if body is not None and body.expires_at is not None:
        exp = _clean_date_or_none(body.expires_at)
        await db.execute(
            "UPDATE families SET status = 'active', expires_at = ? WHERE id = ?",
            (exp, family_id),
        )
    else:
        await db.execute("UPDATE families SET status = 'active' WHERE id = ?", (family_id,))
    await request.app.state.bot_manager.reload_family(family_id)
    await _notify_license_changed(request, family_id)
    row = await db.fetch_one("SELECT * FROM families WHERE id = ?", (family_id,))
    assert row is not None
    tz = db.settings.timezone
    return await _serialize_family_row(
        db, request.app.state.hub, row, today_str(tz), now_local(tz).strftime("%Y-%m")
    )


@admin_router.post("/families/{family_id}/reset-owner-password")
async def admin_reset_owner_password(
    family_id: str,
    request: Request,
    body: AdminResetPasswordBody | None = None,
) -> dict[str, Any]:
    db = request.app.state.db
    owner = await db.fetch_one(
        """
        SELECT id, username FROM users
        WHERE family_id = ? AND role IN ('owner', 'super_admin')
        ORDER BY CASE WHEN role = 'super_admin' THEN 0 ELSE 1 END, created_at ASC
        LIMIT 1
        """,
        (family_id,),
    )
    if not owner:
        raise HTTPException(status_code=404, detail="Không tìm thấy tài khoản chủ gia đình.")
    raw_pw = (body.new_password or "").strip() if body else ""
    if raw_pw and len(raw_pw) < 6:
        raise HTTPException(status_code=400, detail="Mật khẩu mới tối thiểu 6 ký tự.")
    temp_pw = raw_pw or generate_temp_password()
    pw_hash = hash_secret(temp_pw)
    await db.conn.execute(
        "UPDATE users SET password_hash = ? WHERE id = ?",
        (pw_hash, owner["id"]),
    )
    if owner["id"] == OWNER_USER_ID:
        ts = now_iso(db.settings.timezone)
        await db.conn.execute(
            """
            INSERT INTO system_settings (key, value, updated_at)
            VALUES ('admin_password_hash', ?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
            """,
            (pw_hash, ts),
        )
    await db.conn.commit()
    await request.app.state.hub.close_parents(user_id=str(owner["id"]))
    return {"ok": True, "username": owner["username"], "temp_password": temp_pw}


@admin_router.delete("/families/{family_id}")
async def admin_delete_family(family_id: str, request: Request) -> dict[str, Any]:
    if family_id == OWNER_FAMILY_ID:
        raise HTTPException(status_code=400, detail="Không thể xóa gia đình chủ hệ thống.")
    db = request.app.state.db
    hub = request.app.state.hub
    existing = await db.fetch_one("SELECT id FROM families WHERE id = ?", (family_id,))
    if not existing:
        raise HTTPException(status_code=404, detail="Không tìm thấy gia đình.")

    # Disconnect sockets & stop bots cleanly first
    await request.app.state.bot_manager.stop_family(family_id)
    dev_rows = await db.fetch_all("SELECT id FROM devices WHERE family_id = ?", (family_id,))
    for dr in dev_rows:
        await hub.close_device(str(dr["id"]))
        hub.drop_device_state(str(dr["id"]))
    user_rows = await db.fetch_all("SELECT id FROM users WHERE family_id = ?", (family_id,))
    for ur in user_rows:
        await hub.close_parents(user_id=str(ur["id"]))

    # Remove family-owned media files on disk
    media_dir: Path = db.settings.media_dir
    media_rows = await db.fetch_all(
        "SELECT filename FROM media_files WHERE family_id = ?", (family_id,)
    )
    root = media_dir.resolve()
    for mr in media_rows:
        fname = str(mr["filename"] or "").strip()
        if fname and "/" not in fname and "\\" not in fname and ".." not in fname:
            target = (root / fname).resolve()
            if root in target.parents and target.is_file():
                target.unlink(missing_ok=True)

    # Delete all family-scoped records across non-FK and FK tables
    for tbl in (
        "tv_apps",
        "child_profiles",
        "devices",
        "reward_items",
        "tv_messages",
        "message_templates",
        "push_subscriptions",
        "questions",
        "subjects",
        "ai_connections",
        "media_files",
    ):
        await db.conn.execute(f"DELETE FROM {tbl} WHERE family_id = ?", (family_id,))
    await db.conn.execute("DELETE FROM families WHERE id = ?", (family_id,))
    await db.conn.commit()
    return {"ok": True}


@admin_router.get("/activation-codes")
async def admin_list_activation_codes(request: Request) -> dict[str, Any]:
    db = request.app.state.db
    today_s = today_str(db.settings.timezone)
    pub_url = (await db.get_setting("public_base_url", "")).strip()
    rows = await db.fetch_all(
        """
        SELECT c.*, f.name AS used_family_name
        FROM activation_codes c
        LEFT JOIN families f ON f.id = c.used_family_id
        ORDER BY c.created_at DESC
        """
    )
    out: list[dict[str, Any]] = []
    for r in rows:
        eff = r["status"]
        vu = str(r.get("valid_until") or "")[:10]
        if eff == "unused" and vu and vu < today_s:
            eff = "expired"
        out.append(
            {
                "id": r["id"],
                "code": r["code"],
                "note": r.get("note") or "",
                "max_children": int(r["max_children"]),
                "max_devices": int(r["max_devices"]),
                "ai_monthly_quota": int(r["ai_monthly_quota"]),
                "duration_days": r.get("duration_days"),
                "valid_until": r.get("valid_until"),
                "status": r["status"],
                "effective_status": eff,
                "used_family_id": r.get("used_family_id"),
                "used_family_name": r.get("used_family_name") or "",
                "used_at": r.get("used_at"),
                "invite_url": _invite_url_for(r["code"], pub_url),
                "created_at": r["created_at"],
            }
        )
    return {"codes": out}


@admin_router.post("/activation-codes", status_code=status.HTTP_201_CREATED)
async def admin_create_activation_codes(
    body: ActivationCodeCreateBody, request: Request
) -> dict[str, Any]:
    db = request.app.state.db
    principal: Principal = request.state.principal
    valid_until = _clean_date_or_none(body.valid_until)
    pub_url = (await db.get_setting("public_base_url", "")).strip()
    ts = now_iso(db.settings.timezone)

    created: list[dict[str, Any]] = []
    for i in range(body.count):
        cid = f"act_{uuid.uuid4().hex[:10]}"
        code = generate_activation_code()
        for _ in range(5):
            dup = await db.fetch_one("SELECT id FROM activation_codes WHERE code = ?", (code,))
            if not dup:
                break
            code = generate_activation_code()
        note = body.note.strip()
        if body.count > 1 and note:
            note = f"{note} (#{i + 1})"
        await db.conn.execute(
            """
            INSERT INTO activation_codes (
                id, code, note, max_children, max_devices, ai_monthly_quota,
                duration_days, valid_until, status, created_by, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'unused', ?, ?)
            """,
            (
                cid,
                code,
                note,
                body.max_children,
                body.max_devices,
                body.ai_monthly_quota,
                body.duration_days,
                valid_until,
                principal.user_id,
                ts,
            ),
        )
        created.append(
            {
                "id": cid,
                "code": code,
                "note": note,
                "max_children": body.max_children,
                "max_devices": body.max_devices,
                "ai_monthly_quota": body.ai_monthly_quota,
                "duration_days": body.duration_days,
                "valid_until": valid_until,
                "status": "unused",
                "effective_status": "unused",
                "invite_url": _invite_url_for(code, pub_url),
                "created_at": ts,
            }
        )
    await db.conn.commit()
    return {"codes": created}


@admin_router.post("/activation-codes/{code_id}/revoke")
async def admin_revoke_activation_code(code_id: str, request: Request) -> dict[str, Any]:
    db = request.app.state.db
    row = await db.fetch_one("SELECT * FROM activation_codes WHERE id = ?", (code_id,))
    if not row:
        raise HTTPException(status_code=404, detail="Không tìm thấy mã kích hoạt.")
    if row["status"] == "used":
        raise HTTPException(status_code=400, detail="Mã này đã được sử dụng, không thể thu hồi.")
    await db.execute("UPDATE activation_codes SET status = 'revoked' WHERE id = ?", (code_id,))
    return {"ok": True, "id": code_id, "status": "revoked"}


@admin_router.get("/platform")
async def admin_get_platform(request: Request) -> dict[str, Any]:
    db = request.app.state.db
    g = await db.get_all_settings()
    ver_rows = await db.fetch_all(
        """
        SELECT COALESCE(apk_version, 'Chưa rõ') AS apk_version, COUNT(*) AS cnt
        FROM devices
        GROUP BY COALESCE(apk_version, 'Chưa rõ')
        ORDER BY cnt DESC
        """
    )
    cid, sec = await get_google_oauth_config(db)
    methods = await get_auth_methods(db)
    admin_row = await db.fetch_one("SELECT email FROM users WHERE id = ?", (OWNER_USER_ID,))
    pub_url = g.get("public_base_url", "")
    return {
        "public_base_url": pub_url,
        "default_ai_monthly_quota": int(g.get("default_ai_monthly_quota", "10") or "10"),
        "server_ai_monthly_cap": int(g.get("server_ai_monthly_cap", "150") or "150"),
        "tv_apk_version_code": int(g.get("tv_apk_version_code", str(db.settings.tv_apk_version_code))),
        "tv_apk_version_name": g.get("tv_apk_version_name", db.settings.tv_apk_version_name),
        "tv_apk_available": (db.settings.apk_dir / "pipo-kidtv-tv.apk").is_file(),
        "apk_distribution": [
            {"version": r["apk_version"], "count": int(r["cnt"])} for r in ver_rows
        ],
        "google_client_id": cid,
        "google_client_secret_set": bool(sec),
        "google_enabled": methods["google_enabled"],
        "password_login_enabled": methods["password_enabled"],
        "google_redirect_uri": build_google_redirect_uri(request, pub_url),
        "super_admin_email": str(admin_row.get("email") or "") if admin_row else "",
    }


@admin_router.patch("/platform")
async def admin_patch_platform(body: PlatformPatchBody, request: Request) -> dict[str, Any]:
    db = request.app.state.db
    if body.public_base_url is not None:
        await db.set_setting("public_base_url", body.public_base_url.strip().rstrip("/"))
    if body.default_ai_monthly_quota is not None:
        await db.set_setting("default_ai_monthly_quota", str(body.default_ai_monthly_quota))
    if body.server_ai_monthly_cap is not None:
        await db.set_setting("server_ai_monthly_cap", str(body.server_ai_monthly_cap))
    if body.google_client_id is not None:
        await db.set_setting("google_client_id", body.google_client_id.strip())
    if body.google_client_secret is not None and body.google_client_secret.strip():
        await db.set_setting("google_client_secret", body.google_client_secret.strip())

    cid, sec = await get_google_oauth_config(db)
    if body.password_login_enabled is False:
        if not (cid and sec):
            raise HTTPException(
                status_code=400,
                detail="Cần cấu hình Google Client ID và Client Secret trước khi tắt đăng nhập mật khẩu.",
            )
        admin_row = await db.fetch_one("SELECT email FROM users WHERE id = ?", (OWNER_USER_ID,))
        if not admin_row or not str(admin_row.get("email") or "").strip():
            raise HTTPException(
                status_code=400,
                detail="Tài khoản Super Admin chưa được gắn email Google.",
            )
        await db.set_setting("password_login_enabled", "false")
    elif body.password_login_enabled is True:
        await db.set_setting("password_login_enabled", "true")
    elif cid and sec and not (await db.get_setting("password_login_enabled", "")).strip():
        admin_row = await db.fetch_one("SELECT email FROM users WHERE id = ?", (OWNER_USER_ID,))
        if admin_row and str(admin_row.get("email") or "").strip():
            await db.set_setting("password_login_enabled", "false")

    return await admin_get_platform(request)


@admin_router.get("/backup")
async def admin_backup(request: Request) -> FileResponse:
    return await download_system_backup(request)


@admin_router.post("/restore")
async def admin_restore(request: Request, file: UploadFile = File(...)) -> dict[str, Any]:
    return await restore_system_backup(request, file)
