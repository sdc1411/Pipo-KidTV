from __future__ import annotations

import json
import re
import uuid
from datetime import date
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query, Request, status
from pydantic import BaseModel, Field

from app.api.google_oauth import derive_unique_username, normalize_email
from app.audit import actor_label, audit_from_principal
from app.db.database import OWNER_USER_ID
from app.licensing import (
    UNLIMITED_THRESHOLD,
    compute_effective_family_status,
    generate_temp_password,
)
from app.quiz.ai_quota import get_family_ai_usage_snapshot
from app.security import ActiveFamilyDep, OwnerDep, ParentDep, Principal, hash_secret
from app.timeutil import now_iso, today_str

family_router = APIRouter(prefix="/api/family", tags=["family"], dependencies=[ParentDep])

_USERNAME_RE = re.compile(r"^[a-zA-Z0-9._-]{3,32}$")


class MemberCreateBody(BaseModel):
    username: str | None = Field(default=None, max_length=32)
    email: str | None = Field(default=None, max_length=120)
    display_name: str = Field(min_length=1, max_length=60)
    avatar_emoji: str = Field(default="👤", max_length=8)
    password: str | None = Field(default=None, max_length=128)


class MemberPatchBody(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=60)
    email: str | None = Field(default=None, max_length=120)
    avatar_emoji: str | None = Field(default=None, max_length=8)
    active: bool | None = None


class MemberResetPasswordBody(BaseModel):
    new_password: str | None = Field(default=None, max_length=128)


class AiSettingsPutBody(BaseModel):
    ai_routing: Literal["own_first", "pool_first"]


def _days_left(expires_at: str | None, today_s: str) -> int | None:
    if not expires_at:
        return None
    try:
        d_exp = date.fromisoformat(str(expires_at)[:10])
        d_today = date.fromisoformat(today_s)
        return (d_exp - d_today).days
    except ValueError:
        return None


def _serialize_member(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": row["id"],
        "family_id": row["family_id"],
        "username": row["username"],
        "email": row.get("email") or "",
        "display_name": row["display_name"],
        "avatar_emoji": row.get("avatar_emoji") or "👤",
        "role": row["role"],
        "active": bool(row["active"]),
        "created_by": row.get("created_by") or "",
        "created_at": row["created_at"],
        "last_login_at": row.get("last_login_at"),
    }


@family_router.get("/summary")
async def get_family_summary(request: Request) -> dict[str, Any]:
    db = request.app.state.db
    hub = request.app.state.hub
    principal: Principal = request.state.principal
    fam_id = principal.family_id
    today_s = today_str(db.settings.timezone)
    month_s = today_s[:7]

    fam = await db.fetch_one("SELECT * FROM families WHERE id = ?", (fam_id,))
    if not fam:
        raise HTTPException(status_code=404, detail="Không tìm thấy gia đình.")

    eff_status = compute_effective_family_status(str(fam["status"]), fam["expires_at"], today_s)
    days_left = _days_left(fam["expires_at"], today_s)
    expiring_soon = bool(eff_status == "active" and days_left is not None and 0 <= days_left <= 14)

    ch_row = await db.fetch_one(
        "SELECT COUNT(*) AS c FROM child_profiles WHERE family_id = ? AND archived = 0",
        (fam_id,),
    )
    dev_row = await db.fetch_one(
        "SELECT COUNT(*) AS c FROM devices WHERE family_id = ?",
        (fam_id,),
    )
    mem_row = await db.fetch_one(
        "SELECT COUNT(*) AS c FROM users WHERE family_id = ?",
        (fam_id,),
    )
    ai_row = await db.fetch_one(
        "SELECT used_count FROM ai_usage WHERE family_id = ? AND month_str = ?",
        (fam_id, month_s),
    )
    byok_row = await db.fetch_one(
        "SELECT COUNT(*) AS c FROM ai_connections WHERE family_id = ? AND enabled = 1",
        (fam_id,),
    )
    online_devices = sum(
        1 for d in hub.list_device_states(family_id=fam_id) if d.get("online")
    )

    max_children = int(fam["max_children"])
    max_devices = int(fam["max_devices"])
    ai_quota = int(fam["ai_monthly_quota"])
    return {
        "family": {
            "id": fam["id"],
            "name": fam["name"],
            "status": eff_status,
            "expires_at": fam["expires_at"],
            "days_left": days_left,
            "expiring_soon": expiring_soon,
            "created_at": fam["created_at"],
        },
        "limits": {
            "max_children": max_children,
            "max_devices": max_devices,
            "ai_monthly_quota": ai_quota,
            "unlimited_children": max_children >= UNLIMITED_THRESHOLD,
            "unlimited_devices": max_devices >= UNLIMITED_THRESHOLD,
        },
        "usage": {
            "children": int(ch_row["c"]) if ch_row else 0,
            "devices": int(dev_row["c"]) if dev_row else 0,
            "devices_online": online_devices,
            "members": int(mem_row["c"]) if mem_row else 0,
            "ai_used_month": int(ai_row["used_count"]) if ai_row else 0,
            "ai_month": month_s,
            "has_own_ai_key": bool(byok_row and int(byok_row["c"]) > 0),
        },
        "permissions": principal.permissions_dict(),
    }


@family_router.get("/audit")
async def list_family_audit(
    request: Request,
    actor_user_id: str | None = Query(default=None),
    category: str | None = Query(default=None),
    before: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
) -> dict[str, Any]:
    db = request.app.state.db
    fam_id = request.state.family_id

    clauses = ["family_id = ?"]
    params: list[Any] = [fam_id]
    if actor_user_id and actor_user_id.strip():
        clauses.append("actor_user_id = ?")
        params.append(actor_user_id.strip())
    if category and category.strip():
        clauses.append("category = ?")
        params.append(category.strip())
    if before and before.strip():
        clauses.append("created_at < ?")
        params.append(before.strip())
    params.append(limit)

    rows = await db.fetch_all(
        f"""
        SELECT id, family_id, actor_user_id, actor_name, actor_kind,
               category, action, target_type, target_id, summary, meta_json, created_at
        FROM audit_log
        WHERE {' AND '.join(clauses)}
        ORDER BY created_at DESC, rowid DESC
        LIMIT ?
        """,
        tuple(params),
    )
    items = []
    for r in rows:
        try:
            meta = json.loads(r.get("meta_json") or "{}")
        except (TypeError, ValueError):
            meta = {}
        items.append(
            {
                "id": r["id"],
                "actor_user_id": r["actor_user_id"],
                "actor_name": r["actor_name"],
                "actor_kind": r["actor_kind"],
                "category": r["category"],
                "action": r["action"],
                "target_type": r["target_type"],
                "target_id": r["target_id"],
                "summary": r["summary"],
                "meta": meta,
                "created_at": r["created_at"],
            }
        )

    actor_rows = await db.fetch_all(
        """
        SELECT id, username, display_name, avatar_emoji, role, active
        FROM users
        WHERE family_id = ?
        ORDER BY CASE role WHEN 'super_admin' THEN 0 WHEN 'owner' THEN 1 ELSE 2 END, created_at ASC
        """,
        (fam_id,),
    )
    actors = [
        {
            "id": a["id"],
            "username": a["username"],
            "display_name": a["display_name"],
            "avatar_emoji": a.get("avatar_emoji") or "👤",
            "label": f"{a.get('avatar_emoji') or '👤'} {a['display_name']}".strip(),
            "role": a["role"],
            "active": bool(a["active"]),
        }
        for a in actor_rows
    ]
    return {"items": items, "actors": actors}


@family_router.get("/members")
async def list_family_members(request: Request) -> dict[str, Any]:
    db = request.app.state.db
    rows = await db.fetch_all(
        """
        SELECT id, family_id, username, email, display_name, avatar_emoji, role,
               active, created_by, created_at, last_login_at
        FROM users
        WHERE family_id = ?
        ORDER BY CASE role WHEN 'super_admin' THEN 0 WHEN 'owner' THEN 1 ELSE 2 END, created_at ASC
        """,
        (request.state.family_id,),
    )
    return {"members": [_serialize_member(r) for r in rows]}


@family_router.post(
    "/members",
    status_code=status.HTTP_201_CREATED,
    dependencies=[OwnerDep, ActiveFamilyDep],
)
async def create_family_member(body: MemberCreateBody, request: Request) -> dict[str, Any]:
    db = request.app.state.db
    principal: Principal = request.state.principal
    raw_email = (body.email or "").strip()
    raw_username = (body.username or "").strip()
    if not raw_email and not raw_username:
        raise HTTPException(
            status_code=400,
            detail="Vui lòng nhập email Google hoặc tên đăng nhập.",
        )

    user_email: str | None = None
    if raw_email:
        user_email = normalize_email(raw_email)
        dup_email = await db.fetch_one(
            "SELECT id FROM users WHERE lower(email) = ?", (user_email,)
        )
        if dup_email:
            raise HTTPException(status_code=409, detail="Email này đã tồn tại trong hệ thống.")

    if raw_username:
        if not _USERNAME_RE.match(raw_username):
            raise HTTPException(
                status_code=400,
                detail="Tên đăng nhập phải dài 3–32 ký tự, chỉ gồm chữ, số, dấu chấm, gạch ngang hoặc gạch dưới.",
            )
        username = raw_username
        dup = await db.fetch_one(
            "SELECT id FROM users WHERE lower(username) = lower(?)", (username,)
        )
        if dup:
            raise HTTPException(status_code=409, detail="Tên đăng nhập đã tồn tại trong hệ thống.")
    else:
        assert user_email is not None
        username = await derive_unique_username(db, user_email)

    raw_pw = (body.password or "").strip()
    if raw_pw and len(raw_pw) < 6:
        raise HTTPException(status_code=400, detail="Mật khẩu phải có ít nhất 6 ký tự.")
    temp_password = raw_pw or generate_temp_password()

    uid = f"usr_{uuid.uuid4().hex[:10]}"
    ts = now_iso(db.settings.timezone)
    display_name = body.display_name.strip()
    emoji = body.avatar_emoji.strip() or "👤"
    await db.execute(
        """
        INSERT INTO users (
            id, family_id, username, email, display_name, avatar_emoji, role,
            password_hash, active, created_by, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, 'member', ?, 1, ?, ?)
        """,
        (
            uid,
            principal.family_id,
            username,
            user_email,
            display_name,
            emoji,
            hash_secret(temp_password),
            principal.user_id,
            ts,
        ),
    )
    label_id = user_email or f"@{username}"
    await audit_from_principal(
        db,
        principal,
        category="member",
        action="create",
        summary=f"{actor_label(principal)} thêm thành viên {emoji} {display_name} ({label_id})",
        target_type="user",
        target_id=uid,
        meta={"username": username, "email": user_email or "", "display_name": display_name},
    )
    row = await db.fetch_one("SELECT * FROM users WHERE id = ?", (uid,))
    assert row is not None
    return {**_serialize_member(row), "temp_password": temp_password}


@family_router.patch(
    "/members/{member_id}",
    dependencies=[OwnerDep, ActiveFamilyDep],
)
async def update_family_member(
    member_id: str, body: MemberPatchBody, request: Request
) -> dict[str, Any]:
    db = request.app.state.db
    principal: Principal = request.state.principal
    target = await db.fetch_one(
        "SELECT * FROM users WHERE id = ? AND family_id = ?",
        (member_id, principal.family_id),
    )
    if not target:
        raise HTTPException(status_code=404, detail="Không tìm thấy thành viên.")

    data = body.model_dump(exclude_unset=True)
    updates: dict[str, Any] = {}
    if "display_name" in data and data["display_name"] is not None:
        updates["display_name"] = data["display_name"].strip()
    if "email" in data:
        raw_email = (data["email"] or "").strip()
        if raw_email:
            norm_email = normalize_email(raw_email)
            dup_email = await db.fetch_one(
                "SELECT id FROM users WHERE lower(email) = ? AND id != ?",
                (norm_email, member_id),
            )
            if dup_email:
                raise HTTPException(status_code=409, detail="Email này đã được tài khoản khác sử dụng.")
            updates["email"] = norm_email
            if norm_email != (target.get("email") or "").lower():
                updates["google_sub"] = None
        else:
            updates["email"] = None
            updates["google_sub"] = None
    if "avatar_emoji" in data and data["avatar_emoji"] is not None:
        updates["avatar_emoji"] = data["avatar_emoji"].strip() or "👤"
    if "active" in data and data["active"] is not None:
        if not data["active"] and target["role"] in ("owner", "super_admin"):
            raise HTTPException(
                status_code=400,
                detail="Không thể khóa tài khoản Chủ gia đình hoặc Super Admin.",
            )
        updates["active"] = 1 if data["active"] else 0

    if updates:
        set_clause = ", ".join(f"{k} = ?" for k in updates)
        await db.execute(
            f"UPDATE users SET {set_clause} WHERE id = ? AND family_id = ?",
            (*updates.values(), member_id, principal.family_id),
        )
        if updates.get("active") == 0:
            await request.app.state.hub.close_parents(user_id=member_id)

        action = "update"
        summary = f"{actor_label(principal)} cập nhật thành viên @{target['username']}"
        if "active" in updates:
            if updates["active"] == 0:
                action = "suspend"
                summary = f"{actor_label(principal)} khóa tài khoản {target['display_name']} (@{target['username']})"
            else:
                action = "resume"
                summary = f"{actor_label(principal)} mở lại tài khoản {target['display_name']} (@{target['username']})"
        await audit_from_principal(
            db,
            principal,
            category="member",
            action=action,
            summary=summary,
            target_type="user",
            target_id=member_id,
            meta={k: v for k, v in updates.items()},
        )

    row = await db.fetch_one("SELECT * FROM users WHERE id = ?", (member_id,))
    assert row is not None
    return _serialize_member(row)


@family_router.post(
    "/members/{member_id}/reset-password",
    dependencies=[OwnerDep, ActiveFamilyDep],
)
async def reset_member_password(
    member_id: str,
    request: Request,
    body: MemberResetPasswordBody | None = None,
) -> dict[str, Any]:
    db = request.app.state.db
    principal: Principal = request.state.principal
    target = await db.fetch_one(
        "SELECT * FROM users WHERE id = ? AND family_id = ?",
        (member_id, principal.family_id),
    )
    if not target:
        raise HTTPException(status_code=404, detail="Không tìm thấy thành viên.")
    if target["role"] == "super_admin" and not principal.is_super_admin:
        raise HTTPException(
            status_code=403,
            detail="Không thể đặt lại mật khẩu của Super Admin.",
        )

    raw_pw = (body.new_password or "").strip() if body else ""
    if raw_pw and len(raw_pw) < 6:
        raise HTTPException(status_code=400, detail="Mật khẩu mới phải có ít nhất 6 ký tự.")
    temp_password = raw_pw or generate_temp_password()
    pw_hash = hash_secret(temp_password)

    await db.execute(
        "UPDATE users SET password_hash = ? WHERE id = ? AND family_id = ?",
        (pw_hash, member_id, principal.family_id),
    )
    if member_id == OWNER_USER_ID:
        await db.set_setting("admin_password_hash", pw_hash)
    await request.app.state.hub.close_parents(user_id=member_id)

    await audit_from_principal(
        db,
        principal,
        category="member",
        action="reset_password",
        summary=f"{actor_label(principal)} đặt lại mật khẩu cho {target['display_name']} (@{target['username']})",
        target_type="user",
        target_id=member_id,
    )
    return {
        "ok": True,
        "id": member_id,
        "username": target["username"],
        "temp_password": temp_password,
    }


@family_router.delete(
    "/members/{member_id}",
    dependencies=[OwnerDep, ActiveFamilyDep],
)
async def delete_family_member(member_id: str, request: Request) -> dict[str, Any]:
    db = request.app.state.db
    principal: Principal = request.state.principal
    target = await db.fetch_one(
        "SELECT * FROM users WHERE id = ? AND family_id = ?",
        (member_id, principal.family_id),
    )
    if not target:
        raise HTTPException(status_code=404, detail="Không tìm thấy thành viên.")
    if member_id == principal.user_id:
        raise HTTPException(status_code=400, detail="Không thể tự xóa tài khoản đang đăng nhập.")
    if target["role"] in ("owner", "super_admin"):
        raise HTTPException(
            status_code=400,
            detail="Không thể xóa tài khoản Chủ gia đình hoặc Super Admin.",
        )

    await request.app.state.hub.close_parents(user_id=member_id)
    await db.execute(
        "DELETE FROM users WHERE id = ? AND family_id = ?",
        (member_id, principal.family_id),
    )
    await audit_from_principal(
        db,
        principal,
        category="member",
        action="delete",
        summary=f"{actor_label(principal)} xóa thành viên {target['display_name']} (@{target['username']})",
        target_type="user",
        target_id=member_id,
        meta={"username": target["username"]},
    )
    return {"ok": True}


@family_router.get("/ai-settings")
async def get_family_ai_settings(request: Request) -> dict[str, Any]:
    snap = await get_family_ai_usage_snapshot(request.app.state.db, request.state.family_id)
    return {
        "ai_routing": snap["ai_routing"],
        "has_own_key": snap["has_own_key"],
        "own_connections_count": snap["own_connections_count"],
        "system_pool_available": snap["system_pool_available"],
    }


@family_router.put("/ai-settings", dependencies=[OwnerDep, ActiveFamilyDep])
async def update_family_ai_settings(body: AiSettingsPutBody, request: Request) -> dict[str, Any]:
    db = request.app.state.db
    principal: Principal = request.state.principal
    await db.set_family_setting(principal.family_id, "ai_routing", body.ai_routing)
    label = (
        "Ưu tiên Key riêng -> AI Pipo dùng chung"
        if body.ai_routing == "own_first"
        else "Ưu tiên AI Pipo dùng chung -> Key riêng"
    )
    await audit_from_principal(
        db,
        principal,
        category="settings",
        action="ai_routing",
        summary=f"{actor_label(principal)} đổi thứ tự ưu tiên AI: {label}",
        target_type="family_settings",
        target_id=principal.family_id,
        meta={"ai_routing": body.ai_routing},
    )
    return await get_family_ai_settings(request)


@family_router.get("/ai-usage")
async def get_family_ai_usage(request: Request) -> dict[str, Any]:
    return await get_family_ai_usage_snapshot(request.app.state.db, request.state.family_id)
